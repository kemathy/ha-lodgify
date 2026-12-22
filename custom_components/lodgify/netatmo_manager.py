"""Pilotage du planning de chauffe Netatmo à partir des réservations.

Règles de conduite :

* on ne bascule que lorsque la **situation** change (saison, occupation ou
  planning choisi). Un changement fait à la main dans l'app Netatmo est donc
  respecté jusqu'à la prochaine arrivée ou au prochain départ ;
* une bascule n'est acquise qu'après **relecture** du planning actif ;
* une consigne manuelle au-dessus du plafond est ramenée au plafond, sans
  changer son heure de fin. Les plannings ne sont jamais plafonnés ;
* une panne Netatmo ne bloque jamais le reste de l'intégration.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import timedelta
from typing import Any

from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .const import (
    CONF_NETATMO_RULES,
    DOMAIN,
    EVENT_HEATING_PLAN_CHANGED,
    EVENT_HEATING_PLAN_FAILED,
    EVENT_SETPOINT_CAPPED,
    ISSUE_HEATING_PLAN_FAILED,
    ISSUE_NETATMO_AUTH,
    NETATMO_FAILURES_BEFORE_ISSUE,
    NETATMO_MAX_SETPOINT,
    NETATMO_UPDATE_MINUTES,
    STATUS_BOOKED,
    STORAGE_VERSION,
)
from .coordinator import LodgifyCoordinator
from .heating_plan import HeatingPlanRules, HeatingTarget, compute_target
from .netatmo import NetatmoAuthError, NetatmoClient, NetatmoError, NetatmoHome

_LOGGER = logging.getLogger(__name__)


def token_store(hass: HomeAssistant, entry_id: str) -> Store:
    """Identifiants et jetons Netatmo, hors des options (donc des diagnostics)."""
    return Store(hass, STORAGE_VERSION, f"{DOMAIN}.{entry_id}.netatmo", private=True)


def state_store(hass: HomeAssistant, entry_id: str) -> Store:
    """Dernière situation appliquée, par logement."""
    return Store(hass, STORAGE_VERSION, f"{DOMAIN}.{entry_id}.heating_plan")


@callback
def async_clear_issues(hass: HomeAssistant, entry_id: str) -> None:
    """Retire les alertes Netatmo de l'écran Réparations."""
    for issue_domain, issue_id in list(ir.async_get(hass).issues):
        if issue_domain == DOMAIN and issue_id.startswith(
            (f"{ISSUE_NETATMO_AUTH}_{entry_id}", f"{ISSUE_HEATING_PLAN_FAILED}_{entry_id}")
        ):
            ir.async_delete_issue(hass, DOMAIN, issue_id)


async def async_create_netatmo(
    hass: HomeAssistant, lodgify: LodgifyCoordinator
) -> NetatmoCoordinator | None:
    """Prépare le coordinateur, ou None si aucun compte n'est connecté."""
    tokens = await token_store(hass, lodgify.entry.entry_id).async_load()
    if not isinstance(tokens, dict) or not tokens.get("refresh_token"):
        return None
    coordinator = NetatmoCoordinator(hass, lodgify, tokens)
    await coordinator.async_load()
    # Pas de « first_refresh » : Netatmo en panne ne doit pas bloquer Lodgify.
    await coordinator.async_refresh()
    return coordinator


class NetatmoCoordinator(DataUpdateCoordinator[dict[str, NetatmoHome]]):
    """Lit l'état du chauffage et applique le planning voulu."""

    def __init__(
        self, hass: HomeAssistant, lodgify: LodgifyCoordinator, tokens: dict[str, Any]
    ) -> None:
        self.lodgify = lodgify
        self.entry = lodgify.entry
        self.client = NetatmoClient(
            async_get_clientsession(hass),
            tokens,
            token_store(hass, self.entry.entry_id).async_save,
        )
        self.rules: dict[str, HeatingPlanRules] = {}
        for property_id, options in (
            self.entry.options.get(CONF_NETATMO_RULES) or {}
        ).items():
            rules = HeatingPlanRules.from_options(options)
            if rules is not None:
                self.rules[str(property_id)] = rules
        self._store = state_store(hass, self.entry.entry_id)
        self.applied: dict[str, str] = {}
        self._attempted: dict[str, str] = {}
        self.failures: dict[str, int] = {}
        # Durée choisie dans HA, en heures ; sinon celle réglée dans l'app Netatmo.
        self.manual_hours: dict[str, float] = {}
        # Plafond des consignes manuelles, en °C ; absent = aucun plafond.
        self.max_manual: dict[str, float] = {}
        self._api_lock = asyncio.Lock()
        super().__init__(
            hass,
            _LOGGER,
            name=f"{DOMAIN}_netatmo",
            update_interval=timedelta(minutes=NETATMO_UPDATE_MINUTES),
        )

    async def async_load(self) -> None:
        data = await self._store.async_load()
        if isinstance(data, dict) and isinstance(data.get("applied"), dict):
            self.applied = data["applied"]

    # -- Situation voulue ---------------------------------------------------

    def target_for(self, property_id: str) -> HeatingTarget | None:
        """Planning voulu maintenant, ou None si le logement n'est pas piloté."""
        rules = self.rules.get(property_id)
        data = self.lodgify.data
        if rules is None or data is None or property_id not in data.properties:
            return None
        bookings = [
            booking
            for booking in data.bookings_for(property_id)
            if booking.status == STATUS_BOOKED or self.lodgify.include_tentative
        ]
        return compute_target(dt_util.now(), bookings, rules)

    def home_for(self, property_id: str) -> NetatmoHome | None:
        rules = self.rules.get(property_id)
        return (self.data or {}).get(rules.home_id) if rules else None

    def _pending(self) -> dict[str, HeatingTarget]:
        """Logements dont la situation a changé depuis la dernière bascule."""
        pending = {}
        for property_id, rules in self.rules.items():
            target = self.target_for(property_id) if rules.enabled else None
            if target and self.applied.get(property_id) != target.key:
                pending[property_id] = target
        return pending

    @callback
    def async_tick(self) -> None:
        """Chaque minute : lance une bascule si la situation vient de changer.

        Aucun appel réseau ici. Après un échec, les nouvelles tentatives suivent
        le rythme normal de mise à jour, pour ménager l'API.
        """
        if any(
            self._attempted.get(property_id) != target.key
            for property_id, target in self._pending().items()
        ):
            self.entry.async_create_task(
                self.hass, self.async_refresh(), "lodgify_heating_plan"
            )

    # -- Mise à jour ----------------------------------------------------------

    async def _async_update_data(self) -> dict[str, NetatmoHome]:
        async with self._api_lock:
            pending = self._pending()
            self._attempted.update({pid: t.key for pid, t in pending.items()})
            try:
                homes = await self.client.async_get_homes()
            except NetatmoError as err:
                if isinstance(err, NetatmoAuthError):
                    self._create_issue(ISSUE_NETATMO_AUTH, "", {})
                for property_id, target in pending.items():
                    self._record_failure(property_id, target, str(err))
                raise UpdateFailed(str(err)) from err
            self._delete_issue(ISSUE_NETATMO_AUTH, "")

            if pending:
                homes = await self._async_apply(pending, homes)

            for home_id in {rules.home_id for rules in self.rules.values()}:
                if home_id not in homes:
                    continue
                try:
                    await self.client.async_update_status(homes[home_id])
                except NetatmoError as err:  # mesures secondaires : on continue
                    _LOGGER.debug("Mesures Netatmo indisponibles : %s", err)
            await self._async_cap(homes)
            return homes

    async def _async_cap(self, homes: dict[str, NetatmoHome]) -> None:
        """Ramène au plafond les consignes manuelles trop hautes.

        Un échec n'est pas bloquant : nouvel essai à la prochaine lecture.
        """
        for property_id, rules in self.rules.items():
            home = homes.get(rules.home_id)
            cap = self.cap_for(property_id)
            if home is None or not home.manual or cap >= NETATMO_MAX_SETPOINT:
                continue
            # Mode « max » : chauffe forcée, quelle que soit la consigne affichée.
            requested = home.setpoint
            if home.setpoint_mode != "max" and (requested is None or requested <= cap):
                continue
            now = dt_util.utcnow().timestamp()
            end = home.setpoint_end
            if not end or end <= now:
                end = int(now + self.hours_for(property_id, home) * 3600)
            name = self._property_name(property_id)
            try:
                await self.client.async_set_setpoint(home, cap, end)
            except NetatmoError as err:
                _LOGGER.warning("%s : plafond de consigne non appliqué : %s", name, err)
                continue
            home.setpoint, home.setpoint_mode, home.setpoint_end = cap, "manual", end
            _LOGGER.info("%s : consigne manuelle %s → %s °C", name, requested, cap)
            self.hass.bus.async_fire(
                EVENT_SETPOINT_CAPPED,
                {
                    "property_id": property_id,
                    "property_name": name,
                    "requested": requested,
                    "applied": cap,
                },
            )

    async def _async_apply(
        self, pending: dict[str, HeatingTarget], homes: dict[str, NetatmoHome]
    ) -> dict[str, NetatmoHome]:
        errors: dict[str, str] = {}
        previous: dict[str, str | None] = {}
        switched = False
        for property_id, target in pending.items():
            home = homes.get(self.rules[property_id].home_id)
            if home is None:
                errors[property_id] = "domicile introuvable dans Netatmo"
                continue
            if target.schedule_id not in home.schedules:
                errors[property_id] = "planning supprimé dans Netatmo"
                continue
            previous[property_id] = home.selected_name
            if home.selected_id == target.schedule_id and home.mode not in ("away", "hg"):
                continue
            try:
                await self.client.async_switch_schedule(home, target.schedule_id)
                switched = True
            except NetatmoError as err:
                errors[property_id] = str(err)

        if switched:
            try:
                homes = await self.client.async_get_homes()
            except NetatmoError as err:
                for property_id in pending:
                    errors.setdefault(property_id, f"bascule non vérifiée : {err}")

        saved = False
        for property_id, target in pending.items():
            home = homes.get(self.rules[property_id].home_id)
            if property_id not in errors and (
                home is None or home.selected_id != target.schedule_id
            ):
                errors[property_id] = "Netatmo n'a pas confirmé la bascule"
            if property_id in errors:
                self._record_failure(property_id, target, errors[property_id])
                continue
            self.applied[property_id] = target.key
            self.failures.pop(property_id, None)
            self._delete_issue(ISSUE_HEATING_PLAN_FAILED, property_id)
            saved = True
            if previous[property_id] != home.selected_name:
                _LOGGER.info(
                    "%s : planning de chauffe → %s",
                    self._property_name(property_id),
                    home.selected_name,
                )
                self.hass.bus.async_fire(
                    EVENT_HEATING_PLAN_CHANGED,
                    {
                        **self._payload(property_id, target),
                        "schedule": home.selected_name,
                        "previous_schedule": previous[property_id],
                    },
                )
        if saved:
            await self._store.async_save({"applied": self.applied})
        return homes

    async def async_select_schedule(self, property_id: str, schedule_id: str) -> None:
        """Choix manuel : tient jusqu'à la prochaine arrivée ou au prochain départ."""
        home = self.home_for(property_id)
        if home is None:
            raise NetatmoError("domicile introuvable dans Netatmo")
        async with self._api_lock:
            await self.client.async_switch_schedule(home, schedule_id)
        await self.async_refresh()

    def cap_for(self, property_id: str) -> float:
        """Plafond des consignes manuelles, en °C."""
        return self.max_manual.get(property_id, NETATMO_MAX_SETPOINT)

    def hours_for(self, property_id: str, home: NetatmoHome | None = None) -> float:
        """Durée d'une consigne manuelle, en heures."""
        home = home or self.home_for(property_id)
        default = home.default_minutes / 60 if home else 3
        return self.manual_hours.get(property_id, default)

    async def async_set_temperature(
        self, property_id: str, temperature: float | None
    ) -> None:
        """Consigne manuelle à durée limitée ; None pour reprendre le planning.

        L'heure de fin est transmise à Netatmo, qui gère le retour : aucune
        minuterie ici, donc rien à rattraper si Home Assistant s'arrête.
        """
        home = self.home_for(property_id)
        if home is None:
            raise NetatmoError("domicile introuvable dans Netatmo")
        async with self._api_lock:
            if temperature is None:
                await self.client.async_clear_setpoint(home)
                home.setpoint_mode, home.setpoint_end = "home", None
            else:
                temperature = min(temperature, self.cap_for(property_id))
                end = int(dt_util.utcnow().timestamp() + self.hours_for(property_id) * 3600)
                await self.client.async_set_setpoint(home, temperature, end)
                home.setpoint, home.setpoint_mode = temperature, "manual"
                home.setpoint_end = end
        self.async_update_listeners()

    # -- Alertes --------------------------------------------------------------

    def _property_name(self, property_id: str) -> str:
        data = self.lodgify.data
        prop = data.properties.get(property_id, {}) if data else {}
        return prop.get("name") or f"Logement {property_id}"

    def _payload(self, property_id: str, target: HeatingTarget) -> dict[str, Any]:
        return {
            "property_id": property_id,
            "property_name": self._property_name(property_id),
            "season": target.season,
            "occupied": target.occupied,
        }

    def _record_failure(self, property_id: str, target: HeatingTarget, error: str) -> None:
        count = self.failures.get(property_id, 0) + 1
        self.failures[property_id] = count
        _LOGGER.warning(
            "%s : planning de chauffe non appliqué (essai %s) : %s",
            self._property_name(property_id),
            count,
            error,
        )
        if count != NETATMO_FAILURES_BEFORE_ISSUE:
            return
        self._create_issue(
            ISSUE_HEATING_PLAN_FAILED,
            property_id,
            {"property": self._property_name(property_id), "error": error},
        )
        self.hass.bus.async_fire(
            EVENT_HEATING_PLAN_FAILED,
            {**self._payload(property_id, target), "error": error},
        )

    def _issue_id(self, issue: str, suffix: str) -> str:
        return f"{issue}_{self.entry.entry_id}_{suffix}"

    def _create_issue(self, issue: str, suffix: str, placeholders: dict[str, str]) -> None:
        ir.async_create_issue(
            self.hass,
            DOMAIN,
            self._issue_id(issue, suffix),
            is_fixable=False,
            severity=ir.IssueSeverity.ERROR,
            translation_key=issue,
            translation_placeholders=placeholders,
        )

    def _delete_issue(self, issue: str, suffix: str) -> None:
        ir.async_delete_issue(self.hass, DOMAIN, self._issue_id(issue, suffix))

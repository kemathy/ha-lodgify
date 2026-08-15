"""Suivi du cycle de séjour : recalcul minute par minute, évènements, chauffage.

Ce coordinateur ne fait **aucun appel réseau** : il recalcule les phases à
partir des données déjà récupérées par `LodgifyCoordinator`. Il tourne à la
minute parce qu'une phase change à une heure précise, pas au rythme du polling
de l'API.
"""

from __future__ import annotations

import logging
from datetime import timedelta
from typing import Any

from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator
from homeassistant.util import dt as dt_util

from .const import (
    DOMAIN,
    EVENT_ACCESS_CODE_NEEDED,
    EVENT_STAY_PHASE_CHANGED,
    STAY_UPDATE_SECONDS,
)
from .coordinator import LodgifyCoordinator
from .stay import PHASE_VACANT, StayRules, StayState, compute_stay

_LOGGER = logging.getLogger(__name__)


class LodgifyStayCoordinator(DataUpdateCoordinator[dict[str, StayState]]):
    """Calcule et publie l'état du cycle de séjour de chaque logement."""

    def __init__(self, hass: HomeAssistant, lodgify: LodgifyCoordinator) -> None:
        self.lodgify = lodgify
        self._applied_phase: dict[str, str] = {}
        self._code_requested: set[str] = set()
        self._first_pass = True

        super().__init__(
            hass,
            _LOGGER,
            name=f"{DOMAIN}_stay",
            update_interval=timedelta(seconds=STAY_UPDATE_SECONDS),
        )

    @callback
    def async_update_listeners_soon(self) -> None:
        """Recalcule dès que les données Lodgify changent, sans attendre la minute."""
        self.hass.async_create_task(self.async_refresh())

    # -- Lecture de la température extérieure -------------------------------

    def _outdoor_temperature(self, rules: StayRules) -> float | None:
        if not rules.preheat_adaptive or not rules.preheat_outdoor_entity:
            return None
        state = self.hass.states.get(rules.preheat_outdoor_entity)
        if state is None or state.state in ("unknown", "unavailable", ""):
            _LOGGER.debug(
                "Capteur extérieur %s indisponible : préchauffage non adapté",
                rules.preheat_outdoor_entity,
            )
            return None
        try:
            return float(state.state)
        except (TypeError, ValueError):
            return None

    # -- Calcul --------------------------------------------------------------

    async def _async_update_data(self) -> dict[str, StayState]:
        data = self.lodgify.data
        if data is None:
            return {}

        now = dt_util.now()
        tz = dt_util.get_default_time_zone()
        states: dict[str, StayState] = {}

        for property_id, prop in data.properties.items():
            stay_rules = self.lodgify.stay_rules_for(property_id)
            cleaning_rules = self.lodgify.rules_for(property_id)
            states[property_id] = compute_stay(
                now=now,
                property_id=property_id,
                property_name=prop.get("name") or f"Logement {property_id}",
                bookings=data.bookings_for(property_id),
                cleanings=data.cleanings_for(property_id),
                rules=stay_rules,
                outdoor_temperature=self._outdoor_temperature(stay_rules),
                checkin_time=cleaning_rules.checkin_time,
                checkout_time=cleaning_rules.checkout_time,
                tz=tz,
            )

        await self._async_handle_transitions(states)
        self._async_check_access_codes(states)
        self._first_pass = False
        return states

    # -- Transitions ---------------------------------------------------------

    async def _async_handle_transitions(self, states: dict[str, StayState]) -> None:
        for property_id, state in states.items():
            previous = self._applied_phase.get(property_id)
            if previous == state.phase:
                continue

            if previous is not None:
                payload: dict[str, Any] = state.as_dict()
                payload["previous_phase"] = previous
                self.hass.bus.async_fire(EVENT_STAY_PHASE_CHANGED, payload)

            self._applied_phase[property_id] = state.phase
            await self._async_apply_climate(property_id, state)

    async def _async_apply_climate(self, property_id: str, state: StayState) -> None:
        """Applique la consigne au thermostat, si le pilotage direct est activé."""
        rules = self.lodgify.stay_rules_for(property_id)
        if not rules.climate_control or not rules.climate_entity:
            return
        if state.target_temperature is None:
            return
        if self.hass.states.get(rules.climate_entity) is None:
            _LOGGER.warning(
                "Pilotage du chauffage : entité %s introuvable pour le logement %s",
                rules.climate_entity,
                state.property_name,
            )
            return

        _LOGGER.info(
            "%s : phase %s → consigne %.1f °C sur %s",
            state.property_name,
            state.phase,
            state.target_temperature,
            rules.climate_entity,
        )
        try:
            await self.hass.services.async_call(
                "climate",
                "set_temperature",
                {
                    "entity_id": rules.climate_entity,
                    "temperature": state.target_temperature,
                },
                blocking=False,
            )
        except Exception as err:  # noqa: BLE001 - ne doit jamais casser le cycle
            _LOGGER.error(
                "Impossible d'appliquer la consigne sur %s : %s",
                rules.climate_entity,
                err,
            )

    # -- Codes d'accès -------------------------------------------------------

    def _async_check_access_codes(self, states: dict[str, StayState]) -> None:
        """Signale les réservations proches encore dépourvues de code d'accès."""
        now = dt_util.now()
        for property_id, state in states.items():
            booking_id = state.next_booking_id or state.booking_id
            arrival = state.next_arrival if state.next_booking_id else state.since
            if not booking_id or arrival is None:
                continue
            if booking_id in self._code_requested:
                continue
            if self.lodgify.access_code(booking_id) is not None:
                continue

            rules = self.lodgify.stay_rules_for(property_id)
            if rules.access_code_lead_days <= 0:
                continue
            if arrival - now > timedelta(days=rules.access_code_lead_days):
                continue

            self._code_requested.add(booking_id)
            booking = next(
                (b for b in (self.lodgify.data.bookings if self.lodgify.data else [])
                 if b.id == booking_id),
                None,
            )
            payload = {
                "booking_id": booking_id,
                "property_id": property_id,
                "property_name": state.property_name,
                "arrival": arrival.isoformat(),
                "departure": state.next_departure.isoformat()
                if state.next_departure
                else None,
                "guest_name": state.next_guest_name or state.guest_name,
            }
            if booking is not None:
                payload["booking"] = booking.as_dict()
            self.hass.bus.async_fire(EVENT_ACCESS_CODE_NEEDED, payload)

    def forget_code_request(self, booking_id: str) -> None:
        """Permet de re-signaler une réservation après suppression de son code."""
        self._code_requested.discard(booking_id)

    # -- Accès pratique ------------------------------------------------------

    def state_for(self, property_id: str) -> StayState | None:
        return (self.data or {}).get(property_id)

    def phase_for(self, property_id: str) -> str:
        state = self.state_for(property_id)
        return state.phase if state else PHASE_VACANT

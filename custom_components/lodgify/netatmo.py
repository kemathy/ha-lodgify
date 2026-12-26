"""Client minimal de l'API Netatmo, limité au chauffage.

Pourquoi ne pas s'appuyer sur l'intégration Netatmo de Home Assistant : la gamme
« Original » (Thermo Hub, Thermostat Original, Thermo Link) n'est renvoyée par
l'API que si le jeton porte les autorisations ``read_ntg`` / ``write_ntg``, que
l'intégration native ne demande pas. Elle n'accepte en outre qu'un seul compte.
"""

from __future__ import annotations

import asyncio
import json
import logging
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import parse_qs, urlencode, urlsplit

import aiohttp

_LOGGER = logging.getLogger(__name__)

BASE_URL = "https://api.netatmo.com"
REDIRECT_URI = "http://localhost/"
SCOPES = "read_thermostat write_thermostat read_ntg write_ntg"
TIMEOUT = aiohttp.ClientTimeout(total=30)
TOKEN_MARGIN = 300
_TOKEN_ERRORS = (1, 2, 3)  # jeton absent, invalide, expiré


class NetatmoError(Exception):
    """Erreur passagère ou réponse inattendue de Netatmo."""


class NetatmoAuthError(NetatmoError):
    """Autorisation perdue : il faut reconnecter le compte."""


@dataclass(slots=True)
class NetatmoHome:
    """Un domicile Netatmo et ses plannings de chauffe."""

    id: str
    name: str
    schedules: dict[str, str] = field(default_factory=dict)
    selected_id: str | None = None
    mode: str | None = None
    temperature: float | None = None
    setpoint: float | None = None
    boiler: bool | None = None
    room_id: str | None = None
    setpoint_mode: str | None = None
    setpoint_end: int | None = None
    default_minutes: int = 180

    @property
    def manual(self) -> bool:
        """Une consigne manuelle est-elle en cours ?"""
        return self.setpoint_mode in ("manual", "max")

    @property
    def selected_name(self) -> str | None:
        return self.schedules.get(self.selected_id or "")


def authorize_url(client_id: str, state: str) -> str:
    """Adresse à ouvrir pour autoriser l'application."""
    return f"{BASE_URL}/oauth2/authorize?" + urlencode(
        {
            "client_id": client_id,
            "redirect_uri": REDIRECT_URI,
            "scope": SCOPES,
            "state": state,
        }
    )


def extract_code(value: str, state: str) -> str:
    """Extrait le code d'une adresse de retour complète, ou le renvoie tel quel."""
    value = value.strip()
    if "code=" not in value:
        if not value or any(c in value for c in "/?&= "):
            raise ValueError("code introuvable")
        return value
    query = parse_qs(urlsplit(value).query or value.lstrip("?"))
    if query.get("state", [state])[0] != state:
        raise ValueError("cette adresse vient d'une autre demande")
    if not query.get("code"):
        raise ValueError("code introuvable")
    return query["code"][0]


def parse_homes(body: dict[str, Any]) -> dict[str, NetatmoHome]:
    """Domiciles possédant au moins un planning de chauffe."""
    homes: dict[str, NetatmoHome] = {}
    for raw in body.get("homes") or []:
        home = NetatmoHome(
            id=str(raw.get("id")),
            name=raw.get("name") or "Domicile",
            mode=raw.get("therm_mode"),
        )
        # Durée des consignes manuelles réglée dans l'app Netatmo, en minutes.
        if raw.get("therm_setpoint_default_duration"):
            home.default_minutes = int(raw["therm_setpoint_default_duration"])
        for schedule in raw.get("schedules") or []:
            if schedule.get("type", "therm") != "therm" or not schedule.get("id"):
                continue
            schedule_id = str(schedule["id"])
            home.schedules[schedule_id] = schedule.get("name") or schedule_id
            if schedule.get("selected"):
                home.selected_id = schedule_id
        if home.schedules:
            homes[home.id] = home
    return homes


def apply_status(home: NetatmoHome, body: dict[str, Any]) -> None:
    """Complète un domicile avec les mesures de ``/homestatus``."""
    raw = body.get("home") or {}
    for room in raw.get("rooms") or []:
        if room.get("therm_measured_temperature") is not None:
            home.temperature = room["therm_measured_temperature"]
            home.setpoint = room.get("therm_setpoint_temperature")
            home.room_id = str(room["id"]) if room.get("id") else None
            home.setpoint_mode = room.get("therm_setpoint_mode")
            home.setpoint_end = room.get("therm_setpoint_end_time") or None
            break
    states = [
        module["boiler_status"]
        for module in raw.get("modules") or []
        if module.get("boiler_status") is not None
    ]
    if states:
        home.boiler = any(states)


class NetatmoClient:
    """Appels à l'API Netatmo, avec renouvellement des jetons.

    Netatmo remplace le jeton de rafraîchissement à chaque renouvellement :
    ``save`` est donc appelé aussitôt, sans quoi un redémarrage perdrait l'accès.
    """

    def __init__(
        self,
        session: aiohttp.ClientSession,
        tokens: dict[str, Any],
        save: Callable[[dict[str, Any]], Awaitable[None]] | None = None,
    ) -> None:
        self._session = session
        self.tokens = dict(tokens)
        self._save = save
        self._lock = asyncio.Lock()

    async def async_exchange_code(self, code: str) -> None:
        """Échange le code d'autorisation contre les jetons."""
        await self._async_token(
            {
                "grant_type": "authorization_code",
                "code": code,
                "redirect_uri": REDIRECT_URI,
                "scope": SCOPES,
            }
        )

    async def _async_token(self, data: dict[str, str]) -> None:
        payload = {
            **data,
            "client_id": self.tokens["client_id"],
            "client_secret": self.tokens["client_secret"],
        }
        status, body = await self._async_send("/oauth2/token", payload)
        if status in (400, 401, 403):
            raise NetatmoAuthError(f"autorisation refusée ({body.get('error') or status})")
        if status != 200 or not body.get("access_token") or not body.get("refresh_token"):
            raise NetatmoError(f"jeton non obtenu (HTTP {status})")
        self.tokens.update(
            access_token=body["access_token"],
            refresh_token=body["refresh_token"],
            expires_at=time.time() + float(body.get("expires_in") or 10800),
        )
        if self._save is not None:
            await self._save(dict(self.tokens))

    async def _async_access_token(self, rejected: str | None = None) -> str:
        async with self._lock:
            token = self.tokens.get("access_token")
            expired = time.time() > self.tokens.get("expires_at", 0) - TOKEN_MARGIN
            if not token or expired or token == rejected:
                if not self.tokens.get("refresh_token"):
                    raise NetatmoAuthError("compte non connecté")
                await self._async_token(
                    {
                        "grant_type": "refresh_token",
                        "refresh_token": self.tokens["refresh_token"],
                    }
                )
            return self.tokens["access_token"]

    async def _async_send(
        self, path: str, data: dict[str, Any] | str, token: str | None = None
    ) -> tuple[int, dict[str, Any]]:
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        if isinstance(data, str):  # corps JSON (setstate)
            headers["Content-Type"] = "application/json"
        try:
            async with self._session.post(
                BASE_URL + path, data=data, headers=headers, timeout=TIMEOUT
            ) as response:
                try:
                    body = await response.json(content_type=None)
                except ValueError:
                    body = {}
                return response.status, body if isinstance(body, dict) else {}
        except (aiohttp.ClientError, TimeoutError) as err:
            raise NetatmoError(f"Netatmo injoignable ({type(err).__name__})") from err

    async def _async_call(
        self, path: str, _json: dict[str, Any] | None = None, **data: str
    ) -> dict[str, Any]:
        token = await self._async_access_token()
        payload: dict[str, Any] | str = json.dumps(_json) if _json is not None else data
        for attempt in range(2):
            status, body = await self._async_send(path, payload, token)
            if status == 200 and body.get("status", "ok") == "ok" and not body.get("error"):
                return body.get("body") or {}
            error = body.get("error")
            error = error if isinstance(error, dict) else {}
            if status in (401, 403) and (status == 401 or error.get("code") in _TOKEN_ERRORS):
                if attempt == 0:
                    token = await self._async_access_token(rejected=token)
                    continue
                raise NetatmoAuthError("jeton refusé par Netatmo")
            raise NetatmoError(
                f"{path} : HTTP {status} {error.get('message') or ''}".strip()
            )
        raise NetatmoError(path)  # pragma: no cover

    async def async_get_homes(self) -> dict[str, NetatmoHome]:
        """Domiciles visibles et leurs plannings."""
        return parse_homes(await self._async_call("/api/homesdata"))

    async def async_update_status(self, home: NetatmoHome) -> None:
        """Ajoute température, consigne et état de la chaudière."""
        apply_status(home, await self._async_call("/api/homestatus", home_id=home.id))

    async def async_switch_schedule(self, home: NetatmoHome, schedule_id: str) -> None:
        """Active un planning, en sortant au besoin du mode absent ou hors-gel."""
        if home.selected_id != schedule_id:
            await self._async_call(
                "/api/switchhomeschedule", home_id=home.id, schedule_id=schedule_id
            )
        if home.mode in ("away", "hg"):
            await self._async_call("/api/setthermmode", home_id=home.id, mode="schedule")

    async def async_set_setpoint(
        self, home: NetatmoHome, temperature: float, end: int
    ) -> None:
        """Consigne manuelle jusqu'à ``end`` ; Netatmo revient seul au planning."""
        await self._async_room_state(
            home,
            {
                "therm_setpoint_mode": "manual",
                "therm_setpoint_temperature": temperature,
                "therm_setpoint_end_time": end,
            },
            {"mode": "manual", "temp": str(temperature), "endtime": str(end)},
        )

    async def async_clear_setpoint(self, home: NetatmoHome) -> None:
        """Annule la consigne manuelle et reprend le planning."""
        await self._async_room_state(home, {"therm_setpoint_mode": "home"}, {"mode": "home"})

    async def _async_room_state(
        self, home: NetatmoHome, state: dict[str, Any], legacy: dict[str, str]
    ) -> None:
        """Consigne d'une pièce.

        La gamme Original (Thermo Hub) n'accepte que ``/api/setstate`` ;
        l'ancien Thermostat Intelligent, que ``/api/setroomthermpoint``.
        On essaie le premier, puis le second en cas de refus.
        """
        room = self._room(home)
        try:
            body = await self._async_call(
                "/api/setstate", _json={"home": {"id": home.id, "rooms": [{"id": room, **state}]}}
            )
        except NetatmoAuthError:
            raise
        except NetatmoError as err:
            _LOGGER.debug("setstate refusé (%s), essai de setroomthermpoint", err)
            await self._async_call(
                "/api/setroomthermpoint", home_id=home.id, room_id=room, **legacy
            )
            return
        # setstate répond « ok » même si une pièce est refusée : erreurs dans le corps
        if errors := body.get("errors"):
            raise NetatmoError(f"/api/setstate : consigne refusée ({errors})")

    @staticmethod
    def _room(home: NetatmoHome) -> str:
        if home.room_id is None:
            raise NetatmoError("aucune pièce avec thermostat trouvée")
        return home.room_id

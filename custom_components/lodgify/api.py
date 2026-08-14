"""Client HTTP minimal pour l'API publique Lodgify (v2).

Documentation : https://docs.lodgify.com
Authentification : header ``X-ApiKey``.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any

import aiohttp
from aiohttp import ClientResponseError, ClientSession

from .const import API_BASE_URL, API_TIMEOUT

_LOGGER = logging.getLogger(__name__)

MAX_PAGES = 40
PAGE_SIZE = 50
MAX_RETRIES = 3


class LodgifyApiError(Exception):
    """Erreur générique de l'API Lodgify."""


class LodgifyAuthError(LodgifyApiError):
    """Clé API invalide ou plan Lodgify sans accès à l'API publique."""


class LodgifyRateLimitError(LodgifyApiError):
    """Trop de requêtes (HTTP 429)."""


class LodgifyClient:
    """Petit wrapper asynchrone autour de l'API Lodgify."""

    def __init__(self, session: ClientSession, api_key: str) -> None:
        self._session = session
        self._api_key = api_key

    @property
    def _headers(self) -> dict[str, str]:
        return {
            "X-ApiKey": self._api_key,
            "accept": "application/json",
            "content-type": "application/json",
        }

    async def _request(
        self, method: str, path: str, params: dict[str, Any] | None = None
    ) -> Any:
        url = f"{API_BASE_URL}{path}"
        clean_params: dict[str, Any] = {}
        for key, value in (params or {}).items():
            if value is None:
                continue
            if isinstance(value, bool):
                clean_params[key] = "true" if value else "false"
            else:
                clean_params[key] = value

        last_error: Exception | None = None
        for attempt in range(MAX_RETRIES):
            try:
                async with self._session.request(
                    method,
                    url,
                    params=clean_params,
                    headers=self._headers,
                    timeout=aiohttp.ClientTimeout(total=API_TIMEOUT),
                ) as resp:
                    if resp.status in (401, 403):
                        raise LodgifyAuthError(
                            "Clé API refusée par Lodgify (401/403). Vérifie la clé "
                            "et que ton abonnement inclut l'API publique."
                        )
                    if resp.status == 429:
                        retry_after = float(resp.headers.get("Retry-After", 5))
                        last_error = LodgifyRateLimitError(
                            "Limite de débit atteinte (429)"
                        )
                        if attempt < MAX_RETRIES - 1:
                            await asyncio.sleep(min(retry_after, 30))
                            continue
                        raise last_error
                    if resp.status >= 500:
                        last_error = LodgifyApiError(
                            f"Erreur serveur Lodgify {resp.status} sur {path}"
                        )
                        if attempt < MAX_RETRIES - 1:
                            await asyncio.sleep(2 * (attempt + 1))
                            continue
                        raise last_error
                    if resp.status >= 400:
                        body = await resp.text()
                        raise LodgifyApiError(
                            f"HTTP {resp.status} sur {path} : {body[:300]}"
                        )
                    if resp.content_type and "json" not in resp.content_type:
                        return await resp.text()
                    return await resp.json()
            except (LodgifyAuthError, LodgifyApiError):
                raise
            except (ClientResponseError, aiohttp.ClientError, asyncio.TimeoutError) as err:
                last_error = LodgifyApiError(f"Erreur réseau vers Lodgify : {err}")
                if attempt < MAX_RETRIES - 1:
                    await asyncio.sleep(2 * (attempt + 1))
                    continue
                raise last_error from err

        raise last_error or LodgifyApiError("Échec inconnu")

    # -- Endpoints ----------------------------------------------------------

    async def async_get_properties(self) -> list[dict[str, Any]]:
        """Liste des logements."""
        items: list[dict[str, Any]] = []
        for page in range(1, MAX_PAGES + 1):
            data = await self._request(
                "GET",
                "/v2/properties",
                {"includeCount": True, "includeInOut": True, "page": page, "size": PAGE_SIZE},
            )
            batch = _extract_items(data)
            items.extend(batch)
            if len(batch) < PAGE_SIZE:
                break
        return items

    async def async_get_bookings(
        self,
        stay_filter: str = "Upcoming",
        stay_filter_date: str | None = None,
        include_external: bool = True,
    ) -> list[dict[str, Any]]:
        """Liste des réservations pour un filtre donné.

        ``stay_filter`` : Upcoming | Current | Historic | All | ArrivalDate |
        DepartureDate. Avec ArrivalDate/DepartureDate, ``stay_filter_date``
        (AAAA-MM-JJ) est requis.
        """
        items: list[dict[str, Any]] = []
        for page in range(1, MAX_PAGES + 1):
            data = await self._request(
                "GET",
                "/v2/reservations/bookings",
                {
                    "page": page,
                    "size": PAGE_SIZE,
                    "includeCount": True,
                    "includeTransactions": False,
                    "includeExternal": include_external,
                    "includeQuoteDetails": False,
                    "stayFilter": stay_filter,
                    "stayFilterDate": stay_filter_date,
                    "trash": "false",
                },
            )
            batch = _extract_items(data)
            items.extend(batch)
            if len(batch) < PAGE_SIZE:
                break
        return items

    async def async_get_booking(self, booking_id: int | str) -> dict[str, Any]:
        """Détail d'une réservation."""
        data = await self._request(
            "GET",
            f"/v2/reservations/bookings/{booking_id}",
            {"includeTransactions": False, "includeExternal": True},
        )
        return data if isinstance(data, dict) else {}

    async def async_validate(self) -> list[dict[str, Any]]:
        """Vérifie la clé API en récupérant les logements."""
        return await self.async_get_properties()


def _extract_items(data: Any) -> list[dict[str, Any]]:
    """Normalise la réponse paginée de Lodgify en liste de dicts."""
    if data is None:
        return []
    if isinstance(data, list):
        return [item for item in data if isinstance(item, dict)]
    if isinstance(data, dict):
        for key in ("items", "Items", "data", "results"):
            value = data.get(key)
            if isinstance(value, list):
                return [item for item in value if isinstance(item, dict)]
        # Réponse à objet unique
        if "id" in data or "Id" in data:
            return [data]
    _LOGGER.debug("Réponse Lodgify inattendue : %s", str(data)[:300])
    return []

"""Intégration Lodgify pour Home Assistant."""

from __future__ import annotations

import logging
from datetime import timedelta
from typing import Any

import voluptuous as vol
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, ServiceCall, ServiceResponse, SupportsResponse
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import device_registry as dr
from homeassistant.util import dt as dt_util

from .const import (
    ATTR_DONE,
    ATTR_END_DATE,
    ATTR_PROPERTY_ID,
    ATTR_START_DATE,
    ATTR_UID,
    DOMAIN,
    MANUFACTURER,
    SERVICE_GET_BOOKINGS,
    SERVICE_GET_CLEANINGS,
    SERVICE_MARK_CLEANING,
    SERVICE_REFRESH,
)
from .coordinator import LodgifyCoordinator

_LOGGER = logging.getLogger(__name__)

PLATFORMS: list[Platform] = [
    Platform.BINARY_SENSOR,
    Platform.CALENDAR,
    Platform.SENSOR,
    Platform.TODO,
]

RANGE_SCHEMA = vol.Schema(
    {
        vol.Optional(ATTR_START_DATE): cv.date,
        vol.Optional(ATTR_END_DATE): cv.date,
        vol.Optional(ATTR_PROPERTY_ID): cv.string,
    }
)

MARK_SCHEMA = vol.Schema(
    {
        vol.Required(ATTR_UID): cv.string,
        vol.Optional(ATTR_DONE, default=True): cv.boolean,
    }
)


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Configure une entrée Lodgify."""
    coordinator = LodgifyCoordinator(hass, entry)
    await coordinator.async_config_entry_first_refresh()

    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = coordinator

    # L'appareil « compte » doit exister avant les appareils logement, qui le
    # référencent en via_device.
    dr.async_get(hass).async_get_or_create(
        config_entry_id=entry.entry_id,
        identifiers={(DOMAIN, entry.entry_id)},
        manufacturer=MANUFACTURER,
        name="Lodgify",
        model="Compte Lodgify",
        configuration_url="https://app.lodgify.com",
    )

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_async_reload_entry))

    _async_register_services(hass)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Décharge une entrée."""
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unload_ok:
        hass.data.setdefault(DOMAIN, {}).pop(entry.entry_id, None)
        if not hass.data[DOMAIN]:
            for service in (
                SERVICE_REFRESH,
                SERVICE_GET_CLEANINGS,
                SERVICE_GET_BOOKINGS,
                SERVICE_MARK_CLEANING,
            ):
                hass.services.async_remove(DOMAIN, service)
    return unload_ok


async def _async_reload_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Recharge après modification des options."""
    await hass.config_entries.async_reload(entry.entry_id)


def _coordinators(hass: HomeAssistant) -> list[LodgifyCoordinator]:
    return list(hass.data.get(DOMAIN, {}).values())


def _async_register_services(hass: HomeAssistant) -> None:
    """Enregistre les services (une seule fois)."""
    if hass.services.has_service(DOMAIN, SERVICE_GET_CLEANINGS):
        return

    async def _refresh(call: ServiceCall) -> None:
        for coordinator in _coordinators(hass):
            await coordinator.async_request_refresh()

    def _range(call: ServiceCall) -> tuple[Any, Any, str | None]:
        today = dt_util.now().date()
        start = call.data.get(ATTR_START_DATE, today)
        end = call.data.get(ATTR_END_DATE, start + timedelta(days=7))
        return start, end, call.data.get(ATTR_PROPERTY_ID)

    async def _get_cleanings(call: ServiceCall) -> ServiceResponse:
        start, end, property_id = _range(call)
        results: list[dict[str, Any]] = []
        for coordinator in _coordinators(hass):
            for cleaning in coordinator.data.cleanings:
                if cleaning.day < start or cleaning.day > end:
                    continue
                if property_id and cleaning.property_id != str(property_id):
                    continue
                results.append(cleaning.as_dict())
        results.sort(key=lambda c: c["start"])
        return {"count": len(results), "cleanings": results}

    async def _get_bookings(call: ServiceCall) -> ServiceResponse:
        start, end, property_id = _range(call)
        results: list[dict[str, Any]] = []
        for coordinator in _coordinators(hass):
            for booking in coordinator.data.bookings:
                if not booking.arrival or not booking.departure:
                    continue
                if booking.departure < start or booking.arrival > end:
                    continue
                if property_id and booking.property_id != str(property_id):
                    continue
                results.append(booking.as_dict())
        results.sort(key=lambda b: b["arrival"] or "")
        return {"count": len(results), "bookings": results}

    async def _mark_cleaning(call: ServiceCall) -> None:
        uid = call.data[ATTR_UID]
        done = call.data[ATTR_DONE]
        for coordinator in _coordinators(hass):
            entity = getattr(coordinator, "todo_entity", None)
            if entity is not None:
                await entity.async_set_done(uid, done)

    hass.services.async_register(DOMAIN, SERVICE_REFRESH, _refresh)
    hass.services.async_register(
        DOMAIN,
        SERVICE_GET_CLEANINGS,
        _get_cleanings,
        schema=RANGE_SCHEMA,
        supports_response=SupportsResponse.ONLY,
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_GET_BOOKINGS,
        _get_bookings,
        schema=RANGE_SCHEMA,
        supports_response=SupportsResponse.ONLY,
    )
    hass.services.async_register(
        DOMAIN, SERVICE_MARK_CLEANING, _mark_cleaning, schema=MARK_SCHEMA
    )

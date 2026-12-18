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
    ATTR_BOOKING_ID,
    ATTR_CODE,
    ATTR_DONE,
    ATTR_DUE_ONLY,
    ATTR_NOTIFIED,
    ATTR_PENDING_ONLY,
    ATTR_UIDS,
    ATTR_END_DATE,
    ATTR_PROPERTY_ID,
    ATTR_PROVIDER,
    ATTR_START_DATE,
    ATTR_UID,
    ATTR_VALID_FROM,
    ATTR_VALID_UNTIL,
    DOMAIN,
    MANUFACTURER,
    SERVICE_GET_BOOKINGS,
    SERVICE_GET_CLEANINGS,
    SERVICE_GET_LAUNDRY,
    SERVICE_CLEAR_ACCESS_CODE,
    SERVICE_MARK_LAUNDRY_NOTIFIED,
    SERVICE_MARK_CLEANING,
    SERVICE_REFRESH,
    SERVICE_SET_ACCESS_CODE,
)
from .coordinator import LodgifyCoordinator
from .linen import render_messages
from .netatmo_manager import (
    async_clear_issues,
    async_create_netatmo,
    state_store,
    token_store,
)
from .stay_manager import LodgifyStayCoordinator

_LOGGER = logging.getLogger(__name__)

PLATFORMS: list[Platform] = [
    Platform.BINARY_SENSOR,
    Platform.CALENDAR,
    Platform.CLIMATE,
    Platform.NUMBER,
    Platform.SELECT,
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

SET_CODE_SCHEMA = vol.Schema(
    {
        vol.Required(ATTR_BOOKING_ID): cv.string,
        vol.Required(ATTR_CODE): cv.string,
        vol.Optional(ATTR_VALID_FROM): cv.datetime,
        vol.Optional(ATTR_VALID_UNTIL): cv.datetime,
        vol.Optional(ATTR_PROVIDER): cv.string,
    }
)

CLEAR_CODE_SCHEMA = vol.Schema({vol.Required(ATTR_BOOKING_ID): cv.string})

LAUNDRY_SCHEMA = vol.Schema(
    {
        vol.Optional(ATTR_START_DATE): cv.date,
        vol.Optional(ATTR_END_DATE): cv.date,
        vol.Optional(ATTR_PROPERTY_ID): cv.string,
        vol.Optional(ATTR_DUE_ONLY, default=False): cv.boolean,
        vol.Optional(ATTR_PENDING_ONLY, default=False): cv.boolean,
    }
)

MARK_LAUNDRY_SCHEMA = vol.Schema(
    {
        vol.Required(ATTR_UIDS): vol.All(cv.ensure_list, [cv.string]),
        vol.Optional(ATTR_NOTIFIED, default=True): cv.boolean,
    }
)


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Configure une entrée Lodgify."""
    coordinator = LodgifyCoordinator(hass, entry)
    await coordinator.async_load_access_codes()
    await coordinator.async_load_laundry()
    await coordinator.async_config_entry_first_refresh()

    # Cycle de séjour : recalcul local à la minute, sans appel réseau.
    coordinator.stay = LodgifyStayCoordinator(hass, coordinator)
    await coordinator.stay.async_config_entry_first_refresh()
    entry.async_on_unload(
        coordinator.async_add_listener(coordinator.stay.async_update_listeners_soon)
    )

    # Planning de chauffe : contrôle à la minute, bascule seulement au besoin.
    coordinator.netatmo = await async_create_netatmo(hass, coordinator)
    if coordinator.netatmo is not None:
        entry.async_on_unload(
            coordinator.stay.async_add_listener(coordinator.netatmo.async_tick)
        )
        # Un abonné permanent garde les relances actives, même sans entité.
        entry.async_on_unload(coordinator.netatmo.async_add_listener(lambda: None))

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
                SERVICE_SET_ACCESS_CODE,
                SERVICE_CLEAR_ACCESS_CODE,
                SERVICE_GET_LAUNDRY,
                SERVICE_MARK_LAUNDRY_NOTIFIED,
            ):
                hass.services.async_remove(DOMAIN, service)
    return unload_ok


async def async_remove_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Efface les secrets Netatmo avec l'entrée."""
    await token_store(hass, entry.entry_id).async_remove()
    await state_store(hass, entry.entry_id).async_remove()
    async_clear_issues(hass, entry.entry_id)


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
    async def _set_access_code(call: ServiceCall) -> None:
        booking_id = str(call.data[ATTR_BOOKING_ID])
        payload = {
            "code": call.data[ATTR_CODE],
            "provider": call.data.get(ATTR_PROVIDER),
            "valid_from": call.data[ATTR_VALID_FROM].isoformat()
            if call.data.get(ATTR_VALID_FROM)
            else None,
            "valid_until": call.data[ATTR_VALID_UNTIL].isoformat()
            if call.data.get(ATTR_VALID_UNTIL)
            else None,
            "created_at": dt_util.now().isoformat(),
        }
        for coordinator in _coordinators(hass):
            if any(b.id == booking_id for b in coordinator.data.bookings):
                await coordinator.async_set_access_code(booking_id, payload)
                return
        # Réservation inconnue (hors horizon) : on enregistre quand même sur la
        # première entrée, le code sera purgé s'il reste orphelin.
        for coordinator in _coordinators(hass):
            await coordinator.async_set_access_code(booking_id, payload)
            return

    async def _clear_access_code(call: ServiceCall) -> None:
        booking_id = str(call.data[ATTR_BOOKING_ID])
        for coordinator in _coordinators(hass):
            await coordinator.async_clear_access_code(booking_id)
            stay = getattr(coordinator, "stay", None)
            if stay is not None:
                stay.forget_code_request(booking_id)

    async def _get_laundry(call: ServiceCall) -> ServiceResponse:
        today = dt_util.now().date()
        due_only = call.data[ATTR_DUE_ONLY]
        pending_only = call.data[ATTR_PENDING_ONLY]
        start = call.data.get(ATTR_START_DATE, today)
        default_span = 90 if due_only else 14
        end = call.data.get(ATTR_END_DATE, start + timedelta(days=default_span))
        property_id = call.data.get(ATTR_PROPERTY_ID)

        selected = []
        signature = ""
        for coordinator in _coordinators(hass):
            for run in coordinator.data.laundry:
                if run.departure < start or run.departure > end:
                    continue
                if property_id and run.property_id != str(property_id):
                    continue
                if due_only and run.notify_by > today:
                    continue
                status = coordinator.laundry_status(run)
                if pending_only and status["notified"]:
                    continue
                selected.append((run, status))
                signature = signature or coordinator.linen_rules_for(run.property_id).signature

        selected.sort(key=lambda item: (item[0].departure, item[0].property_name))
        runs = [run for run, _ in selected]
        warnings = [w for run in runs for w in run.warnings]
        return {
            "count": len(runs),
            "runs": [{**run.as_dict(), **status} for run, status in selected],
            "warnings": warnings,
            **render_messages(runs, signature),
        }

    async def _mark_laundry_notified(call: ServiceCall) -> ServiceResponse:
        uids = call.data[ATTR_UIDS]
        notified = call.data[ATTR_NOTIFIED]
        done: list[str] = []
        for coordinator in _coordinators(hass):
            done += await coordinator.async_mark_laundry(uids, notified)
        unknown = [uid for uid in uids if uid not in done]
        if unknown:
            _LOGGER.warning("Lots de linge inconnus ou déjà dans cet état : %s", unknown)
        return {"updated": done, "unknown": unknown}

    hass.services.async_register(
        DOMAIN,
        SERVICE_GET_LAUNDRY,
        _get_laundry,
        schema=LAUNDRY_SCHEMA,
        supports_response=SupportsResponse.ONLY,
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_MARK_LAUNDRY_NOTIFIED,
        _mark_laundry_notified,
        schema=MARK_LAUNDRY_SCHEMA,
        supports_response=SupportsResponse.OPTIONAL,
    )
    hass.services.async_register(
        DOMAIN, SERVICE_MARK_CLEANING, _mark_cleaning, schema=MARK_SCHEMA
    )
    hass.services.async_register(
        DOMAIN, SERVICE_SET_ACCESS_CODE, _set_access_code, schema=SET_CODE_SCHEMA
    )
    hass.services.async_register(
        DOMAIN, SERVICE_CLEAR_ACCESS_CODE, _clear_access_code, schema=CLEAR_CODE_SCHEMA
    )

"""Diagnostics de l'intégration Lodgify."""

from __future__ import annotations

from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant

from .const import CONF_API_KEY, DOMAIN
from .coordinator import LodgifyCoordinator

TO_REDACT = {
    CONF_API_KEY,
    "guest_email",
    "guest_phone",
    "guest_name",
    "email",
    "phone",
    "departing_guest",
    "arriving_guest",
}


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: ConfigEntry
) -> dict[str, Any]:
    """Diagnostics anonymisés."""
    coordinator: LodgifyCoordinator = hass.data[DOMAIN][entry.entry_id]
    data = coordinator.data
    return {
        "entry": async_redact_data(dict(entry.data), TO_REDACT),
        "options": dict(entry.options),
        "properties": [
            {"id": p["id"], "name": p["name"]} for p in data.properties.values()
        ],
        "bookings_count": len(data.bookings),
        "cleanings_count": len(data.cleanings),
        "bookings": async_redact_data(
            [b.as_dict() for b in data.bookings[:20]], TO_REDACT
        ),
        "cleanings": async_redact_data(
            [c.as_dict() for c in data.cleanings[:20]], TO_REDACT
        ),
    }

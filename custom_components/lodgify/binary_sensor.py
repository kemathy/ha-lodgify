"""Capteurs binaires Lodgify."""

from __future__ import annotations

from typing import Any

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.util import dt as dt_util

from .const import DOMAIN
from .coordinator import LodgifyCoordinator
from .entity import LodgifyPropertyEntity


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    """Crée les capteurs binaires."""
    coordinator: LodgifyCoordinator = hass.data[DOMAIN][entry.entry_id]
    entities: list[BinarySensorEntity] = []
    for property_id in coordinator.data.properties:
        entities.append(LodgifyOccupiedSensor(coordinator, property_id))
        entities.append(LodgifyCleaningTodaySensor(coordinator, property_id))
    async_add_entities(entities)


class LodgifyOccupiedSensor(LodgifyPropertyEntity, BinarySensorEntity):
    """Le logement est-il occupé aujourd'hui ?"""

    _attr_device_class = BinarySensorDeviceClass.OCCUPANCY

    def __init__(self, coordinator: LodgifyCoordinator, property_id: str) -> None:
        super().__init__(coordinator, property_id, "occupied")
        self._attr_name = "Occupé"

    @property
    def is_on(self) -> bool:
        today = dt_util.now().date()
        return any(
            b.is_active and b.arrival and b.departure and b.arrival <= today < b.departure
            for b in self.coordinator.data.bookings_for(self._property_id)
        )


class LodgifyCleaningTodaySensor(LodgifyPropertyEntity, BinarySensorEntity):
    """Un ménage est-il prévu aujourd'hui pour ce logement ?"""

    _attr_icon = "mdi:broom"

    def __init__(self, coordinator: LodgifyCoordinator, property_id: str) -> None:
        super().__init__(coordinator, property_id, "cleaning_today")
        self._attr_name = "Ménage aujourd'hui"

    @property
    def is_on(self) -> bool:
        today = dt_util.now().date()
        return any(
            c.day == today for c in self.coordinator.data.cleanings_for(self._property_id)
        )

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        today = dt_util.now().date()
        items = [
            c.as_dict()
            for c in self.coordinator.data.cleanings_for(self._property_id)
            if c.day == today
        ]
        return {"cleanings": items}

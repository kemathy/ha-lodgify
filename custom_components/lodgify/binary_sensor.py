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

from .const import DOMAIN, PHASE_PREPARATION
from .coordinator import LodgifyCoordinator
from .entity import (
    LodgifyBaseEntity,
    LodgifyNetatmoEntity,
    LodgifyPropertyEntity,
    LodgifyStayListenerMixin,
)


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    """Crée les capteurs binaires."""
    coordinator: LodgifyCoordinator = hass.data[DOMAIN][entry.entry_id]
    entities: list[BinarySensorEntity] = [LodgifyApiSensor(coordinator)]
    for property_id in coordinator.data.properties:
        entities.append(LodgifyOccupiedSensor(coordinator, property_id))
        entities.append(LodgifyCleaningTodaySensor(coordinator, property_id))
        entities.append(LodgifyPreparationSensor(coordinator, property_id))
    if coordinator.netatmo is not None:
        entities.append(LodgifyNetatmoSensor(coordinator))
        entities += [
            LodgifyBoilerSensor(coordinator, property_id)
            for property_id in coordinator.netatmo.rules
            if property_id in coordinator.data.properties
        ]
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


class LodgifyPreparationSensor(LodgifyStayListenerMixin, LodgifyPropertyEntity, BinarySensorEntity):
    """Préparation en cours : le logement doit être en chauffe pour l'arrivée."""

    _attr_icon = "mdi:radiator"

    def __init__(self, coordinator: LodgifyCoordinator, property_id: str) -> None:
        super().__init__(coordinator, property_id, "preparation")
        self._attr_name = "Préparation"

    def _stay(self):
        stay = getattr(self.coordinator, "stay", None)
        return stay.state_for(self._property_id) if stay else None

    @property
    def is_on(self) -> bool:
        state = self._stay()
        return bool(state and state.phase == PHASE_PREPARATION)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        state = self._stay()
        return state.as_dict() if state else {}


class LodgifyApiSensor(LodgifyBaseEntity, BinarySensorEntity):
    """Connexion à l'API Lodgify : `on` si la dernière synchronisation a réussi.

    Reste disponible même quand l'API ne répond pas : c'est justement son rôle
    de le signaler à une automatisation.
    """

    _attr_device_class = BinarySensorDeviceClass.CONNECTIVITY

    def __init__(self, coordinator: LodgifyCoordinator) -> None:
        super().__init__(coordinator, "api")
        self._attr_name = "Connexion API"

    @property
    def available(self) -> bool:
        return True

    @property
    def is_on(self) -> bool:
        return bool(self.coordinator.last_update_success)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        data = self.coordinator.data
        last_success = data.last_success if data else None
        coordinator = self.coordinator
        return {
            "last_success": last_success.isoformat() if last_success else None,
            "last_attempt": coordinator.last_attempt.isoformat()
            if coordinator.last_attempt
            else None,
            "last_failure": coordinator.last_failure.isoformat()
            if coordinator.last_failure
            else None,
            "consecutive_failures": coordinator.consecutive_failures,
            "last_error": coordinator.last_error,
        }


class LodgifyBoilerSensor(LodgifyNetatmoEntity, BinarySensorEntity):
    """La chaudière est-elle sollicitée par le thermostat ?"""

    _attr_device_class = BinarySensorDeviceClass.HEAT

    def __init__(self, coordinator: LodgifyCoordinator, property_id: str) -> None:
        super().__init__(coordinator, property_id, "boiler")
        self._attr_name = "Chaudière"

    @property
    def is_on(self) -> bool | None:
        return self.home.boiler if self.home else None


class LodgifyNetatmoSensor(LodgifyBaseEntity, BinarySensorEntity):
    """Connexion à Netatmo : toujours disponible, pour pouvoir alerter."""

    _attr_device_class = BinarySensorDeviceClass.CONNECTIVITY

    def __init__(self, coordinator: LodgifyCoordinator) -> None:
        super().__init__(coordinator, "netatmo")
        self._attr_name = "Connexion Netatmo"

    @property
    def available(self) -> bool:
        return True

    @property
    def is_on(self) -> bool:
        return bool(self.coordinator.netatmo.last_update_success)

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self.async_on_remove(
            self.coordinator.netatmo.async_add_listener(self.async_write_ha_state)
        )

"""Durée et plafond des consignes manuelles du thermostat."""

from __future__ import annotations

from homeassistant.components.number import NumberDeviceClass, NumberMode, RestoreNumber
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import UnitOfTemperature, UnitOfTime
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN, NETATMO_MAX_SETPOINT
from .coordinator import LodgifyCoordinator
from .entity import LodgifyNetatmoEntity


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    """Crée les réglages de consigne manuelle par logement relié à Netatmo."""
    coordinator: LodgifyCoordinator = hass.data[DOMAIN][entry.entry_id]
    if coordinator.netatmo is not None:
        async_add_entities(
            entity(coordinator, property_id)
            for property_id in coordinator.netatmo.rules
            for entity in (LodgifyManualHours, LodgifyMaxManualTemperature)
            if property_id in coordinator.data.properties
        )


class LodgifyManualHours(LodgifyNetatmoEntity, RestoreNumber):
    """Durée appliquée aux prochaines consignes manuelles.

    Reprend le réglage de l'app Netatmo tant qu'on ne l'a pas changée ici.
    """

    _attr_device_class = NumberDeviceClass.DURATION
    _attr_native_unit_of_measurement = UnitOfTime.HOURS
    _attr_native_min_value = 0.5
    _attr_native_max_value = 24
    _attr_native_step = 0.5
    _attr_mode = NumberMode.BOX
    _attr_icon = "mdi:timer-outline"

    def __init__(self, coordinator: LodgifyCoordinator, property_id: str) -> None:
        super().__init__(coordinator, property_id, "manual_hours")
        self._attr_name = "Durée de la consigne manuelle"

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        state = await self.async_get_last_state()
        data = await self.async_get_last_number_data()
        if state and state.attributes.get("custom") and data and data.native_value:
            self.netatmo.manual_hours[self._property_id] = data.native_value

    @property
    def native_value(self) -> float:
        return self.netatmo.hours_for(self._property_id)

    @property
    def extra_state_attributes(self) -> dict[str, bool]:
        return {"custom": self._property_id in self.netatmo.manual_hours}

    async def async_set_native_value(self, value: float) -> None:
        self.netatmo.manual_hours[self._property_id] = value
        self.async_write_ha_state()


class LodgifyMaxManualTemperature(LodgifyNetatmoEntity, RestoreNumber):
    """Plafond des consignes manuelles ; au maximum (30 °C), aucun plafond."""

    _attr_device_class = NumberDeviceClass.TEMPERATURE
    _attr_native_unit_of_measurement = UnitOfTemperature.CELSIUS
    _attr_native_min_value = 15
    _attr_native_max_value = NETATMO_MAX_SETPOINT
    _attr_native_step = 0.5
    _attr_mode = NumberMode.BOX
    _attr_icon = "mdi:thermometer-chevron-up"

    def __init__(self, coordinator: LodgifyCoordinator, property_id: str) -> None:
        super().__init__(coordinator, property_id, "max_manual_temperature")
        self._attr_name = "Plafond de la consigne manuelle"

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        data = await self.async_get_last_number_data()
        if data and data.native_value:
            self.netatmo.max_manual[self._property_id] = float(data.native_value)

    @property
    def native_value(self) -> float:
        return self.netatmo.cap_for(self._property_id)

    async def async_set_native_value(self, value: float) -> None:
        self.netatmo.max_manual[self._property_id] = value
        # Relit Netatmo aussitôt : une consigne déjà trop haute est corrigée.
        await self.netatmo.async_refresh()

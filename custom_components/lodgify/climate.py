"""Thermostat Netatmo d'un logement."""

from __future__ import annotations

from typing import Any

from homeassistant.components.climate import (
    ClimateEntity,
    ClimateEntityFeature,
    HVACAction,
    HVACMode,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import ATTR_TEMPERATURE, PRECISION_HALVES, UnitOfTemperature
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.util import dt as dt_util

from .const import DOMAIN, NETATMO_MAX_SETPOINT
from .coordinator import LodgifyCoordinator
from .entity import LodgifyNetatmoEntity
from .netatmo import NetatmoError


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    """Crée un thermostat par logement relié à Netatmo."""
    coordinator: LodgifyCoordinator = hass.data[DOMAIN][entry.entry_id]
    if coordinator.netatmo is not None:
        async_add_entities(
            LodgifyThermostat(coordinator, property_id)
            for property_id in coordinator.netatmo.rules
            if property_id in coordinator.data.properties
        )


class LodgifyThermostat(LodgifyNetatmoEntity, ClimateEntity):
    """Auto = planning Netatmo ; Chauffage = consigne manuelle temporaire.

    Pas de mode « arrêt », pour ne pas couper le chauffage par erreur.
    """

    _attr_temperature_unit = UnitOfTemperature.CELSIUS
    _attr_hvac_modes = [HVACMode.AUTO, HVACMode.HEAT]  # noqa: RUF012
    _attr_supported_features = ClimateEntityFeature.TARGET_TEMPERATURE
    _attr_min_temp = 7
    _attr_target_temperature_step = PRECISION_HALVES

    def __init__(self, coordinator: LodgifyCoordinator, property_id: str) -> None:
        super().__init__(coordinator, property_id, "thermostat")
        self._attr_name = "Thermostat"

    @property
    def current_temperature(self) -> float | None:
        return self.home.temperature if self.home else None

    @property
    def target_temperature(self) -> float | None:
        return self.home.setpoint if self.home else None

    @property
    def max_temp(self) -> float:
        """25 °C, ou le plafond des consignes manuelles s'il est réglé."""
        cap = self.netatmo.cap_for(self._property_id)
        return cap if cap < NETATMO_MAX_SETPOINT else 25

    @property
    def hvac_mode(self) -> HVACMode | None:
        if self.home is None:
            return None
        return HVACMode.HEAT if self.home.manual else HVACMode.AUTO

    @property
    def hvac_action(self) -> HVACAction | None:
        if self.home is None or self.home.boiler is None:
            return None
        return HVACAction.HEATING if self.home.boiler else HVACAction.IDLE

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        home = self.home
        end = home.setpoint_end if home and home.manual else None
        return {
            "manual_until": dt_util.utc_from_timestamp(end).isoformat() if end else None
        }

    async def async_set_temperature(self, **kwargs: Any) -> None:
        if kwargs.get("hvac_mode") == HVACMode.AUTO:
            await self._async_apply(None)
        elif (temperature := kwargs.get(ATTR_TEMPERATURE)) is not None:
            await self._async_apply(temperature)

    async def async_set_hvac_mode(self, hvac_mode: HVACMode) -> None:
        if hvac_mode == HVACMode.AUTO:
            await self._async_apply(None)
        elif (temperature := self.target_temperature) is not None:
            await self._async_apply(temperature)

    async def _async_apply(self, temperature: float | None) -> None:
        try:
            await self.netatmo.async_set_temperature(self._property_id, temperature)
        except NetatmoError as err:
            raise HomeAssistantError(f"Netatmo : {err}") from err

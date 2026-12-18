"""Planning de chauffe Netatmo, par logement."""

from __future__ import annotations

from typing import Any

from homeassistant.components.select import SelectEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .coordinator import LodgifyCoordinator
from .entity import LodgifyNetatmoEntity
from .netatmo import NetatmoError


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    """Crée un sélecteur par logement relié à Netatmo."""
    coordinator: LodgifyCoordinator = hass.data[DOMAIN][entry.entry_id]
    if coordinator.netatmo is not None:
        async_add_entities(
            LodgifyHeatingPlanSelect(coordinator, property_id)
            for property_id in coordinator.netatmo.rules
            if property_id in coordinator.data.properties
        )


class LodgifyHeatingPlanSelect(LodgifyNetatmoEntity, SelectEntity):
    """Planning actif ; le modifier ici vaut jusqu'à la prochaine bascule."""

    _attr_icon = "mdi:calendar-clock"

    def __init__(self, coordinator: LodgifyCoordinator, property_id: str) -> None:
        super().__init__(coordinator, property_id, "heating_plan")
        self._attr_name = "Planning de chauffe"

    @property
    def _labels(self) -> dict[str, str]:
        """Libellé → identifiant, en distinguant les plannings homonymes."""
        labels: dict[str, str] = {}
        for schedule_id, name in (self.home.schedules if self.home else {}).items():
            labels[name if name not in labels else f"{name} ({schedule_id[-4:]})"] = schedule_id
        return labels

    @property
    def options(self) -> list[str]:
        return list(self._labels)

    @property
    def current_option(self) -> str | None:
        home = self.home
        return next(
            (label for label, sid in self._labels.items() if sid == home.selected_id), None
        ) if home else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        target = self.netatmo.target_for(self._property_id)
        home = self.home
        if target is None:
            return {}
        return {
            "season": target.season,
            "occupied": target.occupied,
            "planned_schedule": home.schedules.get(target.schedule_id) if home else None,
            "automatic": self.netatmo.rules[self._property_id].enabled,
            "pending": self.netatmo.rules[self._property_id].enabled
            and self.netatmo.applied.get(self._property_id) != target.key,
            "mode": home.mode if home else None,
        }

    async def async_select_option(self, option: str) -> None:
        try:
            await self.netatmo.async_select_schedule(self._property_id, self._labels[option])
        except NetatmoError as err:
            raise HomeAssistantError(f"Netatmo : {err}") from err

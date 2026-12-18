"""Classes de base des entités Lodgify."""

from __future__ import annotations

from typing import Any

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN, MANUFACTURER
from .coordinator import LodgifyCoordinator
from .netatmo import NetatmoHome
from .netatmo_manager import NetatmoCoordinator


class LodgifyBaseEntity(CoordinatorEntity[LodgifyCoordinator]):
    """Entité globale (tous logements confondus)."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: LodgifyCoordinator, key: str) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{coordinator.entry.entry_id}_{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, coordinator.entry.entry_id)},
            name="Lodgify",
            manufacturer=MANUFACTURER,
            model="Compte Lodgify",
            configuration_url="https://app.lodgify.com",
        )


class LodgifyStayListenerMixin:
    """S'abonne au coordinateur du cycle de séjour, qui tourne à la minute.

    Sans cela, les entités ne se rafraîchiraient qu'au rythme du polling de
    l'API — soit un quart d'heure de retard sur un changement de phase.
    """

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        stay = getattr(self.coordinator, "stay", None)
        if stay is not None:
            self.async_on_remove(stay.async_add_listener(self.async_write_ha_state))


class LodgifyPropertyEntity(CoordinatorEntity[LodgifyCoordinator]):
    """Entité rattachée à un logement."""

    _attr_has_entity_name = True

    def __init__(
        self, coordinator: LodgifyCoordinator, property_id: str, key: str
    ) -> None:
        super().__init__(coordinator)
        self._property_id = property_id
        self._attr_unique_id = f"{coordinator.entry.entry_id}_{property_id}_{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, f"{coordinator.entry.entry_id}_{property_id}")},
            via_device=(DOMAIN, coordinator.entry.entry_id),
            name=self.property_name,
            manufacturer=MANUFACTURER,
            model="Logement",
            configuration_url="https://app.lodgify.com",
        )

    @property
    def property_name(self) -> str:
        prop = (self.coordinator.data.properties or {}).get(self._property_id, {})
        return prop.get("name") or f"Logement {self._property_id}"

    @property
    def _property(self) -> dict[str, Any]:
        return (self.coordinator.data.properties or {}).get(self._property_id, {})


class LodgifyNetatmoEntity(LodgifyStayListenerMixin, LodgifyPropertyEntity):
    """Entité de chauffage d'un logement relié à Netatmo."""

    @property
    def netatmo(self) -> NetatmoCoordinator:
        return self.coordinator.netatmo

    @property
    def home(self) -> NetatmoHome | None:
        return self.netatmo.home_for(self._property_id)

    @property
    def available(self) -> bool:
        return self.netatmo.last_update_success and self.home is not None

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self.async_on_remove(self.netatmo.async_add_listener(self.async_write_ha_state))

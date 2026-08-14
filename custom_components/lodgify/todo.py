"""Liste de tâches « Ménages » alimentée par Lodgify.

Les tâches sont générées automatiquement depuis les réservations : elles ne
peuvent pas être créées ni supprimées à la main, mais l'équipe de ménage peut
les cocher (l'état « fait » est stocké localement dans Home Assistant).
"""

from __future__ import annotations

import logging
from typing import Any

from homeassistant.components.todo import (
    TodoItem,
    TodoItemStatus,
    TodoListEntity,
    TodoListEntityFeature,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .const import DOMAIN, STORAGE_VERSION
from .coordinator import LodgifyCoordinator
from .entity import LodgifyBaseEntity

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    """Crée la liste de ménages."""
    coordinator: LodgifyCoordinator = hass.data[DOMAIN][entry.entry_id]
    store: Store = Store(hass, STORAGE_VERSION, f"{DOMAIN}.{entry.entry_id}.todo")
    entity = LodgifyCleaningTodoList(coordinator, store)
    await entity.async_load()
    coordinator.todo_entity = entity  # utilisé par le service lodgify.mark_cleaning
    async_add_entities([entity])


class LodgifyCleaningTodoList(LodgifyBaseEntity, TodoListEntity):
    """Liste des ménages à faire."""

    _attr_icon = "mdi:broom"
    _attr_supported_features = TodoListEntityFeature.UPDATE_TODO_ITEM

    def __init__(self, coordinator: LodgifyCoordinator, store: Store) -> None:
        super().__init__(coordinator, "todo_cleanings")
        self._attr_name = "Ménages à faire"
        self._store = store
        self._done: set[str] = set()

    async def async_load(self) -> None:
        """Recharge les ménages déjà cochés."""
        data = await self._store.async_load()
        if isinstance(data, dict):
            self._done = set(data.get("done", []))

    async def _async_save(self) -> None:
        known = {c.uid for c in self.coordinator.data.cleanings}
        self._done &= known  # purge les ménages disparus
        await self._store.async_save({"done": sorted(self._done)})

    @property
    def todo_items(self) -> list[TodoItem]:
        items: list[TodoItem] = []
        for cleaning in self.coordinator.data.cleanings:
            description_parts = []
            if cleaning.turnover:
                description_parts.append("⚠️ Enchaînement le jour même")
            if cleaning.departing_guest:
                description_parts.append(f"Départ : {cleaning.departing_guest}")
            if cleaning.guest_count_out:
                description_parts.append(f"{cleaning.guest_count_out} pers. sortantes")
            if cleaning.arriving_guest:
                description_parts.append(f"Arrivée : {cleaning.arriving_guest}")
            if cleaning.guest_count_in:
                description_parts.append(f"{cleaning.guest_count_in} pers. entrantes")
            if cleaning.next_arrival and not cleaning.turnover:
                description_parts.append(
                    f"Prochaine arrivée le {cleaning.next_arrival.strftime('%d/%m')}"
                )
            description_parts.append(
                f"Créneau {cleaning.start.strftime('%H:%M')}–{cleaning.end.strftime('%H:%M')}"
            )
            if cleaning.departure_day and cleaning.departure_day != cleaning.day:
                description_parts.append(
                    f"Départ le {cleaning.departure_day.strftime('%d/%m')}"
                )
            if cleaning.schedule_reason:
                description_parts.append(cleaning.schedule_reason)
            if cleaning.tight:
                description_parts.append("⚠️ créneau serré")
            description_parts.append(f"Priorité : {cleaning.priority}")

            items.append(
                TodoItem(
                    uid=cleaning.uid,
                    summary=f"{cleaning.property_name} – {cleaning.day.strftime('%d/%m')}"
                    + (" (enchaînement)" if cleaning.turnover else ""),
                    status=TodoItemStatus.COMPLETED
                    if cleaning.uid in self._done
                    else TodoItemStatus.NEEDS_ACTION,
                    due=cleaning.start,
                    description=" • ".join(description_parts)[:2000],
                )
            )
        return items

    async def async_update_todo_item(self, item: TodoItem) -> None:
        """Coche / décoche un ménage."""
        if not item.uid:
            return
        if item.status == TodoItemStatus.COMPLETED:
            self._done.add(item.uid)
        else:
            self._done.discard(item.uid)
        await self._async_save()
        self.async_write_ha_state()

    async def async_set_done(self, uid: str, done: bool) -> None:
        """Utilisé par le service lodgify.mark_cleaning."""
        if done:
            self._done.add(uid)
        else:
            self._done.discard(uid)
        await self._async_save()
        self.async_write_ha_state()

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        today = dt_util.now().date()
        return {
            "pending_today": sum(
                1
                for c in self.coordinator.data.cleanings
                if c.day == today and c.uid not in self._done
            ),
            "done_count": len(self._done),
        }

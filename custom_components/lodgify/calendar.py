"""Calendriers Lodgify : réservations (par logement) et ménages (global)."""

from __future__ import annotations

from datetime import datetime

from homeassistant.components.calendar import CalendarEntity, CalendarEvent
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.util import dt as dt_util

from .const import DOMAIN
from .coordinator import LodgifyCoordinator
from .entity import LodgifyBaseEntity, LodgifyPropertyEntity
from .models import Booking, Cleaning


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    """Crée les calendriers."""
    coordinator: LodgifyCoordinator = hass.data[DOMAIN][entry.entry_id]

    entities: list[CalendarEntity] = [LodgifyCleaningCalendar(coordinator)]
    for property_id in coordinator.data.properties:
        entities.append(LodgifyBookingCalendar(coordinator, property_id))
    async_add_entities(entities)


def _booking_event(booking: Booking) -> CalendarEvent | None:
    if not booking.arrival or not booking.departure:
        return None
    parts = [f"Statut : {booking.status}"]
    if booking.guest_count:
        parts.append(f"{booking.guest_count} personne(s)")
    if booking.source:
        parts.append(f"Source : {booking.source}")
    if booking.guest_phone:
        parts.append(f"Tél : {booking.guest_phone}")
    if booking.notes:
        parts.append(f"Notes : {booking.notes}")
    return CalendarEvent(
        start=booking.arrival,
        end=booking.departure,
        summary=booking.guest_name or f"Réservation {booking.id}",
        description=" | ".join(parts),
        location=booking.property_name,
        uid=f"booking-{booking.id}",
    )


def _cleaning_event(cleaning: Cleaning) -> CalendarEvent:
    parts = [f"Priorité : {cleaning.priority}"]
    if cleaning.departing_guest:
        parts.append(f"Départ : {cleaning.departing_guest}")
    if cleaning.guest_count_out:
        parts.append(f"{cleaning.guest_count_out} personne(s) sortantes")
    if cleaning.turnover:
        parts.append(
            "Enchaînement le jour même"
            + (f" – arrivée {cleaning.arriving_guest}" if cleaning.arriving_guest else "")
        )
    elif cleaning.next_arrival:
        parts.append(f"Prochaine arrivée : {cleaning.next_arrival.isoformat()}")
    else:
        parts.append("Aucune arrivée prévue ensuite")
    if cleaning.schedule_reason:
        parts.append(f"Planification : {cleaning.schedule_reason}")
    if cleaning.departure_day and cleaning.departure_day != cleaning.day:
        parts.append(f"Départ effectif le {cleaning.departure_day.isoformat()}")
    if cleaning.tight:
        parts.append("⚠️ Créneau trop court pour la durée configurée")
    return CalendarEvent(
        start=cleaning.start,
        end=cleaning.end,
        summary=cleaning.summary,
        description=" | ".join(parts),
        location=cleaning.property_name,
        uid=cleaning.uid,
    )


def _overlaps(event: CalendarEvent, start: datetime, end: datetime) -> bool:
    ev_start = event.start
    ev_end = event.end
    if not isinstance(ev_start, datetime):
        ev_start = dt_util.start_of_local_day(ev_start)
    if not isinstance(ev_end, datetime):
        ev_end = dt_util.start_of_local_day(ev_end)
    return ev_start < end and ev_end > start


class LodgifyBookingCalendar(LodgifyPropertyEntity, CalendarEntity):
    """Calendrier des réservations d'un logement."""

    _attr_translation_key = "reservations"
    _attr_icon = "mdi:calendar-account"

    def __init__(self, coordinator: LodgifyCoordinator, property_id: str) -> None:
        super().__init__(coordinator, property_id, "calendar_bookings")
        self._attr_name = "Réservations"

    @property
    def event(self) -> CalendarEvent | None:
        now = dt_util.now()
        today = now.date()
        upcoming: list[CalendarEvent] = []
        for booking in self.coordinator.data.bookings_for(self._property_id):
            if not booking.is_active or not booking.departure:
                continue
            if booking.departure < today:
                continue
            event = _booking_event(booking)
            if event:
                upcoming.append(event)
        upcoming.sort(key=lambda e: e.start if isinstance(e.start, datetime) else dt_util.start_of_local_day(e.start))
        return upcoming[0] if upcoming else None

    async def async_get_events(
        self, hass: HomeAssistant, start_date: datetime, end_date: datetime
    ) -> list[CalendarEvent]:
        events = []
        for booking in self.coordinator.data.bookings_for(self._property_id):
            if not booking.is_active:
                continue
            event = _booking_event(booking)
            if event and _overlaps(event, start_date, end_date):
                events.append(event)
        return events


class LodgifyCleaningCalendar(LodgifyBaseEntity, CalendarEntity):
    """Calendrier des ménages, tous logements confondus."""

    _attr_translation_key = "cleanings"
    _attr_icon = "mdi:broom"

    def __init__(self, coordinator: LodgifyCoordinator) -> None:
        super().__init__(coordinator, "calendar_cleanings")
        self._attr_name = "Ménages"

    @property
    def event(self) -> CalendarEvent | None:
        now = dt_util.now()
        for cleaning in self.coordinator.data.cleanings:
            if cleaning.end >= now:
                return _cleaning_event(cleaning)
        return None

    async def async_get_events(
        self, hass: HomeAssistant, start_date: datetime, end_date: datetime
    ) -> list[CalendarEvent]:
        return [
            _cleaning_event(c)
            for c in self.coordinator.data.cleanings
            if c.start < end_date and c.end > start_date
        ]

"""Capteurs Lodgify."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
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
    """Crée les capteurs."""
    coordinator: LodgifyCoordinator = hass.data[DOMAIN][entry.entry_id]

    entities: list[SensorEntity] = [
        LodgifyCleaningsTodaySensor(coordinator),
        LodgifyCleaningsTomorrowSensor(coordinator),
        LodgifyNextCleaningSensor(coordinator),
        LodgifyBookingsCountSensor(coordinator),
    ]
    for property_id in coordinator.data.properties:
        entities.extend(
            [
                LodgifyNextArrivalSensor(coordinator, property_id),
                LodgifyNextDepartureSensor(coordinator, property_id),
                LodgifyNextPropertyCleaningSensor(coordinator, property_id),
                LodgifyCurrentGuestSensor(coordinator, property_id),
            ]
        )
    async_add_entities(entities)


def _future_bookings(bookings: list[Booking], today: date) -> list[Booking]:
    return [b for b in bookings if b.is_active and b.departure and b.departure >= today]


class LodgifyCleaningsTodaySensor(LodgifyBaseEntity, SensorEntity):
    """Nombre de ménages aujourd'hui."""

    _attr_icon = "mdi:broom"
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_native_unit_of_measurement = "ménages"

    def __init__(self, coordinator: LodgifyCoordinator) -> None:
        super().__init__(coordinator, "cleanings_today")
        self._attr_name = "Ménages aujourd'hui"

    def _cleanings(self) -> list[Cleaning]:
        today = dt_util.now().date()
        return [c for c in self.coordinator.data.cleanings if c.day == today]

    @property
    def native_value(self) -> int:
        return len(self._cleanings())

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        items = self._cleanings()
        return {
            "cleanings": [c.as_dict() for c in items],
            "properties": [c.property_name for c in items],
            "turnovers": sum(1 for c in items if c.turnover),
        }


class LodgifyCleaningsTomorrowSensor(LodgifyCleaningsTodaySensor):
    """Nombre de ménages demain."""

    def __init__(self, coordinator: LodgifyCoordinator) -> None:
        LodgifyBaseEntity.__init__(self, coordinator, "cleanings_tomorrow")
        self._attr_name = "Ménages demain"

    def _cleanings(self) -> list[Cleaning]:
        target = dt_util.now().date() + timedelta(days=1)
        return [c for c in self.coordinator.data.cleanings if c.day == target]


class LodgifyNextCleaningSensor(LodgifyBaseEntity, SensorEntity):
    """Prochain ménage, tous logements confondus."""

    _attr_icon = "mdi:broom"
    _attr_device_class = SensorDeviceClass.TIMESTAMP

    def __init__(self, coordinator: LodgifyCoordinator) -> None:
        super().__init__(coordinator, "next_cleaning")
        self._attr_name = "Prochain ménage"

    def _next(self) -> Cleaning | None:
        now = dt_util.now()
        for cleaning in self.coordinator.data.cleanings:
            if cleaning.end >= now:
                return cleaning
        return None

    @property
    def native_value(self) -> datetime | None:
        cleaning = self._next()
        return cleaning.start if cleaning else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        cleaning = self._next()
        return cleaning.as_dict() if cleaning else {}


class LodgifyBookingsCountSensor(LodgifyBaseEntity, SensorEntity):
    """Nombre de réservations à venir dans l'horizon suivi."""

    _attr_icon = "mdi:calendar-check"
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_native_unit_of_measurement = "réservations"

    def __init__(self, coordinator: LodgifyCoordinator) -> None:
        super().__init__(coordinator, "upcoming_bookings")
        self._attr_name = "Réservations à venir"

    @property
    def native_value(self) -> int:
        today = dt_util.now().date()
        return len(_future_bookings(self.coordinator.data.bookings, today))

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        today = dt_util.now().date()
        items = _future_bookings(self.coordinator.data.bookings, today)
        return {
            "bookings": [b.as_dict() for b in items[:50]],
            "last_update": self.coordinator.data.last_success,
        }


class LodgifyNextArrivalSensor(LodgifyPropertyEntity, SensorEntity):
    """Prochaine arrivée pour un logement."""

    _attr_icon = "mdi:airplane-landing"
    _attr_device_class = SensorDeviceClass.TIMESTAMP

    def __init__(self, coordinator: LodgifyCoordinator, property_id: str) -> None:
        super().__init__(coordinator, property_id, "next_arrival")
        self._attr_name = "Prochaine arrivée"

    def _booking(self) -> Booking | None:
        today = dt_util.now().date()
        items = [
            b
            for b in self.coordinator.data.bookings_for(self._property_id)
            if b.is_active and b.arrival and b.arrival >= today
        ]
        items.sort(key=lambda b: b.arrival or date.max)
        return items[0] if items else None

    @property
    def native_value(self) -> datetime | None:
        booking = self._booking()
        if not booking or not booking.arrival:
            return None
        check_in = booking.check_in_time
        base = dt_util.start_of_local_day(booking.arrival)
        if check_in:
            base = base.replace(hour=check_in.hour, minute=check_in.minute)
        return base

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        booking = self._booking()
        return booking.as_dict() if booking else {}


class LodgifyNextDepartureSensor(LodgifyPropertyEntity, SensorEntity):
    """Prochain départ pour un logement."""

    _attr_icon = "mdi:airplane-takeoff"
    _attr_device_class = SensorDeviceClass.TIMESTAMP

    def __init__(self, coordinator: LodgifyCoordinator, property_id: str) -> None:
        super().__init__(coordinator, property_id, "next_departure")
        self._attr_name = "Prochain départ"

    def _booking(self) -> Booking | None:
        today = dt_util.now().date()
        items = [
            b
            for b in self.coordinator.data.bookings_for(self._property_id)
            if b.is_active and b.departure and b.departure >= today
        ]
        items.sort(key=lambda b: b.departure or date.max)
        return items[0] if items else None

    @property
    def native_value(self) -> datetime | None:
        booking = self._booking()
        if not booking or not booking.departure:
            return None
        check_out = booking.check_out_time
        base = dt_util.start_of_local_day(booking.departure)
        if check_out:
            base = base.replace(hour=check_out.hour, minute=check_out.minute)
        return base

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        booking = self._booking()
        return booking.as_dict() if booking else {}


class LodgifyNextPropertyCleaningSensor(LodgifyPropertyEntity, SensorEntity):
    """Prochain ménage pour un logement."""

    _attr_icon = "mdi:broom"
    _attr_device_class = SensorDeviceClass.TIMESTAMP

    def __init__(self, coordinator: LodgifyCoordinator, property_id: str) -> None:
        super().__init__(coordinator, property_id, "next_cleaning")
        self._attr_name = "Prochain ménage"

    def _cleaning(self) -> Cleaning | None:
        now = dt_util.now()
        for cleaning in self.coordinator.data.cleanings_for(self._property_id):
            if cleaning.end >= now:
                return cleaning
        return None

    @property
    def native_value(self) -> datetime | None:
        cleaning = self._cleaning()
        return cleaning.start if cleaning else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        cleaning = self._cleaning()
        return cleaning.as_dict() if cleaning else {}


class LodgifyCurrentGuestSensor(LodgifyPropertyEntity, SensorEntity):
    """Voyageur actuellement sur place."""

    _attr_icon = "mdi:account"

    def __init__(self, coordinator: LodgifyCoordinator, property_id: str) -> None:
        super().__init__(coordinator, property_id, "current_guest")
        self._attr_name = "Voyageur actuel"

    def _booking(self) -> Booking | None:
        today = dt_util.now().date()
        for booking in self.coordinator.data.bookings_for(self._property_id):
            if (
                booking.is_active
                and booking.arrival
                and booking.departure
                and booking.arrival <= today < booking.departure
            ):
                return booking
        return None

    @property
    def native_value(self) -> str | None:
        booking = self._booking()
        if not booking:
            return "Personne"
        return (booking.guest_name or f"Réservation {booking.id}")[:255]

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        booking = self._booking()
        return booking.as_dict() if booking else {}

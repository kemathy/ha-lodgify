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
from homeassistant.const import UnitOfTemperature
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.util import dt as dt_util

from .const import DOMAIN, PHASE_OCCUPIED, PHASE_PREPARATION
from .coordinator import LodgifyCoordinator
from .entity import (
    LodgifyBaseEntity,
    LodgifyNetatmoEntity,
    LodgifyPropertyEntity,
    LodgifyStayListenerMixin,
)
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
        LodgifyLastSyncSensor(coordinator),
    ]
    if coordinator.global_linen_rules.enabled or any(
        coordinator.linen_rules_for(pid).enabled for pid in coordinator.data.properties
    ):
        entities.append(LodgifyLaundryDueSensor(coordinator))
    for property_id in coordinator.data.properties:
        entities.extend(
            [
                LodgifyNextArrivalSensor(coordinator, property_id),
                LodgifyNextDepartureSensor(coordinator, property_id),
                LodgifyNextPropertyCleaningSensor(coordinator, property_id),
                LodgifyCurrentGuestSensor(coordinator, property_id),
                LodgifyStayPhaseSensor(coordinator, property_id),
                LodgifyAccessCodeSensor(coordinator, property_id),
            ]
        )
    if coordinator.netatmo is not None:
        for property_id in coordinator.netatmo.rules:
            if property_id in coordinator.data.properties:
                entities.append(LodgifyTemperatureSensor(coordinator, property_id))
                entities.append(LodgifySetpointSensor(coordinator, property_id))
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


class LodgifyStayPhaseSensor(LodgifyStayListenerMixin, LodgifyPropertyEntity, SensorEntity):
    """Phase du cycle de séjour : vacant, préparation, occupé, ménage."""

    _attr_icon = "mdi:home-clock"
    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = ["vacant", "preparation", "occupe", "menage"]

    def __init__(self, coordinator: LodgifyCoordinator, property_id: str) -> None:
        super().__init__(coordinator, property_id, "stay_phase")
        self._attr_name = "Cycle de séjour"

    def _stay(self):
        stay = getattr(self.coordinator, "stay", None)
        return stay.state_for(self._property_id) if stay else None

    @property
    def native_value(self) -> str | None:
        state = self._stay()
        return state.phase if state else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        state = self._stay()
        return state.as_dict() if state else {}


class LodgifyAccessCodeSensor(LodgifyStayListenerMixin, LodgifyPropertyEntity, SensorEntity):
    """Code d'accès de la réservation en cours ou à venir.

    Le code lui-même est un **attribut non enregistré** : il n'entre ni dans
    l'historique ni dans le logbook. L'état, lui, ne dit que le statut.
    """

    _attr_icon = "mdi:dialpad"
    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = ["aucun", "manquant", "programme", "actif"]
    _unrecorded_attributes = frozenset({"code", "guest_name"})

    def __init__(self, coordinator: LodgifyCoordinator, property_id: str) -> None:
        super().__init__(coordinator, property_id, "access_code")
        self._attr_name = "Code d\'accès"

    def _stay(self):
        stay = getattr(self.coordinator, "stay", None)
        return stay.state_for(self._property_id) if stay else None

    def _relevant(self) -> tuple[str | None, bool]:
        """(booking_id, séjour en cours ?)"""
        state = self._stay()
        if state is None:
            return None, False
        if state.phase == PHASE_OCCUPIED and state.booking_id:
            return state.booking_id, True
        if state.next_booking_id:
            return state.next_booking_id, False
        return state.booking_id, state.phase == PHASE_PREPARATION

    @property
    def native_value(self) -> str:
        booking_id, active = self._relevant()
        if not booking_id:
            return "aucun"
        entry = self.coordinator.access_code(booking_id)
        if entry is None:
            return "manquant"
        return "actif" if active else "programme"

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        booking_id, active = self._relevant()
        if not booking_id:
            return {}
        entry = self.coordinator.access_code(booking_id) or {}
        booking = next(
            (b for b in self.coordinator.data.bookings if b.id == booking_id), None
        )
        return {
            "booking_id": booking_id,
            "code": entry.get("code"),
            "provider": entry.get("provider"),
            "valid_from": entry.get("valid_from"),
            "valid_until": entry.get("valid_until"),
            "created_at": entry.get("created_at"),
            "guest_name": booking.guest_name if booking else None,
            "arrival": booking.arrival.isoformat() if booking and booking.arrival else None,
            "departure": booking.departure.isoformat()
            if booking and booking.departure
            else None,
            "in_progress": active,
        }


class LodgifyLastSyncSensor(LodgifyBaseEntity, SensorEntity):
    """Horodatage de la dernière synchronisation réussie avec Lodgify."""

    _attr_icon = "mdi:cloud-check-outline"
    _attr_device_class = SensorDeviceClass.TIMESTAMP

    def __init__(self, coordinator: LodgifyCoordinator) -> None:
        super().__init__(coordinator, "last_sync")
        self._attr_name = "Dernière synchronisation"

    @property
    def available(self) -> bool:
        return self.coordinator.data is not None

    @property
    def native_value(self) -> datetime | None:
        return self.coordinator.data.last_success if self.coordinator.data else None


class LodgifyLaundryDueSensor(LodgifyBaseEntity, SensorEntity):
    """Lots de linge à notifier : préavis atteint et blanchisserie pas encore prévenue."""

    _attr_icon = "mdi:washing-machine"
    _attr_native_unit_of_measurement = "lots"

    def __init__(self, coordinator: LodgifyCoordinator) -> None:
        super().__init__(coordinator, "laundry_due")
        self._attr_name = "Linge à notifier"

    def _due(self):
        today = dt_util.now().date()
        return [
            run
            for run in self.coordinator.data.laundry
            if run.departure >= today
            and run.notify_by <= today
            and not self.coordinator.laundry_status(run)["notified"]
        ]

    @property
    def native_value(self) -> int:
        return len(self._due())

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        today = dt_util.now().date()
        upcoming = [r for r in self.coordinator.data.laundry if r.departure >= today]
        return {
            "runs": [r.as_dict() for r in self._due()],
            "next_departure": upcoming[0].departure.isoformat() if upcoming else None,
            "next_notify_by": upcoming[0].notify_by.isoformat() if upcoming else None,
            "notified_count": sum(
                1 for r in upcoming if self.coordinator.laundry_status(r)["notified"]
            ),
        }


class LodgifyTemperatureSensor(LodgifyNetatmoEntity, SensorEntity):
    """Température mesurée par le thermostat Netatmo."""

    _attr_device_class = SensorDeviceClass.TEMPERATURE
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_native_unit_of_measurement = UnitOfTemperature.CELSIUS

    def __init__(self, coordinator: LodgifyCoordinator, property_id: str) -> None:
        super().__init__(coordinator, property_id, "temperature")
        self._attr_name = "Température"

    @property
    def native_value(self) -> float | None:
        return self.home.temperature if self.home else None


class LodgifySetpointSensor(LodgifyNetatmoEntity, SensorEntity):
    """Consigne en cours du thermostat Netatmo."""

    _attr_device_class = SensorDeviceClass.TEMPERATURE
    _attr_native_unit_of_measurement = UnitOfTemperature.CELSIUS

    def __init__(self, coordinator: LodgifyCoordinator, property_id: str) -> None:
        super().__init__(coordinator, property_id, "setpoint")
        self._attr_name = "Consigne de chauffe"

    @property
    def native_value(self) -> float | None:
        return self.home.setpoint if self.home else None

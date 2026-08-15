"""Coordinateur de mise à jour des données Lodgify."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .api import LodgifyApiError, LodgifyAuthError, LodgifyClient
from .const import (
    CONF_ACCESS_CODE_LEAD_DAYS,
    CONF_API_KEY,
    CONF_CHECKIN_TIME,
    CONF_CHECKOUT_TIME,
    CONF_CLEANING_DURATION,
    CONF_DAYS_AHEAD,
    CONF_DAYS_BACK,
    CONF_DEFER_DAYS,
    CONF_DELAY_AFTER_CHECKOUT,
    CONF_INCLUDE_TENTATIVE,
    CONF_CLIMATE_CONTROL,
    CONF_CLIMATE_ENTITY,
    CONF_MARGIN_BEFORE_CHECKIN,
    CONF_PREHEAT_ADAPTIVE,
    CONF_PREHEAT_HOURS,
    CONF_PREHEAT_HOURS_MAX,
    CONF_PREHEAT_HOURS_MIN,
    CONF_PREHEAT_HOURS_PER_DEGREE,
    CONF_PREHEAT_OUTDOOR_ENTITY,
    CONF_PREHEAT_REFERENCE_TEMP,
    CONF_PROPERTY_RULES,
    CONF_SCAN_INTERVAL_MINUTES,
    CONF_STAY_RULES,
    CONF_TEMP_CLEANING,
    CONF_TEMP_COMFORT,
    CONF_TEMP_VACANT,
    CONF_WORKDAYS,
    CONF_WORK_END,
    CONF_WORK_START,
    DEFAULT_ACCESS_CODE_LEAD_DAYS,
    DEFAULT_CHECKIN_TIME,
    DEFAULT_CLIMATE_CONTROL,
    DEFAULT_CHECKOUT_TIME,
    DEFAULT_CLEANING_DURATION,
    DEFAULT_DAYS_AHEAD,
    DEFAULT_DAYS_BACK,
    DEFAULT_DEFER_DAYS,
    DEFAULT_DELAY_AFTER_CHECKOUT,
    DEFAULT_INCLUDE_TENTATIVE,
    DEFAULT_MARGIN_BEFORE_CHECKIN,
    DEFAULT_PREHEAT_ADAPTIVE,
    DEFAULT_PREHEAT_HOURS,
    DEFAULT_PREHEAT_HOURS_MAX,
    DEFAULT_PREHEAT_HOURS_MIN,
    DEFAULT_PREHEAT_HOURS_PER_DEGREE,
    DEFAULT_PREHEAT_REFERENCE_TEMP,
    DEFAULT_SCAN_INTERVAL_MINUTES,
    DEFAULT_TEMP_CLEANING,
    DEFAULT_TEMP_COMFORT,
    DEFAULT_TEMP_VACANT,
    DEFAULT_WORKDAYS,
    DEFAULT_WORK_END,
    DEFAULT_WORK_START,
    DOMAIN,
    EVENT_BOOKING_CANCELLED,
    EVENT_BOOKING_CHANGED,
    EVENT_BOOKING_NEW,
    EVENT_CLEANING_NEW,
    EVENT_CLEANING_REMOVED,
    STORAGE_VERSION,
)
from .models import Booking, Cleaning, normalize_booking, normalize_property
from .scheduling import CleaningRules, build_cleanings
from .stay import StayRules

_LOGGER = logging.getLogger(__name__)


@dataclass(slots=True)
class LodgifyData:
    """Instantané des données Lodgify."""

    properties: dict[str, dict[str, Any]] = field(default_factory=dict)
    bookings: list[Booking] = field(default_factory=list)
    cleanings: list[Cleaning] = field(default_factory=list)
    last_success: datetime | None = None

    def bookings_for(self, property_id: str) -> list[Booking]:
        return [b for b in self.bookings if b.property_id == property_id]

    def cleanings_for(self, property_id: str) -> list[Cleaning]:
        return [c for c in self.cleanings if c.property_id == property_id]


class LodgifyCoordinator(DataUpdateCoordinator[LodgifyData]):
    """Récupère périodiquement logements + réservations et calcule les ménages."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self.entry = entry
        self.client = LodgifyClient(
            async_get_clientsession(hass), entry.data[CONF_API_KEY]
        )
        self._previous: dict[str, Booking] = {}
        self._previous_cleanings: set[str] = set()
        self._first_run = True
        self.access_codes: dict[str, dict[str, Any]] = {}
        self._code_store: Store = Store(
            hass, STORAGE_VERSION, f"{DOMAIN}.{entry.entry_id}.access_codes"
        )

        super().__init__(
            hass,
            _LOGGER,
            name=DOMAIN,
            update_interval=timedelta(minutes=self._opt(
                CONF_SCAN_INTERVAL_MINUTES, DEFAULT_SCAN_INTERVAL_MINUTES
            )),
        )

    # -- Options ------------------------------------------------------------

    def _opt(self, key: str, default: Any) -> Any:
        return self.entry.options.get(key, self.entry.data.get(key, default))

    @property
    def include_tentative(self) -> bool:
        return bool(self._opt(CONF_INCLUDE_TENTATIVE, DEFAULT_INCLUDE_TENTATIVE))

    @property
    def days_ahead(self) -> int:
        return int(self._opt(CONF_DAYS_AHEAD, DEFAULT_DAYS_AHEAD))

    @property
    def days_back(self) -> int:
        return int(self._opt(CONF_DAYS_BACK, DEFAULT_DAYS_BACK))

    @property
    def global_rules(self) -> CleaningRules:
        """Règles de planification globales."""
        options = {
            CONF_CHECKOUT_TIME: self._opt(CONF_CHECKOUT_TIME, DEFAULT_CHECKOUT_TIME),
            CONF_CHECKIN_TIME: self._opt(CONF_CHECKIN_TIME, DEFAULT_CHECKIN_TIME),
            CONF_CLEANING_DURATION: self._opt(
                CONF_CLEANING_DURATION, DEFAULT_CLEANING_DURATION
            ),
            CONF_DELAY_AFTER_CHECKOUT: self._opt(
                CONF_DELAY_AFTER_CHECKOUT, DEFAULT_DELAY_AFTER_CHECKOUT
            ),
            CONF_MARGIN_BEFORE_CHECKIN: self._opt(
                CONF_MARGIN_BEFORE_CHECKIN, DEFAULT_MARGIN_BEFORE_CHECKIN
            ),
            CONF_WORK_START: self._opt(CONF_WORK_START, DEFAULT_WORK_START),
            CONF_WORK_END: self._opt(CONF_WORK_END, DEFAULT_WORK_END),
            CONF_WORKDAYS: self._opt(CONF_WORKDAYS, DEFAULT_WORKDAYS),
            CONF_DEFER_DAYS: self._opt(CONF_DEFER_DAYS, DEFAULT_DEFER_DAYS),
        }
        return CleaningRules.from_options(options)

    @property
    def global_stay_rules(self) -> StayRules:
        """Réglages du cycle de séjour, communs à tous les logements."""
        options = {
            CONF_PREHEAT_HOURS: self._opt(CONF_PREHEAT_HOURS, DEFAULT_PREHEAT_HOURS),
            CONF_PREHEAT_ADAPTIVE: self._opt(
                CONF_PREHEAT_ADAPTIVE, DEFAULT_PREHEAT_ADAPTIVE
            ),
            CONF_PREHEAT_OUTDOOR_ENTITY: self._opt(CONF_PREHEAT_OUTDOOR_ENTITY, None),
            CONF_PREHEAT_REFERENCE_TEMP: self._opt(
                CONF_PREHEAT_REFERENCE_TEMP, DEFAULT_PREHEAT_REFERENCE_TEMP
            ),
            CONF_PREHEAT_HOURS_PER_DEGREE: self._opt(
                CONF_PREHEAT_HOURS_PER_DEGREE, DEFAULT_PREHEAT_HOURS_PER_DEGREE
            ),
            CONF_PREHEAT_HOURS_MIN: self._opt(
                CONF_PREHEAT_HOURS_MIN, DEFAULT_PREHEAT_HOURS_MIN
            ),
            CONF_PREHEAT_HOURS_MAX: self._opt(
                CONF_PREHEAT_HOURS_MAX, DEFAULT_PREHEAT_HOURS_MAX
            ),
            CONF_CLIMATE_CONTROL: self._opt(
                CONF_CLIMATE_CONTROL, DEFAULT_CLIMATE_CONTROL
            ),
            CONF_CLIMATE_ENTITY: self._opt(CONF_CLIMATE_ENTITY, None),
            CONF_TEMP_COMFORT: self._opt(CONF_TEMP_COMFORT, DEFAULT_TEMP_COMFORT),
            CONF_TEMP_CLEANING: self._opt(CONF_TEMP_CLEANING, DEFAULT_TEMP_CLEANING),
            CONF_TEMP_VACANT: self._opt(CONF_TEMP_VACANT, DEFAULT_TEMP_VACANT),
            CONF_ACCESS_CODE_LEAD_DAYS: self._opt(
                CONF_ACCESS_CODE_LEAD_DAYS, DEFAULT_ACCESS_CODE_LEAD_DAYS
            ),
        }
        return StayRules.from_options(options)

    def stay_rules_for(self, property_id: str) -> StayRules:
        """Réglages du cycle de séjour applicables à un logement."""
        base = self.global_stay_rules
        overrides = (self._opt(CONF_STAY_RULES, {}) or {}).get(str(property_id))
        if not overrides:
            return base
        return StayRules.from_options(overrides, base)

    # -- Codes d'accès ------------------------------------------------------

    async def async_load_access_codes(self) -> None:
        """Recharge les codes d'accès mémorisés localement."""
        data = await self._code_store.async_load()
        if isinstance(data, dict):
            codes = data.get("codes")
            if isinstance(codes, dict):
                self.access_codes = codes

    async def _async_save_access_codes(self) -> None:
        known = {b.id for b in (self.data.bookings if self.data else [])}
        if known:
            self.access_codes = {
                k: v for k, v in self.access_codes.items() if k in known
            }
        await self._code_store.async_save({"codes": self.access_codes})

    def access_code(self, booking_id: str | None) -> dict[str, Any] | None:
        if not booking_id:
            return None
        return self.access_codes.get(str(booking_id))

    async def async_set_access_code(
        self, booking_id: str, payload: dict[str, Any]
    ) -> None:
        self.access_codes[str(booking_id)] = payload
        await self._async_save_access_codes()
        self.async_update_listeners()

    async def async_clear_access_code(self, booking_id: str) -> None:
        self.access_codes.pop(str(booking_id), None)
        await self._async_save_access_codes()
        self.async_update_listeners()

    def rules_for(self, property_id: str) -> CleaningRules:
        """Règles applicables à un logement (surcharges éventuelles)."""
        base = self.global_rules
        overrides = (self._opt(CONF_PROPERTY_RULES, {}) or {}).get(str(property_id))
        if not overrides:
            return base
        return CleaningRules.from_options(overrides, base)

    # -- Mise à jour --------------------------------------------------------

    async def _async_update_data(self) -> LodgifyData:
        try:
            raw_properties = await self.client.async_get_properties()
            properties = {}
            for item in raw_properties:
                prop = normalize_property(item)
                if prop["id"]:
                    properties[prop["id"]] = prop

            raw_bookings: dict[str, dict[str, Any]] = {}
            for stay_filter in ("Current", "Upcoming"):
                for item in await self.client.async_get_bookings(stay_filter=stay_filter):
                    key = str(item.get("id") or item.get("Id") or id(item))
                    raw_bookings[key] = item

            # Départs du jour et des jours précédents. Le filtre « Current » de
            # Lodgify peut exclure une réservation qui part aujourd'hui, et
            # « Upcoming » ne la voit pas non plus : on interroge donc toujours
            # explicitement la date du jour (offset 0).
            today = dt_util.now().date()
            for offset in range(0, max(self.days_back, 0) + 1):
                day = today - timedelta(days=offset)
                try:
                    items = await self.client.async_get_bookings(
                        stay_filter="DepartureDate",
                        stay_filter_date=day.isoformat(),
                    )
                except LodgifyApiError as err:  # filtre non supporté : on ignore
                    _LOGGER.debug("Départs du %s indisponibles : %s", day, err)
                    continue
                for item in items:
                    key = str(item.get("id") or item.get("Id") or id(item))
                    raw_bookings.setdefault(key, item)

        except LodgifyAuthError as err:
            raise ConfigEntryAuthFailed(str(err)) from err
        except LodgifyApiError as err:
            raise UpdateFailed(str(err)) from err

        horizon = today + timedelta(days=self.days_ahead)
        floor = today - timedelta(days=max(self.days_back, 0))

        bookings: list[Booking] = []
        for item in raw_bookings.values():
            booking = normalize_booking(item)
            if booking is None or not booking.departure:
                continue
            if booking.departure < floor:
                continue
            if booking.arrival and booking.arrival > horizon:
                continue
            if not booking.property_name and booking.property_id in properties:
                booking.property_name = properties[booking.property_id]["name"]
            bookings.append(booking)

        bookings.sort(key=lambda b: (b.arrival or date.min, b.property_name))

        tz = dt_util.get_default_time_zone()
        cleanings = build_cleanings(
            bookings,
            properties,
            self.rules_for,
            include_tentative=self.include_tentative,
            tz=tz,
        )

        data = LodgifyData(
            properties=properties,
            bookings=bookings,
            cleanings=cleanings,
            last_success=dt_util.utcnow(),
        )
        self._fire_events(data)
        return data

    # -- Évènements ---------------------------------------------------------

    def _fire_events(self, data: LodgifyData) -> None:
        current = {b.id: b for b in data.bookings}
        current_cleanings = {c.uid: c for c in data.cleanings}

        if self._first_run:
            self._first_run = False
            self._previous = current
            self._previous_cleanings = set(current_cleanings)
            return

        for booking_id, booking in current.items():
            old = self._previous.get(booking_id)
            if old is None:
                self.hass.bus.async_fire(EVENT_BOOKING_NEW, booking.as_dict())
                continue
            if (
                old.arrival != booking.arrival
                or old.departure != booking.departure
                or old.status != booking.status
            ):
                payload = booking.as_dict()
                payload["previous"] = {
                    "arrival": old.arrival.isoformat() if old.arrival else None,
                    "departure": old.departure.isoformat() if old.departure else None,
                    "status": old.status,
                }
                event = (
                    EVENT_BOOKING_CANCELLED
                    if booking.status in ("declined", "cancelled", "canceled")
                    else EVENT_BOOKING_CHANGED
                )
                self.hass.bus.async_fire(event, payload)

        for booking_id, old in self._previous.items():
            if booking_id not in current and old.departure and old.departure >= dt_util.now().date():
                self.hass.bus.async_fire(EVENT_BOOKING_CANCELLED, old.as_dict())

        for uid, cleaning in current_cleanings.items():
            if uid not in self._previous_cleanings:
                self.hass.bus.async_fire(EVENT_CLEANING_NEW, cleaning.as_dict())
        for uid in self._previous_cleanings - set(current_cleanings):
            self.hass.bus.async_fire(EVENT_CLEANING_REMOVED, {"uid": uid})

        self._previous = current
        self._previous_cleanings = set(current_cleanings)

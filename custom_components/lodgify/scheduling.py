"""Moteur de planification des ménages.

Transforme un départ de réservation en créneau de ménage, en appliquant des
règles configurables (délai après le départ, durée, marge avant l'arrivée
suivante, plage horaire de travail, jours non travaillés, report quand aucune
arrivée n'est imminente).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from typing import Any, Callable

from .models import Booking, Cleaning, parse_time

WEEKDAY_KEYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
WEEKDAY_INDEX = {key: index for index, key in enumerate(WEEKDAY_KEYS)}

MAX_SHIFT_DAYS = 14


@dataclass(slots=True)
class CleaningRules:
    """Règles de planification (globales ou propres à un logement)."""

    checkout_time: time = time(10, 0)
    checkin_time: time = time(16, 0)
    delay_after_checkout: int = 0
    duration: int = 180
    margin_before_checkin: int = 60
    work_start: time = time(9, 0)
    work_end: time = time(19, 0)
    workdays: frozenset[int] = field(
        default_factory=lambda: frozenset(range(7))
    )
    defer_days: int = 0  # 0 = désactivé

    @classmethod
    def from_options(
        cls, options: dict[str, Any], base: "CleaningRules | None" = None
    ) -> "CleaningRules":
        """Construit des règles depuis un dict d'options, en héritant de `base`."""
        ref = base or cls()

        def _time(key: str, default: time) -> time:
            return parse_time(options.get(key), default) or default

        def _int(key: str, default: int) -> int:
            value = options.get(key, default)
            try:
                return int(float(value))
            except (TypeError, ValueError):
                return default

        raw_days = options.get("workdays")
        if raw_days:
            days = frozenset(
                WEEKDAY_INDEX[d] for d in raw_days if d in WEEKDAY_INDEX
            ) or ref.workdays
        else:
            days = ref.workdays

        return cls(
            checkout_time=_time("checkout_time", ref.checkout_time),
            checkin_time=_time("checkin_time", ref.checkin_time),
            delay_after_checkout=_int("delay_after_checkout_minutes", ref.delay_after_checkout),
            duration=_int("cleaning_duration_minutes", ref.duration),
            margin_before_checkin=_int("margin_before_checkin_minutes", ref.margin_before_checkin),
            work_start=_time("work_start", ref.work_start),
            work_end=_time("work_end", ref.work_end),
            workdays=days,
            defer_days=_int("defer_if_no_arrival_within_days", ref.defer_days),
        )


@dataclass(slots=True)
class Slot:
    """Résultat de la planification d'un ménage."""

    day: date
    start: datetime
    end: datetime
    reason: str
    tight: bool
    deadline: datetime | None


def _resolve_day(
    preferred: date,
    earliest: date,
    deadline: date | None,
    workdays: frozenset[int],
) -> tuple[date, str | None]:
    """Décale le jour choisi vers un jour travaillé, sans dépasser l'échéance."""
    if not workdays or len(workdays) == 7:
        return preferred, None
    if preferred.weekday() in workdays and (deadline is None or preferred <= deadline):
        return preferred, None

    day = preferred
    for _ in range(MAX_SHIFT_DAYS):
        day += timedelta(days=1)
        if deadline is not None and day > deadline:
            break
        if day.weekday() in workdays:
            return day, "reporté au jour travaillé suivant"

    day = preferred
    for _ in range(MAX_SHIFT_DAYS):
        day -= timedelta(days=1)
        if day < earliest:
            break
        if day.weekday() in workdays:
            return day, "avancé au jour travaillé précédent"

    return preferred, "aucun jour travaillé disponible"


def plan_slot(
    departure_day: date,
    checkout: time,
    next_arrival_day: date | None,
    checkin: time,
    rules: CleaningRules,
    tz,
) -> Slot:
    """Calcule le créneau de ménage pour un départ donné."""
    turnover = next_arrival_day == departure_day

    if turnover:
        day: date = departure_day
        reason = "enchaînement le jour même"
        deadline_day: date | None = departure_day
    else:
        deadline_day = (
            next_arrival_day - timedelta(days=1) if next_arrival_day else None
        )
        preferred = departure_day
        reason = "jour du départ"
        if (
            rules.defer_days > 0
            and next_arrival_day is not None
            and (next_arrival_day - departure_day).days > rules.defer_days
        ):
            candidate = next_arrival_day - timedelta(days=1)
            if candidate > departure_day:
                preferred = candidate
                reason = "planifié la veille de l'arrivée"
        day, shift = _resolve_day(preferred, departure_day, deadline_day, rules.workdays)
        if shift:
            reason = f"{reason} ({shift})"

    # Début au plus tôt
    if day == departure_day:
        earliest = datetime.combine(day, checkout, tzinfo=tz) + timedelta(
            minutes=max(rules.delay_after_checkout, 0)
        )
    else:
        earliest = datetime.combine(day, rules.work_start, tzinfo=tz)
    earliest = max(earliest, datetime.combine(day, rules.work_start, tzinfo=tz))

    # Fin au plus tard
    latest = datetime.combine(day, rules.work_end, tzinfo=tz)
    deadline: datetime | None = None
    if next_arrival_day is not None and day == next_arrival_day:
        deadline = datetime.combine(day, checkin, tzinfo=tz) - timedelta(
            minutes=max(rules.margin_before_checkin, 0)
        )
        latest = min(latest, deadline)

    duration = timedelta(minutes=max(rules.duration, 15))
    start = earliest
    end = start + duration
    tight = False

    if end > latest:
        shifted = latest - duration
        if shifted >= earliest:
            start, end = shifted, latest
        else:
            tight = True
            end = max(latest, start + timedelta(minutes=15))

    return Slot(day=day, start=start, end=end, reason=reason, tight=tight, deadline=deadline)


def build_cleanings(
    bookings: list[Booking],
    properties: dict[str, dict[str, Any]],
    rules_for: Callable[[str], CleaningRules],
    *,
    include_tentative: bool,
    tz,
) -> list[Cleaning]:
    """Déduit la liste des ménages à partir des départs de réservations."""
    statuses = {"booked"} | ({"tentative"} if include_tentative else set())
    active = [b for b in bookings if b.status in statuses and b.arrival and b.departure]

    arrivals: dict[tuple[str, date], Booking] = {}
    for booking in active:
        arrivals[(booking.property_id, booking.arrival)] = booking

    by_property: dict[str, list[Booking]] = {}
    for booking in active:
        by_property.setdefault(booking.property_id, []).append(booking)
    for items in by_property.values():
        items.sort(key=lambda b: b.arrival or date.min)

    cleanings: list[Cleaning] = []
    for booking in active:
        departure_day = booking.departure
        prop = properties.get(booking.property_id, {})
        prop_name = (
            booking.property_name
            or prop.get("name")
            or f"Logement {booking.property_id}"
        )
        rules = rules_for(booking.property_id)

        next_booking = arrivals.get((booking.property_id, departure_day))
        if next_booking is None:
            future = [
                b
                for b in by_property.get(booking.property_id, [])
                if b.arrival and b.arrival > departure_day
            ]
            next_booking = future[0] if future else None

        next_arrival = next_booking.arrival if next_booking else None
        turnover = next_arrival == departure_day
        nights_free = (next_arrival - departure_day).days if next_arrival else None

        checkout = (
            booking.check_out_time
            or parse_time(prop.get("check_out"), rules.checkout_time)
            or rules.checkout_time
        )
        checkin = rules.checkin_time
        if next_booking is not None:
            checkin = (
                next_booking.check_in_time
                or parse_time(prop.get("check_in"), rules.checkin_time)
                or rules.checkin_time
            )

        slot = plan_slot(departure_day, checkout, next_arrival, checkin, rules, tz)

        cleanings.append(
            Cleaning(
                uid=f"clean-{booking.property_id}-{departure_day.isoformat()}-{booking.id}",
                property_id=booking.property_id,
                property_name=str(prop_name),
                day=slot.day,
                departure_day=departure_day,
                start=slot.start,
                end=slot.end,
                turnover=turnover,
                departing_booking_id=booking.id,
                arriving_booking_id=next_booking.id if turnover and next_booking else None,
                departing_guest=booking.guest_name,
                arriving_guest=next_booking.guest_name if turnover and next_booking else None,
                guest_count_out=booking.guest_count,
                guest_count_in=next_booking.guest_count if turnover and next_booking else None,
                next_arrival=next_arrival,
                nights_free=nights_free,
                notes=booking.notes,
                schedule_reason=slot.reason,
                tight=slot.tight,
                deadline=slot.deadline,
            )
        )

    cleanings.sort(key=lambda c: (c.start, c.property_name))
    return cleanings

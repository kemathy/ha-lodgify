"""Modèles normalisés (réservations, ménages) déduits des données Lodgify."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from typing import Any

# Les réponses Lodgify mélangent snake_case et PascalCase selon les endpoints :
# on cherche donc plusieurs orthographes pour chaque champ.


def pick(data: dict[str, Any] | None, *names: str, default: Any = None) -> Any:
    """Renvoie la première clé non nulle trouvée dans le dict."""
    if not isinstance(data, dict):
        return default
    for name in names:
        if name in data and data[name] not in (None, ""):
            return data[name]
        # tolérance casse
        for key in data:
            if key.lower() == name.lower() and data[key] not in (None, ""):
                return data[key]
    return default


def parse_date(value: Any) -> date | None:
    """Parse une date Lodgify ('2026-08-14' ou '2026-08-14T10:00:00')."""
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    text = str(value).strip()
    if not text:
        return None
    text = text.replace("Z", "+00:00")
    try:
        return datetime.fromisoformat(text).date()
    except ValueError:
        pass
    try:
        return date.fromisoformat(text[:10])
    except ValueError:
        return None


def parse_time(value: Any, default: time | None = None) -> time | None:
    """Parse une heure ('16:00', '16:00:00', '2026-08-14T16:00:00')."""
    if value is None:
        return default
    if isinstance(value, time):
        return value
    if isinstance(value, datetime):
        return value.time()
    text = str(value).strip()
    if not text:
        return default
    if "T" in text:
        text = text.split("T", 1)[1]
    text = text.split("+")[0].split("Z")[0]
    parts = text.split(":")
    try:
        hour = int(parts[0])
        minute = int(parts[1]) if len(parts) > 1 else 0
        second = int(float(parts[2])) if len(parts) > 2 else 0
        return time(hour=hour, minute=minute, second=second)
    except (ValueError, IndexError):
        return default


@dataclass(slots=True)
class Booking:
    """Réservation normalisée."""

    id: str
    property_id: str
    property_name: str
    arrival: date | None
    departure: date | None
    status: str
    guest_name: str | None = None
    guest_email: str | None = None
    guest_phone: str | None = None
    guest_count: int | None = None
    source: str | None = None
    nights: int | None = None
    total_amount: float | None = None
    currency: str | None = None
    notes: str | None = None
    room_names: list[str] = field(default_factory=list)
    check_in_time: time | None = None
    check_out_time: time | None = None
    raw: dict[str, Any] = field(default_factory=dict, repr=False)

    @property
    def is_active(self) -> bool:
        return self.status in ("booked", "tentative")

    def as_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "property_id": self.property_id,
            "property_name": self.property_name,
            "arrival": self.arrival.isoformat() if self.arrival else None,
            "departure": self.departure.isoformat() if self.departure else None,
            "status": self.status,
            "guest_name": self.guest_name,
            "guest_email": self.guest_email,
            "guest_phone": self.guest_phone,
            "guest_count": self.guest_count,
            "source": self.source,
            "nights": self.nights,
            "total_amount": self.total_amount,
            "currency": self.currency,
            "notes": self.notes,
            "rooms": self.room_names,
        }


@dataclass(slots=True)
class Cleaning:
    """Ménage déduit d'un départ."""

    uid: str
    property_id: str
    property_name: str
    day: date
    start: datetime
    end: datetime
    turnover: bool
    departing_booking_id: str | None
    arriving_booking_id: str | None
    departing_guest: str | None
    arriving_guest: str | None
    guest_count_out: int | None
    guest_count_in: int | None
    next_arrival: date | None
    nights_free: int | None
    notes: str | None = None
    departure_day: date | None = None
    schedule_reason: str = ""
    tight: bool = False
    deadline: datetime | None = None

    @property
    def summary(self) -> str:
        return f"Ménage – {self.property_name}" + (" (enchaînement)" if self.turnover else "")

    @property
    def priority(self) -> str:
        if self.turnover or self.tight:
            return "urgent"
        if self.nights_free is not None and self.nights_free <= 1:
            return "haute"
        return "normale"

    @property
    def duration_minutes(self) -> int:
        return int((self.end - self.start).total_seconds() // 60)

    def as_dict(self) -> dict[str, Any]:
        return {
            "uid": self.uid,
            "property_id": self.property_id,
            "property_name": self.property_name,
            "date": self.day.isoformat(),
            "departure_date": self.departure_day.isoformat()
            if self.departure_day
            else self.day.isoformat(),
            "start": self.start.isoformat(),
            "end": self.end.isoformat(),
            "duration_minutes": self.duration_minutes,
            "turnover": self.turnover,
            "priority": self.priority,
            "schedule_reason": self.schedule_reason,
            "tight": self.tight,
            "deadline": self.deadline.isoformat() if self.deadline else None,
            "departing_booking_id": self.departing_booking_id,
            "arriving_booking_id": self.arriving_booking_id,
            "departing_guest": self.departing_guest,
            "arriving_guest": self.arriving_guest,
            "guest_count_out": self.guest_count_out,
            "guest_count_in": self.guest_count_in,
            "next_arrival": self.next_arrival.isoformat() if self.next_arrival else None,
            "nights_free": self.nights_free,
            "summary": self.summary,
            "notes": self.notes,
        }


def normalize_property(raw: dict[str, Any]) -> dict[str, Any]:
    """Normalise un logement Lodgify."""
    prop_id = pick(raw, "id", "Id", "property_id")
    return {
        "id": str(prop_id) if prop_id is not None else "",
        "name": str(pick(raw, "name", "Name", default=f"Logement {prop_id}")),
        "check_in": pick(raw, "check_in_hour", "checkInHour", "check_in", "in_out_max_date"),
        "check_out": pick(raw, "check_out_hour", "checkOutHour", "check_out"),
        "currency": pick(raw, "currency_code", "currencyCode"),
        "raw": raw,
    }


def normalize_booking(raw: dict[str, Any]) -> Booking | None:
    """Normalise une réservation Lodgify v2."""
    booking_id = pick(raw, "id", "Id", "booking_id", "bookingId")
    if booking_id is None:
        return None

    arrival = parse_date(pick(raw, "arrival", "date_arrival", "arrivalDate", "from"))
    departure = parse_date(pick(raw, "departure", "date_departure", "departureDate", "to"))

    guest = pick(raw, "guest", "Guest", default={}) or {}
    guest_name = pick(guest, "name", "full_name", "Name") or pick(
        raw, "guest_name", "guestName"
    )

    rooms = pick(raw, "rooms", "Rooms", default=[]) or []
    room_names: list[str] = []
    people = 0
    for room in rooms:
        if not isinstance(room, dict):
            continue
        name = pick(room, "name", "room_type_name", "Name")
        if name:
            room_names.append(str(name))
        count = pick(room, "people", "guest_breakdown", "adults")
        if isinstance(count, (int, float)):
            people += int(count)
        elif isinstance(count, dict):
            people += int(count.get("adults") or 0) + int(count.get("children") or 0)

    if not people:
        raw_people = pick(raw, "people", "guests", "total_people")
        if isinstance(raw_people, (int, float)):
            people = int(raw_people)

    status = str(pick(raw, "status", "Status", default="unknown")).strip().lower()

    nights = None
    if arrival and departure:
        nights = max((departure - arrival).days, 0)

    total = pick(raw, "total_amount", "totalAmount", "amount_gross", "total")
    try:
        total_amount = float(total) if total is not None else None
    except (TypeError, ValueError):
        total_amount = None

    return Booking(
        id=str(booking_id),
        property_id=str(pick(raw, "property_id", "propertyId", "house_id", default="") or ""),
        property_name=str(pick(raw, "property_name", "propertyName", default="") or ""),
        arrival=arrival,
        departure=departure,
        status=status,
        guest_name=str(guest_name) if guest_name else None,
        guest_email=pick(guest, "email", "Email"),
        guest_phone=pick(guest, "phone", "Phone", "phone_number"),
        guest_count=people or None,
        source=pick(raw, "source_text", "sourceText", "source", "Source"),
        nights=nights,
        total_amount=total_amount,
        currency=pick(raw, "currency_code", "currencyCode", "currency"),
        notes=pick(raw, "notes", "Notes", "message"),
        room_names=room_names,
        check_in_time=parse_time(pick(raw, "check_in", "checkIn", "arrival_time")),
        check_out_time=parse_time(pick(raw, "check_out", "checkOut", "departure_time")),
        raw=raw,
    )

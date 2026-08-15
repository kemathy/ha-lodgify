"""Cycle de séjour d'un logement : préparation, occupation, ménage, vacance.

Python pur, sans dépendance à Home Assistant — donc testable en isolation.

Le cycle sert à deux choses :

* **chauffer avant l'arrivée** : la phase ``preparation`` démarre N heures avant
  le check-in, N pouvant s'adapter à la température extérieure ;
* **savoir quelle consigne appliquer** à chaque instant, sans jamais couper le
  chauffage (on retombe sur une consigne hors-gel, pas sur un arrêt).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, time, timedelta
from typing import Any

from .models import Booking, Cleaning

PHASE_VACANT = "vacant"
PHASE_PREPARATION = "preparation"
PHASE_OCCUPIED = "occupe"
PHASE_CLEANING = "menage"

PHASES = (PHASE_VACANT, PHASE_PREPARATION, PHASE_OCCUPIED, PHASE_CLEANING)


@dataclass(slots=True)
class StayRules:
    """Réglages du cycle de séjour, globaux ou propres à un logement."""

    preheat_hours: float = 4.0
    preheat_adaptive: bool = False
    preheat_outdoor_entity: str | None = None
    preheat_reference_temp: float = 15.0
    preheat_hours_per_degree: float = 0.5
    preheat_hours_min: float = 1.0
    preheat_hours_max: float = 24.0
    climate_control: bool = False
    climate_entity: str | None = None
    temp_comfort: float = 20.0
    temp_cleaning: float = 18.0
    temp_vacant: float = 12.0
    access_code_lead_days: int = 2

    @classmethod
    def from_options(
        cls, options: dict[str, Any], base: "StayRules | None" = None
    ) -> "StayRules":
        """Construit les règles depuis un dict d'options, en héritant de `base`."""
        ref = base or cls()

        def _float(key: str, default: float) -> float:
            value = options.get(key, default)
            try:
                return float(value)
            except (TypeError, ValueError):
                return default

        def _int(key: str, default: int) -> int:
            value = options.get(key, default)
            try:
                return int(float(value))
            except (TypeError, ValueError):
                return default

        def _bool(key: str, default: bool) -> bool:
            value = options.get(key, default)
            if isinstance(value, bool):
                return value
            if isinstance(value, str):
                return value.strip().lower() in ("1", "true", "on", "yes", "oui")
            return default

        def _text(key: str, default: str | None) -> str | None:
            value = options.get(key, default)
            if value in (None, "", "none"):
                return None
            return str(value)

        return cls(
            preheat_hours=_float("preheat_hours", ref.preheat_hours),
            preheat_adaptive=_bool("preheat_adaptive", ref.preheat_adaptive),
            preheat_outdoor_entity=_text(
                "preheat_outdoor_entity", ref.preheat_outdoor_entity
            ),
            preheat_reference_temp=_float(
                "preheat_reference_temp", ref.preheat_reference_temp
            ),
            preheat_hours_per_degree=_float(
                "preheat_hours_per_degree", ref.preheat_hours_per_degree
            ),
            preheat_hours_min=_float("preheat_hours_min", ref.preheat_hours_min),
            preheat_hours_max=_float("preheat_hours_max", ref.preheat_hours_max),
            climate_control=_bool("climate_control", ref.climate_control),
            climate_entity=_text("climate_entity", ref.climate_entity),
            temp_comfort=_float("temp_comfort", ref.temp_comfort),
            temp_cleaning=_float("temp_cleaning", ref.temp_cleaning),
            temp_vacant=_float("temp_vacant", ref.temp_vacant),
            access_code_lead_days=_int(
                "access_code_lead_days", ref.access_code_lead_days
            ),
        )


@dataclass(slots=True)
class StayState:
    """Instantané du cycle de séjour d'un logement."""

    property_id: str
    property_name: str
    phase: str
    since: datetime | None = None
    until: datetime | None = None
    preheat_hours: float = 0.0
    preheat_start: datetime | None = None
    outdoor_temperature: float | None = None
    next_arrival: datetime | None = None
    next_departure: datetime | None = None
    booking_id: str | None = None
    next_booking_id: str | None = None
    guest_name: str | None = None
    next_guest_name: str | None = None
    guest_count: int | None = None
    target_temperature: float | None = None

    @property
    def is_preparing(self) -> bool:
        return self.phase == PHASE_PREPARATION

    def as_dict(self) -> dict[str, Any]:
        return {
            "property_id": self.property_id,
            "property_name": self.property_name,
            "phase": self.phase,
            "since": self.since.isoformat() if self.since else None,
            "until": self.until.isoformat() if self.until else None,
            "preheat_hours": round(self.preheat_hours, 2),
            "preheat_start": self.preheat_start.isoformat()
            if self.preheat_start
            else None,
            "outdoor_temperature": self.outdoor_temperature,
            "next_arrival": self.next_arrival.isoformat() if self.next_arrival else None,
            "next_departure": self.next_departure.isoformat()
            if self.next_departure
            else None,
            "booking_id": self.booking_id,
            "next_booking_id": self.next_booking_id,
            "guest_name": self.guest_name,
            "next_guest_name": self.next_guest_name,
            "guest_count": self.guest_count,
            "target_temperature": self.target_temperature,
        }


def compute_preheat_hours(rules: StayRules, outdoor_temperature: float | None) -> float:
    """Durée de préchauffage, éventuellement ajustée à la température extérieure.

    Formule : ``heures = base + max(0, référence − extérieure) × heures_par_degré``,
    bornée par ``preheat_hours_min`` et ``preheat_hours_max``.

    Elle est volontairement linéaire et lisible : au-dessus de la température de
    référence, on garde la durée de base ; en dessous, on démarre plus tôt.
    """
    hours = rules.preheat_hours
    if rules.preheat_adaptive and outdoor_temperature is not None:
        deficit = max(0.0, rules.preheat_reference_temp - outdoor_temperature)
        hours += deficit * rules.preheat_hours_per_degree
    low, high = sorted((rules.preheat_hours_min, rules.preheat_hours_max))
    return min(max(hours, low), high)


def booking_window(
    booking: Booking,
    checkin_time: time,
    checkout_time: time,
    tz,
) -> tuple[datetime, datetime] | None:
    """Renvoie (arrivée, départ) en datetime pour une réservation."""
    if not booking.arrival or not booking.departure:
        return None
    start = datetime.combine(
        booking.arrival, booking.check_in_time or checkin_time, tzinfo=tz
    )
    end = datetime.combine(
        booking.departure, booking.check_out_time or checkout_time, tzinfo=tz
    )
    return start, end


def compute_stay(
    *,
    now: datetime,
    property_id: str,
    property_name: str,
    bookings: list[Booking],
    cleanings: list[Cleaning],
    rules: StayRules,
    outdoor_temperature: float | None,
    checkin_time: time,
    checkout_time: time,
    tz,
) -> StayState:
    """Détermine la phase courante d'un logement.

    Priorité : occupé > préparation > ménage > vacant. La préparation passe
    devant le ménage à dessein : si les deux se chevauchent (départ le matin,
    arrivée le soir), c'est la consigne la plus chaude qui doit gagner.
    """
    windows: list[tuple[datetime, datetime, Booking]] = []
    for booking in bookings:
        if not booking.is_active:
            continue
        window = booking_window(booking, checkin_time, checkout_time, tz)
        if window:
            windows.append((window[0], window[1], booking))
    windows.sort(key=lambda w: w[0])

    current = next((w for w in windows if w[0] <= now < w[1]), None)
    upcoming = next((w for w in windows if w[0] > now), None)

    preheat_hours = compute_preheat_hours(rules, outdoor_temperature)
    preheat_start = (
        upcoming[0] - timedelta(hours=preheat_hours) if upcoming else None
    )

    cleaning_now = next((c for c in cleanings if c.start <= now <= c.end), None)

    state = StayState(
        property_id=property_id,
        property_name=property_name,
        phase=PHASE_VACANT,
        preheat_hours=preheat_hours,
        preheat_start=preheat_start,
        outdoor_temperature=outdoor_temperature,
        next_arrival=upcoming[0] if upcoming else None,
        next_departure=upcoming[1] if upcoming else None,
        next_booking_id=upcoming[2].id if upcoming else None,
        next_guest_name=upcoming[2].guest_name if upcoming else None,
    )

    if current is not None:
        state.phase = PHASE_OCCUPIED
        state.since, state.until = current[0], current[1]
        state.booking_id = current[2].id
        state.guest_name = current[2].guest_name
        state.guest_count = current[2].guest_count
        state.target_temperature = rules.temp_comfort
    elif preheat_start is not None and preheat_start <= now < upcoming[0]:
        state.phase = PHASE_PREPARATION
        state.since, state.until = preheat_start, upcoming[0]
        state.booking_id = upcoming[2].id
        state.guest_name = upcoming[2].guest_name
        state.guest_count = upcoming[2].guest_count
        state.target_temperature = rules.temp_comfort
    elif cleaning_now is not None:
        state.phase = PHASE_CLEANING
        state.since, state.until = cleaning_now.start, cleaning_now.end
        state.booking_id = cleaning_now.departing_booking_id
        state.target_temperature = rules.temp_cleaning
    else:
        state.until = preheat_start
        state.target_temperature = rules.temp_vacant

    return state

"""Choix du planning de chauffe selon la saison et l'occupation.

Python pur, sans dépendance à Home Assistant — donc testable en isolation.

Deux questions, deux réponses :

* **quelle saison ?** hiver ou été, d'après deux dates de bascule ;
* **occupé ou vacant ?** occupé à partir de l'heure d'arrivée, vacant à partir
  de l'heure de départ — sauf si un autre voyageur arrive le jour même, auquel
  cas on ne touche à rien.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime, time
from typing import Any

from .models import Booking

SEASON_WINTER = "hiver"
SEASON_SUMMER = "ete"

_DAY_MONTH = re.compile(r"^\s*(\d{1,2})\s*[/.-]\s*(\d{1,2})\s*$")


def parse_day_month(value: Any) -> tuple[int, int]:
    """Lit une date « JJ/MM » et renvoie (mois, jour). Lève ValueError sinon."""
    match = _DAY_MONTH.match(str(value or ""))
    if not match:
        raise ValueError(f"Date attendue au format JJ/MM : {value!r}")
    day, month = int(match.group(1)), int(match.group(2))
    date(2001, month, day)  # année non bissextile : refuse aussi le 29/02
    return month, day


def _time(value: Any, default: time) -> time:
    if isinstance(value, time):
        return value
    try:
        return time.fromisoformat(str(value))
    except ValueError:
        return default


@dataclass(frozen=True, slots=True)
class HeatingPlanRules:
    """Réglages du planning de chauffe d'un logement."""

    home_id: str
    winter_occupied: str
    winter_vacant: str
    summer_occupied: str
    summer_vacant: str
    enabled: bool = True
    summer_start: tuple[int, int] = (5, 15)
    winter_start: tuple[int, int] = (10, 1)
    arrival_time: time = time(16, 0)
    departure_time: time = time(11, 0)

    @classmethod
    def from_options(cls, options: dict[str, Any]) -> HeatingPlanRules | None:
        """Construit les règles ; None si le réglage est incomplet."""
        keys = (
            "home_id",
            "winter_occupied",
            "winter_vacant",
            "summer_occupied",
            "summer_vacant",
        )
        if not all(options.get(key) for key in keys):
            return None
        try:
            summer = parse_day_month(options.get("summer_start", "15/05"))
            winter = parse_day_month(options.get("winter_start", "01/10"))
        except ValueError:
            return None
        return cls(
            **{key: str(options[key]) for key in keys},
            enabled=bool(options.get("enabled", True)),
            summer_start=summer,
            winter_start=winter,
            arrival_time=_time(options.get("arrival_time"), time(16, 0)),
            departure_time=_time(options.get("departure_time"), time(11, 0)),
        )

    def schedule_id(self, season: str, occupied: bool) -> str:
        if season == SEASON_SUMMER:
            return self.summer_occupied if occupied else self.summer_vacant
        return self.winter_occupied if occupied else self.winter_vacant


@dataclass(frozen=True, slots=True)
class HeatingTarget:
    """Planning voulu à un instant donné."""

    season: str
    occupied: bool
    schedule_id: str

    @property
    def key(self) -> str:
        """Identifie la situation : on ne bascule que lorsqu'elle change."""
        phase = "occupe" if self.occupied else "vacant"
        return f"{self.season}:{phase}:{self.schedule_id}"


def season_for(day: date, rules: HeatingPlanRules) -> str:
    """Saison du jour. Gère aussi un été à cheval sur le nouvel an."""
    current = (day.month, day.day)
    start, end = rules.summer_start, rules.winter_start
    if start <= end:
        summer = start <= current < end
    else:
        summer = current >= start or current < end
    return SEASON_SUMMER if summer else SEASON_WINTER


def is_occupied(now: datetime, bookings: list[Booking], rules: HeatingPlanRules) -> bool:
    """Le planning « occupé » doit-il être actif ?"""
    today, clock = now.date(), now.time()
    leaving = arriving = False
    for booking in bookings:
        if not booking.is_active or not booking.arrival or not booking.departure:
            continue
        started = booking.arrival < today or (
            booking.arrival == today and clock >= rules.arrival_time
        )
        ended = booking.departure < today or (
            booking.departure == today and clock >= rules.departure_time
        )
        if started and not ended:
            return True
        leaving = leaving or booking.departure == today
        arriving = arriving or booking.arrival == today
    # Départ et arrivée le même jour : on garde le planning en place.
    return leaving and arriving


def compute_target(
    now: datetime, bookings: list[Booking], rules: HeatingPlanRules
) -> HeatingTarget:
    """Planning à appliquer maintenant."""
    season = season_for(now.date(), rules)
    occupied = is_occupied(now, bookings, rules)
    return HeatingTarget(season, occupied, rules.schedule_id(season, occupied))

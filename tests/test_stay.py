"""Tests unitaires du cycle de séjour (Python pur)."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from custom_components.lodgify.models import Booking, Cleaning
from custom_components.lodgify.stay import (
    PHASE_CLEANING,
    PHASE_OCCUPIED,
    PHASE_PREPARATION,
    PHASE_VACANT,
    StayRules,
    compute_preheat_hours,
    compute_stay,
)

TZ = ZoneInfo("Europe/Paris")
DAY = date(2026, 8, 17)  # lundi


def _rules(**kwargs) -> StayRules:
    return StayRules(**kwargs)


def _booking(bid: str, arrival: date, departure: date, name: str = "Dupont") -> Booking:
    return Booking(
        id=bid,
        property_id="10",
        property_name="Gîte du Lac",
        arrival=arrival,
        departure=departure,
        status="booked",
        guest_name=name,
        guest_count=2,
    )


def _cleaning(start: datetime, end: datetime) -> Cleaning:
    return Cleaning(
        uid="clean-10-x",
        property_id="10",
        property_name="Gîte du Lac",
        day=start.date(),
        start=start,
        end=end,
        turnover=False,
        departing_booking_id="1",
        arriving_booking_id=None,
        departing_guest="Dupont",
        arriving_guest=None,
        guest_count_out=2,
        guest_count_in=None,
        next_arrival=None,
        nights_free=None,
    )


def _stay(now: datetime, bookings, cleanings, rules):
    return compute_stay(
        now=now,
        property_id="10",
        property_name="Gîte du Lac",
        bookings=bookings,
        cleanings=cleanings,
        rules=rules,
        outdoor_temperature=None,
        checkin_time=time(16, 0),
        checkout_time=time(10, 0),
        tz=TZ,
    )


# --- durée de préchauffage --------------------------------------------------


def test_preheat_fixe() -> None:
    """Sans adaptation, la durée de base est renvoyée telle quelle."""
    assert compute_preheat_hours(_rules(preheat_hours=4), None) == 4
    assert compute_preheat_hours(_rules(preheat_hours=4), -5) == 4


def test_preheat_adaptatif_au_froid() -> None:
    """Plus il fait froid, plus on démarre tôt."""
    rules = _rules(
        preheat_hours=4,
        preheat_adaptive=True,
        preheat_reference_temp=15,
        preheat_hours_per_degree=0.5,
        preheat_hours_max=24,
    )
    assert compute_preheat_hours(rules, 15) == 4  # à la référence
    assert compute_preheat_hours(rules, 5) == 9  # 10 °C sous la référence
    assert compute_preheat_hours(rules, -5) == 14


def test_preheat_adaptatif_ne_reduit_pas_par_temps_doux() -> None:
    """Au-dessus de la référence on garde la base, on ne raccourcit pas."""
    rules = _rules(preheat_hours=4, preheat_adaptive=True, preheat_reference_temp=15)
    assert compute_preheat_hours(rules, 28) == 4


def test_preheat_bornes() -> None:
    """Les bornes min/max sont respectées, même inversées par erreur."""
    rules = _rules(
        preheat_hours=4,
        preheat_adaptive=True,
        preheat_reference_temp=15,
        preheat_hours_per_degree=2,
        preheat_hours_max=8,
        preheat_hours_min=2,
    )
    assert compute_preheat_hours(rules, -20) == 8
    inverted = _rules(preheat_hours=1, preheat_hours_min=10, preheat_hours_max=2)
    assert compute_preheat_hours(inverted, None) == 2


def test_preheat_sans_capteur_retombe_sur_la_base() -> None:
    """Capteur extérieur indisponible : on ne casse rien, on garde la base."""
    rules = _rules(preheat_hours=6, preheat_adaptive=True)
    assert compute_preheat_hours(rules, None) == 6


# --- phases -----------------------------------------------------------------


def test_phase_occupe() -> None:
    booking = _booking("1", DAY, DAY + timedelta(days=3))
    now = datetime(2026, 8, 18, 12, 0, tzinfo=TZ)
    state = _stay(now, [booking], [], _rules(temp_comfort=21))
    assert state.phase == PHASE_OCCUPIED
    assert state.guest_name == "Dupont"
    assert state.target_temperature == 21


def test_phase_preparation_demarre_a_lheure() -> None:
    """La préparation commence exactement N heures avant le check-in."""
    booking = _booking("1", DAY, DAY + timedelta(days=3))
    rules = _rules(preheat_hours=6, temp_comfort=20)

    juste_avant = datetime(2026, 8, 17, 9, 59, tzinfo=TZ)
    assert _stay(juste_avant, [booking], [], rules).phase == PHASE_VACANT

    debut = datetime(2026, 8, 17, 10, 0, tzinfo=TZ)  # 16 h − 6 h
    state = _stay(debut, [booking], [], rules)
    assert state.phase == PHASE_PREPARATION
    assert state.target_temperature == 20
    assert state.until == datetime(2026, 8, 17, 16, 0, tzinfo=TZ)


def test_phase_menage() -> None:
    booking = _booking("1", DAY - timedelta(days=3), DAY)
    cleaning = _cleaning(
        datetime(2026, 8, 17, 10, 0, tzinfo=TZ), datetime(2026, 8, 17, 13, 0, tzinfo=TZ)
    )
    now = datetime(2026, 8, 17, 11, 0, tzinfo=TZ)
    state = _stay(now, [booking], [cleaning], _rules(temp_cleaning=18))
    assert state.phase == PHASE_CLEANING
    assert state.target_temperature == 18


def test_preparation_prime_sur_menage() -> None:
    """Départ le matin, arrivée le soir : c'est la consigne chaude qui gagne."""
    sortant = _booking("1", DAY - timedelta(days=2), DAY)
    entrant = _booking("2", DAY, DAY + timedelta(days=2), name="Martin")
    cleaning = _cleaning(
        datetime(2026, 8, 17, 10, 0, tzinfo=TZ), datetime(2026, 8, 17, 15, 0, tzinfo=TZ)
    )
    rules = _rules(preheat_hours=8, temp_comfort=20, temp_cleaning=18)
    now = datetime(2026, 8, 17, 11, 0, tzinfo=TZ)  # préchauffage depuis 8 h
    state = _stay(now, [sortant, entrant], [cleaning], rules)
    assert state.phase == PHASE_PREPARATION
    assert state.target_temperature == 20


def test_phase_vacant_et_consigne_hors_gel() -> None:
    """Logement vide : consigne hors-gel, jamais d'arrêt du chauffage."""
    now = datetime(2026, 8, 17, 12, 0, tzinfo=TZ)
    state = _stay(now, [], [], _rules(temp_vacant=12))
    assert state.phase == PHASE_VACANT
    assert state.target_temperature == 12
    assert state.next_arrival is None


def test_preparation_plus_longue_quand_il_fait_froid() -> None:
    """Le préchauffage adaptatif avance réellement le début de la phase."""
    booking = _booking("1", DAY, DAY + timedelta(days=2))
    rules = _rules(
        preheat_hours=4,
        preheat_adaptive=True,
        preheat_reference_temp=15,
        preheat_hours_per_degree=0.5,
        preheat_hours_max=24,
    )
    now = datetime(2026, 8, 17, 8, 0, tzinfo=TZ)  # 8 h avant le check-in

    doux = compute_stay(
        now=now, property_id="10", property_name="G", bookings=[booking], cleanings=[],
        rules=rules, outdoor_temperature=18, checkin_time=time(16, 0),
        checkout_time=time(10, 0), tz=TZ,
    )
    froid = compute_stay(
        now=now, property_id="10", property_name="G", bookings=[booking], cleanings=[],
        rules=rules, outdoor_temperature=-5, checkin_time=time(16, 0),
        checkout_time=time(10, 0), tz=TZ,
    )
    assert doux.phase == PHASE_VACANT  # 4 h → démarrage à 12 h
    assert froid.phase == PHASE_PREPARATION  # 14 h → démarrage à 2 h
    assert froid.preheat_hours == 14


def test_heritage_des_reglages_par_logement() -> None:
    base = StayRules.from_options(
        {"preheat_hours": 6, "temp_comfort": 21, "climate_control": True}
    )
    assert base.preheat_hours == 6
    assert base.climate_control is True

    override = StayRules.from_options({"preheat_hours": 12}, base)
    assert override.preheat_hours == 12
    assert override.temp_comfort == 21  # hérité
    assert override.climate_control is True  # hérité

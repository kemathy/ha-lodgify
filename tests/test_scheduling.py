"""Tests unitaires du moteur de planification des ménages."""

from __future__ import annotations

from datetime import date, time
from zoneinfo import ZoneInfo

from custom_components.lodgify.scheduling import CleaningRules, plan_slot

TZ = ZoneInfo("Europe/Paris")

# 2026-08-17 = lundi, 2026-08-22 = samedi, 2026-08-23 = dimanche
MONDAY = date(2026, 8, 17)
SATURDAY = date(2026, 8, 22)
SUNDAY = date(2026, 8, 23)


def _rules(**kwargs) -> CleaningRules:
    base = {
        "checkout_time": time(10, 0),
        "checkin_time": time(16, 0),
        "delay_after_checkout": 0,
        "duration": 180,
        "margin_before_checkin": 60,
        "work_start": time(9, 0),
        "work_end": time(19, 0),
        "workdays": frozenset(range(7)),
        "defer_days": 0,
    }
    base.update(kwargs)
    return CleaningRules(**base)


def test_delay_after_checkout() -> None:
    """Le ménage démarre après le délai configuré."""
    slot = plan_slot(MONDAY, time(10, 0), None, time(16, 0), _rules(delay_after_checkout=45), TZ)
    assert slot.start.strftime("%H:%M") == "10:45"
    assert slot.end.strftime("%H:%M") == "13:45"
    assert slot.day == MONDAY
    assert not slot.tight


def test_margin_before_checkin_on_turnover() -> None:
    """En enchaînement, le ménage se termine avant l'arrivée moins la marge."""
    rules = _rules(duration=180, margin_before_checkin=60)
    slot = plan_slot(MONDAY, time(10, 0), MONDAY, time(16, 0), rules, TZ)
    assert slot.deadline is not None
    assert slot.deadline.strftime("%H:%M") == "15:00"
    assert slot.end <= slot.deadline
    assert slot.start.strftime("%H:%M") == "10:00"
    assert not slot.tight
    assert slot.reason == "enchaînement le jour même"


def test_turnover_too_tight_is_flagged() -> None:
    """Fenêtre insuffisante : le ménage est marqué serré (priorité urgente)."""
    rules = _rules(duration=300, margin_before_checkin=90, delay_after_checkout=30)
    slot = plan_slot(MONDAY, time(11, 0), MONDAY, time(15, 0), rules, TZ)
    assert slot.tight is True


def test_working_hours_clamp_early_checkout() -> None:
    """Un départ à 7 h ne déclenche pas un ménage avant l'ouverture."""
    rules = _rules(work_start=time(9, 0))
    slot = plan_slot(MONDAY, time(7, 0), None, time(16, 0), rules, TZ)
    assert slot.start.strftime("%H:%M") == "09:00"


def test_working_hours_clamp_end() -> None:
    """Le créneau ne déborde jamais après la fin de journée."""
    rules = _rules(work_end=time(18, 0), duration=180)
    slot = plan_slot(MONDAY, time(16, 0), None, time(16, 0), rules, TZ)
    # départ à 16 h, fermeture à 18 h : impossible de caser 3 h → créneau serré
    assert slot.start.strftime("%H:%M") == "16:00"
    assert slot.end.strftime("%H:%M") == "18:00"
    assert slot.tight is True


def test_slot_pulled_earlier_to_fit_working_hours() -> None:
    """Sur un jour reporté, le créneau est calé dans la plage de travail."""
    rules = _rules(work_start=time(9, 0), work_end=time(18, 0), duration=180, defer_days=2)
    slot = plan_slot(MONDAY, time(10, 0), date(2026, 8, 27), time(16, 0), rules, TZ)
    assert slot.day == date(2026, 8, 26)
    assert slot.start.strftime("%H:%M") == "09:00"
    assert slot.end.strftime("%H:%M") == "12:00"
    assert not slot.tight


def test_sunday_is_deferred_to_monday() -> None:
    """Dimanche chômé : le ménage passe au lundi."""
    rules = _rules(workdays=frozenset({0, 1, 2, 3, 4, 5}))  # sans dimanche
    slot = plan_slot(SUNDAY, time(10, 0), None, time(16, 0), rules, TZ)
    assert slot.day == date(2026, 8, 24)  # lundi
    assert "reporté" in slot.reason


def test_weekend_off_deferred_to_monday_before_arrival() -> None:
    """Départ samedi, week-end chômé, arrivée mardi : ménage le lundi."""
    rules = _rules(workdays=frozenset({0, 1, 2, 3, 4}))  # lun–ven
    slot = plan_slot(SATURDAY, time(10, 0), date(2026, 8, 25), time(16, 0), rules, TZ)
    assert slot.day == date(2026, 8, 24)  # lundi
    assert "reporté" in slot.reason


def test_no_workday_available_keeps_departure_day() -> None:
    """Départ dimanche + arrivée lundi : impossible de reporter, on garde le jour."""
    rules = _rules(workdays=frozenset({0, 1, 2, 3, 4, 5}))  # sans dimanche
    slot = plan_slot(SUNDAY, time(10, 0), date(2026, 8, 24), time(16, 0), rules, TZ)
    assert slot.day == SUNDAY  # jamais avant le départ du client
    assert "aucun jour travaillé disponible" in slot.reason


def test_defer_to_day_before_arrival() -> None:
    """Aucune arrivée avant longtemps : le ménage est calé la veille de l'arrivée."""
    rules = _rules(defer_days=3)
    slot = plan_slot(MONDAY, time(10, 0), date(2026, 8, 27), time(16, 0), rules, TZ)
    assert slot.day == date(2026, 8, 26)
    assert slot.reason == "planifié la veille de l'arrivée"
    assert slot.start.strftime("%H:%M") == "09:00"


def test_defer_not_applied_when_arrival_is_close() -> None:
    """Arrivée proche : on reste sur le jour du départ."""
    rules = _rules(defer_days=3)
    slot = plan_slot(MONDAY, time(10, 0), date(2026, 8, 19), time(16, 0), rules, TZ)
    assert slot.day == MONDAY
    assert slot.reason == "jour du départ"


def test_rules_inheritance() -> None:
    """Les réglages d'un logement héritent des réglages globaux."""
    base = CleaningRules.from_options(
        {
            "checkout_time": "11:00:00",
            "cleaning_duration_minutes": 120,
            "workdays": ["mon", "tue", "wed", "thu", "fri"],
        }
    )
    assert base.duration == 120
    assert base.workdays == frozenset({0, 1, 2, 3, 4})

    override = CleaningRules.from_options({"cleaning_duration_minutes": 240}, base)
    assert override.duration == 240
    assert override.checkout_time == time(11, 0)  # hérité
    assert override.workdays == frozenset({0, 1, 2, 3, 4})  # hérité

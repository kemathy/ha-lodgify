"""Tests du calcul du linge (Python pur, sans Home Assistant)."""

from __future__ import annotations

from datetime import date

import pytest

from custom_components.lodgify.linen import (
    LinenRules,
    bed_allocation,
    build_laundry_runs,
    compute_kits,
    format_day,
    french_public_holidays,
    render_cancellation,
    render_messages,
)
from custom_components.lodgify.models import guest_breakdown, normalize_booking

RULES = LinenRules(enabled=True)


def _booking(
    booking_id: int,
    arrival: str,
    departure: str,
    *,
    adults: int = 2,
    children: int = 0,
    infants: int = 0,
    status: str = "Booked",
    property_id: int = 10,
):
    raw = {
        "id": booking_id,
        "property_id": property_id,
        "property_name": "Le Cap Gris Nez",
        "arrival": arrival,
        "departure": departure,
        "status": status,
        "rooms": [
            {
                "name": "Gîte",
                "people": adults,
                "guest_breakdown": {
                    "adults": adults,
                    "children": children,
                    "infants": infants,
                },
            }
        ],
    }
    if adults + children + infants == 0:
        raw["rooms"] = [{"name": "Gîte"}]
    booking = normalize_booking(raw)
    assert booking is not None
    return booking


# --- Comptage des voyageurs -------------------------------------------------


def test_guest_breakdown_preferred_over_people() -> None:
    """`people` est déprécié (adultes seuls) : guest_breakdown prime."""
    raw = {
        "rooms": [{"people": 2, "guest_breakdown": {"adults": 2, "children": 2, "infants": 1}}]
    }
    assert guest_breakdown(raw) == (2, 2, 1)
    booking = normalize_booking({"id": 1, **raw})
    assert booking.guest_count == 4
    assert (booking.adults, booking.children, booking.infants) == (2, 2, 1)


def test_guest_breakdown_top_level() -> None:
    raw = {"guest_breakdown": {"adults": 3, "children": 1}, "rooms": [{"people": 3}]}
    assert guest_breakdown(raw) == (3, 1, 0)


def test_guest_breakdown_legacy_people_only() -> None:
    assert guest_breakdown({"rooms": [{"people": 4}]}) == (4, 0, 0)
    assert guest_breakdown({"people": 5}) == (5, 0, 0)


def test_guest_breakdown_missing() -> None:
    booking = normalize_booking({"id": 1, "rooms": [{"name": "Gîte"}]})
    assert booking.guest_count is None
    assert booking.adults is None


# --- Jours fériés et jours ouvrés -------------------------------------------


def test_french_holidays_2027() -> None:
    days = french_public_holidays(2027)
    assert date(2027, 3, 29) in days  # lundi de Pâques
    assert date(2027, 5, 6) in days  # Ascension
    assert date(2027, 5, 17) in days  # lundi de Pentecôte
    assert len(days) == 11


def test_next_laundry_day_skips_weekend_and_holidays() -> None:
    assert RULES.next_laundry_day(date(2026, 12, 5)) == date(2026, 12, 7)  # sam → lun
    assert RULES.next_laundry_day(date(2026, 12, 25)) == date(2026, 12, 28)  # Noël (ven)
    no_holidays = LinenRules(enabled=True, public_holidays=False)
    assert no_holidays.next_laundry_day(date(2026, 12, 25)) == date(2026, 12, 25)


@pytest.mark.parametrize(
    ("departure", "expected"),
    [
        (date(2026, 12, 5), date(2026, 12, 3)),  # samedi → jeudi
        (date(2026, 12, 6), date(2026, 12, 3)),  # dimanche → jeudi
        (date(2026, 12, 7), date(2026, 12, 3)),  # lundi → jeudi
        (date(2026, 12, 9), date(2026, 12, 7)),  # mercredi → lundi
        (date(2026, 12, 29), date(2026, 12, 24)),  # Noël sauté
    ],
)
def test_notify_by_two_working_days(departure: date, expected: date) -> None:
    assert RULES.laundry_days_before(departure, 2) == expected


# --- Répartition des lits ---------------------------------------------------


@pytest.mark.parametrize(
    ("adults", "children", "expected"),
    [
        (1, 0, (1, 0, 0)),
        (2, 0, (1, 0, 0)),
        (1, 1, (1, 0, 0)),
        (2, 2, (1, 2, 0)),
        (3, 0, (1, 1, 0)),
        (4, 0, (2, 0, 0)),
        (6, 0, (2, 2, 0)),
        (2, 4, (1, 4, 0)),
        (8, 0, (2, 4, 0)),
        (4, 4, (2, 4, 0)),
        (0, 3, (0, 3, 0)),
        (2, 6, (2, 4, 0)),
        (8, 1, (2, 4, 1)),
    ],
)
def test_bed_allocation(adults: int, children: int, expected: tuple[int, int, int]) -> None:
    assert bed_allocation(adults, children, 2, 4) == expected


def test_kits_excludes_infants() -> None:
    kits = compute_kits(_booking(1, "2026-12-01", "2026-12-05", adults=2, children=1, infants=1), RULES)
    assert kits.guests == 3
    assert (kits.double, kits.single) == (1, 1)
    assert (kits.towels_large, kits.towels_small, kits.bath_mats) == (3, 3, 1)
    assert not kits.assumed


def test_kits_unknown_guests_assumes_capacity() -> None:
    kits = compute_kits(_booking(1, "2026-12-01", "2026-12-05", adults=0), RULES)
    assert kits.assumed
    assert (kits.double, kits.single, kits.guests) == (2, 4, 8)


# --- Lots -------------------------------------------------------------------


def test_build_runs_with_next_arrival() -> None:
    bookings = [
        _booking(1, "2026-12-01", "2026-12-05", adults=2, children=2),
        _booking(2, "2026-12-11", "2026-12-13", adults=6),
    ]
    runs = build_laundry_runs(bookings, {}, lambda _pid: RULES, include_tentative=False)
    assert [r.booking_id for r in runs] == ["1", "2"]
    first = runs[0]
    assert first.uid == "linen-10-2026-12-05-1"
    assert first.pickup == date(2026, 12, 7)
    assert first.notify_by == date(2026, 12, 3)
    assert (first.dirty.double, first.dirty.single) == (1, 2)
    assert first.next_arrival == date(2026, 12, 11)
    assert (first.clean.double, first.clean.single) == (2, 2)
    assert not first.turnover
    assert first.warnings == []
    assert runs[1].clean is None


def test_turnover_warning() -> None:
    bookings = [
        _booking(1, "2026-12-01", "2026-12-05"),
        _booking(2, "2026-12-05", "2026-12-08"),
    ]
    run = build_laundry_runs(bookings, {}, lambda _pid: RULES, include_tentative=False)[0]
    assert run.turnover
    assert any("jour même" in w for w in run.warnings)


def test_disabled_and_declined_ignored() -> None:
    bookings = [
        _booking(1, "2026-12-01", "2026-12-05"),
        _booking(2, "2026-12-06", "2026-12-08", status="Declined"),
    ]
    assert build_laundry_runs(bookings, {}, lambda _p: LinenRules(), include_tentative=False) == []
    runs = build_laundry_runs(bookings, {}, lambda _p: RULES, include_tentative=False)
    assert len(runs) == 1
    assert runs[0].clean is None  # la réservation annulée n'est pas une arrivée


def test_fingerprint_changes_with_guests() -> None:
    base = [_booking(1, "2026-12-01", "2026-12-05", adults=2)]
    more = [_booking(1, "2026-12-01", "2026-12-05", adults=6)]
    fp1 = build_laundry_runs(base, {}, lambda _p: RULES, include_tentative=False)[0].fingerprint
    fp2 = build_laundry_runs(more, {}, lambda _p: RULES, include_tentative=False)[0].fingerprint
    assert fp1 != fp2


# --- Messages ---------------------------------------------------------------


def test_format_day() -> None:
    assert format_day(date(2026, 12, 5)) == "samedi 5 décembre"


def test_render_messages() -> None:
    bookings = [
        _booking(1, "2026-12-01", "2026-12-05", adults=6),
        _booking(2, "2026-12-11", "2026-12-13", adults=2, children=2),
    ]
    runs = build_laundry_runs(bookings, {}, lambda _p: RULES, include_tentative=False)
    msg = render_messages(runs[:1], "Kevin – Gîte")
    assert "samedi 5 décembre" in msg["mail_subject"]
    assert "Ramassage possible : lundi 7 décembre (départ hors jour ouvré)." in msg["mail_text"]
    assert "PROCHAINE ARRIVÉE le vendredi 11 décembre – 4 pers." in msg["mail_text"]
    assert msg["mail_text"].endswith("Kevin – Gîte")
    assert "1 double, 2 simple" in msg["sms_text"]
    assert "<h3>" in msg["mail_html"]
    correction = render_messages(runs[:1], correction=True)
    assert correction["mail_subject"].startswith("CORRECTIF")
    assert render_messages([]) == {"mail_subject": "", "mail_text": "", "mail_html": "", "sms_text": ""}


def test_render_cancellation() -> None:
    run = build_laundry_runs(
        [_booking(1, "2026-12-01", "2026-12-05")], {}, lambda _p: RULES, include_tentative=False
    )[0]
    msg = render_cancellation([run.as_dict()])
    assert msg["mail_subject"].startswith("ANNULATION")
    assert "samedi 5 décembre" in msg["sms_text"]


def test_rules_from_options() -> None:
    rules = LinenRules.from_options(
        {
            "laundry_enabled": True,
            "laundry_workdays": ["mon", "wed"],
            "laundry_notice_days": "3",
            "laundry_beds_double": 1,
        }
    )
    assert rules.enabled
    assert rules.workdays == frozenset({0, 2})
    assert rules.notice_days == 3
    assert rules.beds_double == 1
    assert rules.beds_single == 4
    override = LinenRules.from_options({"laundry_beds_single": 2}, rules)
    assert override.enabled and override.beds_single == 2 and override.notice_days == 3

"""Tests du choix de planning, en Python pur."""

from __future__ import annotations

from datetime import date, datetime

import pytest

from custom_components.lodgify.heating_plan import (
    HeatingPlanRules,
    compute_target,
    parse_day_month,
    season_for,
)
from custom_components.lodgify.models import normalize_booking

OPTIONS = {
    "home_id": "h1",
    "winter_occupied": "ho",
    "winter_vacant": "hv",
    "summer_occupied": "eo",
    "summer_vacant": "ev",
    "arrival_time": "16:00:00",
    "departure_time": "11:00:00",
}
RULES = HeatingPlanRules.from_options(OPTIONS)


def _booking(arrival: str, departure: str, status: str = "Booked"):
    return normalize_booking(
        {
            "id": arrival,
            "property_id": 10,
            "arrival": arrival,
            "departure": departure,
            "status": status,
        }
    )


def _at(moment: str, *bookings) -> str:
    return compute_target(datetime.fromisoformat(moment), list(bookings), RULES).schedule_id


@pytest.mark.parametrize(
    ("moment", "expected"),
    [
        ("2026-12-19T23:59", "hv"),  # veille
        ("2026-12-20T15:59", "hv"),  # jour J, avant l'heure
        ("2026-12-20T16:00", "ho"),  # bascule à 16 h pile
        ("2026-12-22T03:00", "ho"),  # en cours de séjour
        ("2026-12-23T10:59", "ho"),  # matin du départ
        ("2026-12-23T11:00", "hv"),  # départ sans autre arrivée
    ],
)
def test_sejour_simple(moment: str, expected: str) -> None:
    assert _at(moment, _booking("2026-12-20", "2026-12-23")) == expected


def test_enchainement_le_meme_jour() -> None:
    stays = (_booking("2026-12-20", "2026-12-23"), _booking("2026-12-23", "2026-12-26"))
    for clock in ("10:59", "11:00", "13:30", "16:00", "23:00"):
        assert _at(f"2026-12-23T{clock}", *stays) == "ho"


def test_arrivee_le_lendemain_repasse_vacant() -> None:
    stays = (_booking("2026-12-20", "2026-12-23"), _booking("2026-12-24", "2026-12-26"))
    assert _at("2026-12-23T12:00", *stays) == "hv"
    assert _at("2026-12-24T15:00", *stays) == "hv"
    assert _at("2026-12-24T16:00", *stays) == "ho"


def test_annulation_ignoree() -> None:
    assert _at("2026-12-21T12:00", _booking("2026-12-20", "2026-12-23", "Declined")) == "hv"


def test_ete() -> None:
    stay = _booking("2027-07-01", "2027-07-05")
    assert _at("2027-07-02T12:00", stay) == "eo"
    assert _at("2027-07-06T12:00", stay) == "ev"


def test_changement_de_saison_pendant_un_sejour() -> None:
    stay = _booking("2027-05-13", "2027-05-17")
    assert _at("2027-05-14T23:59", stay) == "ho"
    assert _at("2027-05-15T00:00", stay) == "eo"


def test_bornes_des_saisons() -> None:
    assert season_for(date(2027, 5, 14), RULES) == "hiver"
    assert season_for(date(2027, 5, 15), RULES) == "ete"
    assert season_for(date(2027, 9, 30), RULES) == "ete"
    assert season_for(date(2027, 10, 1), RULES) == "hiver"
    south = HeatingPlanRules.from_options(
        {**OPTIONS, "summer_start": "01/11", "winter_start": "01/04"}
    )
    assert season_for(date(2027, 1, 10), south) == "ete"
    assert season_for(date(2027, 7, 10), south) == "hiver"


def test_dates() -> None:
    assert parse_day_month("15/05") == (5, 15)
    assert parse_day_month("1-10") == (10, 1)
    for bad in ("", "31/02", "29/02", "05/15", "mai", None):
        with pytest.raises(ValueError):
            parse_day_month(bad)


def test_reglage_incomplet() -> None:
    assert HeatingPlanRules.from_options({**OPTIONS, "winter_vacant": None}) is None

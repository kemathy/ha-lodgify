"""Tests d'intégration de custom_components.lodgify."""

from __future__ import annotations

from datetime import date, timedelta
from unittest.mock import AsyncMock, patch

import pytest
from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.lodgify.const import CONF_API_KEY, DOMAIN

TODAY = date.today()


def _iso(offset: int) -> str:
    return (TODAY + timedelta(days=offset)).isoformat()


PROPERTIES = [
    {"id": 10, "name": "Gîte du Lac"},
    {"id": 11, "name": "Studio Centre"},
]

BOOKINGS = [
    {
        "id": 1,
        "property_id": 10,
        "property_name": "Gîte du Lac",
        "arrival": _iso(-3),
        "departure": _iso(0),
        "status": "Booked",
        "guest": {"name": "Dupont", "phone": "+33600000000"},
        "rooms": [{"name": "Tout le gîte", "people": 4}],
        "source_text": "Airbnb",
    },
    {
        "id": 2,
        "property_id": 10,
        "property_name": "Gîte du Lac",
        "arrival": _iso(0),
        "departure": _iso(5),
        "status": "Booked",
        "guest": {"name": "Martin"},
        "rooms": [{"people": 2}],
    },
    {
        "id": 3,
        "property_id": 11,
        "property_name": "Studio Centre",
        "arrival": _iso(1),
        "departure": _iso(4),
        "status": "Booked",
        "guest": {"name": "Nguyen"},
        "rooms": [{"people": 2}],
    },
]


@pytest.fixture
def mock_api():
    with patch(
        "custom_components.lodgify.api.LodgifyClient.async_get_properties",
        AsyncMock(return_value=PROPERTIES),
    ), patch(
        "custom_components.lodgify.api.LodgifyClient.async_get_bookings",
        AsyncMock(return_value=BOOKINGS),
    ):
        yield


async def _setup(hass: HomeAssistant, options: dict | None = None) -> MockConfigEntry:
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={CONF_API_KEY: "abc123"},
        options=options or {},
        title="Lodgify",
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def test_setup_creates_entities(hass: HomeAssistant, mock_api) -> None:
    """L'intégration se charge et crée les entités attendues."""
    await _setup(hass)

    states = hass.states.async_entity_ids()
    calendars = [e for e in states if e.startswith("calendar.")]
    sensors = [e for e in states if e.startswith("sensor.")]
    todos = [e for e in states if e.startswith("todo.")]
    binaries = [e for e in states if e.startswith("binary_sensor.")]

    # 1 calendrier ménages + 1 calendrier par logement
    assert len(calendars) == 3
    # 5 capteurs globaux (dont dernière synchro) + 6 par logement (2 logements)
    assert len(sensors) == 17
    assert len(todos) == 1
    # connexion API + (occupé, ménage aujourd'hui, préparation) par logement
    assert len(binaries) == 7


async def test_departures_today_are_queried(hass: HomeAssistant) -> None:
    """Le départ du jour est interrogé explicitement (Current peut l'exclure)."""
    calls: list[dict] = []

    async def _bookings(stay_filter="Upcoming", stay_filter_date=None, **kwargs):
        calls.append({"filter": stay_filter, "date": stay_filter_date})
        if stay_filter == "Current":
            # Lodgify peut exclure une réservation qui se termine aujourd'hui
            return [b for b in BOOKINGS if b["departure"] > _iso(0)]
        if stay_filter == "Upcoming":
            return [b for b in BOOKINGS if b["arrival"] >= _iso(0)]
        if stay_filter == "DepartureDate":
            return [b for b in BOOKINGS if b["departure"] == stay_filter_date]
        return BOOKINGS

    with patch(
        "custom_components.lodgify.api.LodgifyClient.async_get_properties",
        AsyncMock(return_value=PROPERTIES),
    ), patch(
        "custom_components.lodgify.api.LodgifyClient.async_get_bookings",
        AsyncMock(side_effect=_bookings),
    ):
        await _setup(hass)

    assert {"filter": "DepartureDate", "date": _iso(0)} in calls
    # la réservation qui part aujourd'hui produit bien un ménage
    state = hass.states.get("sensor.lodgify_menages_aujourd_hui")
    assert state.state == "1"
    assert state.attributes["cleanings"][0]["turnover"] is True


async def test_devices_are_linked(hass: HomeAssistant, mock_api) -> None:
    """L'appareil compte existe et les logements y sont rattachés."""
    from homeassistant.helpers import device_registry as dr

    entry = await _setup(hass)
    registry = dr.async_get(hass)
    hub = registry.async_get_device(identifiers={(DOMAIN, entry.entry_id)})
    assert hub is not None

    for property_id in ("10", "11"):
        device = registry.async_get_device(
            identifiers={(DOMAIN, f"{entry.entry_id}_{property_id}")}
        )
        assert device is not None
        assert device.via_device_id == hub.id


async def test_cleanings_and_turnover(hass: HomeAssistant, mock_api) -> None:
    """Le ménage du jour est détecté comme un enchaînement."""
    await _setup(hass)

    state = hass.states.get("sensor.lodgify_menages_aujourd_hui")
    assert state is not None, hass.states.async_entity_ids("sensor")
    assert state.state == "1"
    cleanings = state.attributes["cleanings"]
    assert cleanings[0]["turnover"] is True
    assert cleanings[0]["priority"] == "urgent"
    assert cleanings[0]["departing_guest"] == "Dupont"
    assert cleanings[0]["arriving_guest"] == "Martin"


async def test_occupancy(hass: HomeAssistant, mock_api) -> None:
    """Le logement occupé aujourd'hui est bien marqué occupé."""
    await _setup(hass)
    occupied = [
        s
        for s in hass.states.async_all("binary_sensor")
        if s.attributes.get("device_class") == "occupancy"
    ]
    assert len(occupied) == 2
    assert any(s.state == "on" for s in occupied)


async def test_service_get_cleanings(hass: HomeAssistant, mock_api) -> None:
    """Le service renvoie les ménages de la période."""
    await _setup(hass)
    result = await hass.services.async_call(
        DOMAIN,
        "get_cleanings",
        {"start_date": _iso(-1), "end_date": _iso(10)},
        blocking=True,
        return_response=True,
    )
    assert result["count"] >= 3
    uids = [c["uid"] for c in result["cleanings"]]
    assert len(set(uids)) == len(uids)


async def test_todo_list(hass: HomeAssistant, mock_api) -> None:
    """La liste de ménages contient un item par départ et peut être cochée."""
    await _setup(hass)
    result = await hass.services.async_call(
        "todo",
        "get_items",
        {},
        target={"entity_id": "todo.lodgify_menages_a_faire"},
        blocking=True,
        return_response=True,
    )
    items = next(iter(result.values()))["items"]
    assert len(items) == 3
    assert all(i["status"] == "needs_action" for i in items)

    await hass.services.async_call(
        "todo",
        "update_item",
        {"item": items[0]["uid"], "status": "completed"},
        target={"entity_id": "todo.lodgify_menages_a_faire"},
        blocking=True,
    )
    await hass.async_block_till_done()
    result = await hass.services.async_call(
        "todo",
        "get_items",
        {},
        target={"entity_id": "todo.lodgify_menages_a_faire"},
        blocking=True,
        return_response=True,
    )
    items = next(iter(result.values()))["items"]
    assert sum(1 for i in items if i["status"] == "completed") == 1


async def test_calendar_events(hass: HomeAssistant, mock_api) -> None:
    """Le calendrier des ménages expose les évènements."""
    await _setup(hass)
    result = await hass.services.async_call(
        "calendar",
        "get_events",
        {"start_date_time": f"{_iso(-2)} 00:00:00", "end_date_time": f"{_iso(10)} 00:00:00"},
        target={"entity_id": "calendar.lodgify_menages"},
        blocking=True,
        return_response=True,
    )
    events = next(iter(result.values()))["events"]
    assert len(events) == 3
    assert any("enchaînement" in e["summary"] for e in events)


async def test_schedule_options_applied(hass: HomeAssistant, mock_api) -> None:
    """Les options de planification globales sont bien prises en compte."""
    await _setup(
        hass,
        {
            "checkout_time": "10:00:00",
            "delay_after_checkout_minutes": 60,
            "cleaning_duration_minutes": 90,
            "work_start": "08:00:00",
            "work_end": "20:00:00",
        },
    )
    result = await hass.services.async_call(
        DOMAIN,
        "get_cleanings",
        {"start_date": _iso(0), "end_date": _iso(10)},
        blocking=True,
        return_response=True,
    )
    # le ménage sans enchaînement démarre à 11:00 (10:00 + 60 min) et dure 90 min
    simple = [c for c in result["cleanings"] if not c["turnover"]][0]
    assert simple["start"][11:16] == "11:00"
    assert simple["duration_minutes"] == 90


async def test_per_property_override(hass: HomeAssistant, mock_api) -> None:
    """Un logement peut avoir ses propres règles."""
    await _setup(
        hass,
        {
            "delay_after_checkout_minutes": 0,
            "cleaning_duration_minutes": 120,
            "property_rules": {"11": {"cleaning_duration_minutes": 240}},
        },
    )
    result = await hass.services.async_call(
        DOMAIN,
        "get_cleanings",
        {"start_date": _iso(0), "end_date": _iso(10)},
        blocking=True,
        return_response=True,
    )
    by_property = {c["property_id"]: c for c in result["cleanings"] if not c["turnover"]}
    assert by_property["10"]["duration_minutes"] == 120
    assert by_property["11"]["duration_minutes"] == 240


async def test_workdays_defer(hass: HomeAssistant, mock_api) -> None:
    """Aucun jour travaillé coché ne casse pas la planification."""
    await _setup(hass, {"workdays": ["mon", "tue", "wed", "thu", "fri"]})
    state = hass.states.get("sensor.lodgify_prochain_menage")
    assert state is not None
    assert state.state not in ("unknown", "unavailable")


async def test_unload(hass: HomeAssistant, mock_api) -> None:
    """L'intégration se décharge proprement."""
    entry = await _setup(hass)
    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    assert not hass.data.get(DOMAIN)


async def test_stay_phase_sensor(hass: HomeAssistant, mock_api) -> None:
    """Le capteur de cycle de séjour reflète l'occupation réelle."""
    await _setup(hass)
    # Gîte du Lac : Martin arrive aujourd'hui et repart dans 5 jours
    state = hass.states.get("sensor.gite_du_lac_cycle_de_sejour")
    assert state is not None
    assert state.state in ("occupe", "preparation", "menage", "vacant")
    assert "phase" in state.attributes


async def test_access_code_service_and_sensor(hass: HomeAssistant, mock_api) -> None:
    """Un code enregistré remonte dans le capteur, sans passer par l'historique."""
    await _setup(hass)

    sensor_id = "sensor.gite_du_lac_code_d_acces"
    before = hass.states.get(sensor_id)
    assert before is not None
    assert before.state in ("manquant", "aucun")

    booking_id = before.attributes.get("booking_id")
    assert booking_id, before.attributes

    await hass.services.async_call(
        DOMAIN,
        "set_access_code",
        {"booking_id": booking_id, "code": "482913", "provider": "igloohome"},
        blocking=True,
    )
    await hass.async_block_till_done()

    after = hass.states.get(sensor_id)
    assert after.state in ("actif", "programme")
    assert after.attributes["code"] == "482913"
    assert after.attributes["provider"] == "igloohome"

    await hass.services.async_call(
        DOMAIN, "clear_access_code", {"booking_id": booking_id}, blocking=True
    )
    await hass.async_block_till_done()
    assert hass.states.get(sensor_id).state == "manquant"


async def test_access_code_not_recorded(hass: HomeAssistant, mock_api) -> None:
    """Le code est exclu de l'enregistrement (historique / logbook)."""
    from homeassistant.helpers import entity_registry as er

    await _setup(hass)
    registry = er.async_get(hass)
    entry = registry.async_get("sensor.gite_du_lac_code_d_acces")
    assert entry is not None

    platform = hass.data["entity_components"]["sensor"]
    entity = platform.get_entity("sensor.gite_du_lac_code_d_acces")
    assert "code" in entity._Entity__combined_unrecorded_attributes


async def test_climate_control_applies_setpoint(hass: HomeAssistant, mock_api) -> None:
    """Avec le pilotage direct, une consigne est envoyée au thermostat."""
    calls = []

    async def _record(call):
        calls.append(call.data)

    hass.services.async_register("climate", "set_temperature", _record)
    hass.states.async_set("climate.gite", "heat", {"temperature": 15})

    await _setup(
        hass,
        {
            "climate_control": True,
            "climate_entity": "climate.gite",
            "temp_comfort": 21,
            "temp_vacant": 12,
        },
    )
    await hass.async_block_till_done()

    assert calls, "aucune consigne envoyée"
    assert all(c["entity_id"] == "climate.gite" for c in calls)
    assert all(c["temperature"] in (21, 12, 18) for c in calls)


async def test_no_climate_call_when_disabled(hass: HomeAssistant, mock_api) -> None:
    """Sans pilotage direct, l'intégration ne touche à aucun thermostat."""
    calls = []

    async def _record(call):
        calls.append(call.data)

    hass.services.async_register("climate", "set_temperature", _record)
    hass.states.async_set("climate.gite", "heat", {"temperature": 15})

    await _setup(hass, {"climate_entity": "climate.gite"})
    await hass.async_block_till_done()
    assert calls == []

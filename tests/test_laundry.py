"""Tests d'intégration : linge, registre des envois et santé de l'API."""

from __future__ import annotations

import copy
from datetime import date, timedelta
from unittest.mock import AsyncMock, patch

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import issue_registry as ir
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.lodgify.api import LodgifyApiError
from custom_components.lodgify.const import CONF_API_KEY, DOMAIN

TODAY = date.today()


def _iso(offset: int) -> str:
    return (TODAY + timedelta(days=offset)).isoformat()


PROPERTIES = [{"id": 10, "name": "Le Cap Gris Nez"}]

BOOKINGS = [
    {
        "id": 1,
        "property_id": 10,
        "arrival": _iso(-2),
        "departure": _iso(2),
        "status": "Booked",
        "rooms": [{"people": 2, "guest_breakdown": {"adults": 2, "children": 2}}],
    },
    {
        "id": 2,
        "property_id": 10,
        "arrival": _iso(4),
        "departure": _iso(7),
        "status": "Booked",
        "rooms": [{"people": 6, "guest_breakdown": {"adults": 6}}],
    },
]

# Tous les jours ouvrés, sans jours fériés : préavis = départ − N jours
# calendaires, ce qui rend les tests indépendants du jour où ils tournent.
LAUNDRY_OPTIONS = {
    "laundry_enabled": True,
    "laundry_workdays": ["mon", "tue", "wed", "thu", "fri", "sat", "sun"],
    "laundry_public_holidays": False,
    "laundry_notice_days": 2,
    "laundry_signature": "Kevin",
}


class FakeApi:
    """API simulée dont on peut changer les réponses entre deux rafraîchissements."""

    def __init__(self) -> None:
        self.bookings = copy.deepcopy(BOOKINGS)
        self.fail = False

    async def properties(self, *args, **kwargs):
        if self.fail:
            raise LodgifyApiError("timeout")
        return PROPERTIES

    async def bookings_for(self, *args, **kwargs):
        return self.bookings


@pytest.fixture
def api():
    fake = FakeApi()
    with patch(
        "custom_components.lodgify.api.LodgifyClient.async_get_properties",
        AsyncMock(side_effect=fake.properties),
    ), patch(
        "custom_components.lodgify.api.LodgifyClient.async_get_bookings",
        AsyncMock(side_effect=fake.bookings_for),
    ):
        yield fake


async def _setup(hass: HomeAssistant, options: dict | None = None) -> MockConfigEntry:
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={CONF_API_KEY: "abc123"},
        options=LAUNDRY_OPTIONS if options is None else options,
        title="Lodgify",
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def _refresh(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    await hass.data[DOMAIN][entry.entry_id].async_refresh()
    await hass.async_block_till_done()


async def _get_laundry(hass: HomeAssistant, **data) -> dict:
    return await hass.services.async_call(
        DOMAIN, "get_laundry", data, blocking=True, return_response=True
    )


async def test_get_laundry(hass: HomeAssistant, api: FakeApi) -> None:
    await _setup(hass)
    result = await _get_laundry(hass)
    assert result["count"] == 2
    first = result["runs"][0]
    assert first["uid"] == f"linen-10-{_iso(2)}-1"
    assert first["dirty"]["beds_double"] == 1
    assert first["dirty"]["beds_single"] == 2
    assert first["dirty"]["guests"] == 4  # les enfants sont comptés
    assert first["clean"]["guests"] == 6
    assert first["next_arrival"] == _iso(4)
    assert first["notify_by"] == _iso(0)
    assert first["notified"] is False
    assert "Kevin" in result["mail_text"]
    assert result["sms_text"]

    # seul le premier départ a atteint sa date limite de notification
    due = await _get_laundry(hass, due_only=True)
    assert [r["booking_id"] for r in due["runs"]] == ["1"]

    sensor = hass.states.get("sensor.lodgify_linge_a_notifier")
    assert sensor.state == "1"


async def test_laundry_disabled(hass: HomeAssistant, api: FakeApi) -> None:
    await _setup(hass, {})
    result = await _get_laundry(hass)
    assert result["count"] == 0
    assert result["mail_text"] == ""
    assert hass.states.get("sensor.lodgify_linge_a_notifier") is None


async def test_mark_notified_and_pending(hass: HomeAssistant, api: FakeApi) -> None:
    await _setup(hass)
    uid = f"linen-10-{_iso(2)}-1"
    response = await hass.services.async_call(
        DOMAIN,
        "mark_laundry_notified",
        {"uids": [uid, "inconnu"]},
        blocking=True,
        return_response=True,
    )
    assert response == {"updated": [uid], "unknown": ["inconnu"]}

    pending = await _get_laundry(hass, due_only=True, pending_only=True)
    assert pending["count"] == 0
    assert hass.states.get("sensor.lodgify_linge_a_notifier").state == "0"

    everything = await _get_laundry(hass)
    assert everything["runs"][0]["notified"] is True
    assert everything["runs"][0]["notified_at"]

    await hass.services.async_call(
        DOMAIN, "mark_laundry_notified", {"uids": uid, "notified": False}, blocking=True
    )
    pending = await _get_laundry(hass, due_only=True, pending_only=True)
    assert pending["count"] == 1


async def test_change_after_notification_fires_event(
    hass: HomeAssistant, api: FakeApi
) -> None:
    entry = await _setup(hass)
    events = []
    hass.bus.async_listen("lodgify_laundry_changed", events.append)
    uid = f"linen-10-{_iso(2)}-1"
    await hass.services.async_call(
        DOMAIN, "mark_laundry_notified", {"uids": [uid]}, blocking=True
    )

    # aucun changement : pas d'évènement
    await _refresh(hass, entry)
    assert events == []

    # la prochaine arrivée passe de 6 à 8 personnes
    api.bookings[1]["rooms"] = [{"guest_breakdown": {"adults": 8}}]
    await _refresh(hass, entry)
    assert len(events) == 1
    data = events[0].data
    assert data["change"] == "updated"
    assert data["run"]["clean"]["guests"] == 8
    assert data["previous"]["clean"]["guests"] == 6
    assert data["mail_subject"].startswith("CORRECTIF")

    # le même changement ne se signale qu'une fois
    await _refresh(hass, entry)
    assert len(events) == 1

    # le séjour est annulé
    api.bookings[0]["status"] = "Declined"
    await _refresh(hass, entry)
    assert len(events) == 2
    assert events[1].data["change"] == "cancelled"
    assert events[1].data["mail_subject"].startswith("ANNULATION")
    await _refresh(hass, entry)
    assert len(events) == 2


async def test_registry_survives_reload(hass: HomeAssistant, api: FakeApi) -> None:
    entry = await _setup(hass)
    uid = f"linen-10-{_iso(2)}-1"
    await hass.services.async_call(
        DOMAIN, "mark_laundry_notified", {"uids": [uid]}, blocking=True
    )
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    result = await _get_laundry(hass)
    assert result["runs"][0]["notified"] is True


async def test_api_health(hass: HomeAssistant, api: FakeApi) -> None:
    entry = await _setup(hass)
    state = hass.states.get("binary_sensor.lodgify_connexion_api")
    assert state.state == "on"
    assert state.attributes["consecutive_failures"] == 0
    assert hass.states.get("sensor.lodgify_derniere_synchronisation").state not in (
        "unknown",
        "unavailable",
    )

    api.fail = True
    issues = ir.async_get(hass)
    for _ in range(3):
        await _refresh(hass, entry)
    state = hass.states.get("binary_sensor.lodgify_connexion_api")
    assert state.state == "off"  # reste disponible pour être exploité
    assert issues.async_get_issue(DOMAIN, f"api_unreachable_{entry.entry_id}") is None

    await _refresh(hass, entry)
    issue = issues.async_get_issue(DOMAIN, f"api_unreachable_{entry.entry_id}")
    assert issue is not None
    assert issue.translation_placeholders["error"] == "timeout"

    api.fail = False
    await _refresh(hass, entry)
    assert hass.states.get("binary_sensor.lodgify_connexion_api").state == "on"
    assert issues.async_get_issue(DOMAIN, f"api_unreachable_{entry.entry_id}") is None


async def test_options_flow_laundry(hass: HomeAssistant, api: FakeApi) -> None:
    entry = await _setup(hass, {})
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["type"] is FlowResultType.MENU
    assert "laundry" in result["menu_options"]
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "laundry"}
    )
    assert result["type"] is FlowResultType.FORM
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            "laundry_enabled": True,
            "laundry_workdays": ["mon", "tue", "wed", "thu", "fri"],
            "laundry_public_holidays": True,
            "laundry_notice_days": 2,
            "laundry_beds_double": 2,
            "laundry_beds_single": 4,
            "laundry_bath_mats": 1,
            "laundry_signature": "Kevin – Le Cap Gris Nez",
        },
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert entry.options["laundry_enabled"] is True
    await hass.async_block_till_done()

    # surcharge par logement
    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "property"}
    )
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"property_id": "10"}
    )
    assert "property_laundry" in result["menu_options"]
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "property_laundry"}
    )
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            "inherit": False,
            "laundry_enabled": True,
            "laundry_workdays": ["mon", "tue", "wed", "thu", "fri"],
            "laundry_public_holidays": True,
            "laundry_notice_days": 3,
            "laundry_beds_double": 1,
            "laundry_beds_single": 2,
            "laundry_bath_mats": 1,
            "laundry_signature": "",
        },
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert entry.options["laundry_rules"]["10"]["laundry_beds_double"] == 1
    await hass.async_block_till_done()
    coordinator = hass.data[DOMAIN][entry.entry_id]
    assert coordinator.linen_rules_for("10").notice_days == 3
    assert coordinator.linen_rules_for("10").beds_double == 1

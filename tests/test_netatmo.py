"""Tests du chauffage Netatmo dans une instance Home Assistant."""

from __future__ import annotations

from urllib.parse import parse_qs, urlsplit

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import issue_registry as ir
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_capture_events,
    async_fire_time_changed,
)
from unittest.mock import AsyncMock, patch

from custom_components.lodgify.const import CONF_API_KEY, DOMAIN
from custom_components.lodgify.netatmo import BASE_URL, extract_code

RULES = {
    "enabled": True,
    "home_id": "h1",
    "winter_occupied": "ho",
    "winter_vacant": "hv",
    "summer_occupied": "eo",
    "summer_vacant": "ev",
    "summer_start": "15/05",
    "winter_start": "01/10",
    "arrival_time": "16:00:00",
    "departure_time": "11:00:00",
}
BOOKING = {
    "id": 1,
    "property_id": 10,
    "arrival": "2026-12-20",
    "departure": "2026-12-23",
    "status": "Booked",
}
SELECT = "select.gite_du_lac_planning_de_chauffe"


class FakeNetatmo:
    """Faux serveur : jetons à usage unique, deux domiciles, un planning actif."""

    def __init__(self, mocker) -> None:
        self.selected = "hv"
        self.mode = "schedule"
        self.refresh = "r0"
        self.valid = "a0"
        self.count = 0
        self.down = False
        self.ignore_switch = False
        self.schedules = {"ho": "Hiver occupé", "hv": "Hiver vide", "eo": "Été occupé", "ev": "Été vide"}
        self.calls: list[str] = []
        self.room = {"therm_setpoint_mode": "home", "therm_setpoint_temperature": 20}
        self.setpoints: list[dict] = []
        self.legacy = False  # ancien Thermostat Intelligent (setroomthermpoint)
        for path in (
            "/oauth2/token",
            "/api/homesdata",
            "/api/homestatus",
            "/api/switchhomeschedule",
            "/api/setthermmode",
            "/api/setroomthermpoint",
            "/api/setstate",
        ):
            mocker.post(BASE_URL + path, side_effect=self.handle)

    async def handle(self, method, url, data):
        from pytest_homeassistant_custom_component.test_util.aiohttp import (
            AiohttpClientMockResponse,
        )

        def reply(body, status=200):
            return AiohttpClientMockResponse(method, url, status=status, json=body)

        path = url.path
        self.calls.append(path)
        if self.down:
            return reply({}, 503)
        if path == "/oauth2/token":
            ok = data.get("code") == "bon-code" or data.get("refresh_token") == self.refresh
            if not ok:
                return reply({"error": "invalid_grant"}, 400)
            self.count += 1
            self.refresh, self.valid = f"r{self.count}", f"a{self.count}"
            return reply(
                {"access_token": self.valid, "refresh_token": self.refresh, "expires_in": 10800}
            )
        if path == "/api/homesdata":
            return reply(
                {
                    "status": "ok",
                    "body": {
                        "homes": [
                            {"id": "h0", "name": "Sans chauffage"},
                            {
                                "id": "h1",
                                "name": "Chez nous",
                                "therm_mode": self.mode,
                                "therm_setpoint_default_duration": 120,
                                "schedules": [
                                    {
                                        "id": sid,
                                        "name": name,
                                        "type": "therm",
                                        **({"selected": True} if sid == self.selected else {}),
                                    }
                                    for sid, name in self.schedules.items()
                                ]
                                + [{"id": "x", "name": "Élec", "type": "electricity"}],
                            },
                        ]
                    },
                }
            )
        if path == "/api/homestatus":
            return reply(
                {
                    "status": "ok",
                    "body": {
                        "home": {
                            "rooms": [
                                {
                                    "id": "salon",
                                    "therm_measured_temperature": 19.4,
                                    **self.room,
                                }
                            ],
                            "modules": [{"type": "NTDC", "boiler_status": True}],
                        }
                    },
                }
            )
        if path == "/api/setstate":
            if self.legacy:
                return reply({"error": {"code": 21, "message": "invalid device"}}, 400)
            import json

            body = json.loads(data)["home"]
            room = body["rooms"][0]
            entry = {"home_id": body["id"], "room_id": room["id"], "mode": room["therm_setpoint_mode"]}
            if "therm_setpoint_temperature" in room:
                entry["temp"] = str(room["therm_setpoint_temperature"])
                entry["endtime"] = str(room["therm_setpoint_end_time"])
            data = entry
            path = "/api/setroomthermpoint"
        elif path == "/api/setroomthermpoint" and not self.legacy:
            return reply(
                {"error": {"code": 21, "message": "The device is not a ThermRelay"}}, 403
            )
        if path == "/api/setroomthermpoint":
            self.setpoints.append(dict(data))
            self.room = {
                "therm_setpoint_mode": data["mode"],
                "therm_setpoint_temperature": float(data.get("temp", 20)),
                "therm_setpoint_end_time": int(data.get("endtime", 0)),
            }
        elif path == "/api/setthermmode":
            self.mode = data["mode"]
        elif not self.ignore_switch:
            self.selected = data["schedule_id"]
        return reply({"status": "ok"})

    @property
    def switches(self) -> int:
        return self.calls.count("/api/switchhomeschedule")


@pytest.fixture
def server(aioclient_mock):
    return FakeNetatmo(aioclient_mock)


@pytest.fixture
def bookings():
    return [dict(BOOKING)]


@pytest.fixture(autouse=True)
async def environment(hass, bookings):
    await hass.config.async_set_time_zone("Europe/Paris")
    with patch(
        "custom_components.lodgify.api.LodgifyClient.async_get_properties",
        AsyncMock(return_value=[{"id": 10, "name": "Gîte du Lac"}]),
    ), patch(
        "custom_components.lodgify.api.LodgifyClient.async_get_bookings",
        AsyncMock(side_effect=lambda **_: bookings),
    ):
        yield


async def _setup(hass, hass_storage, linked=True, rules=None) -> MockConfigEntry:
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={CONF_API_KEY: "abc"},
        options={"netatmo_rules": {"10": {**RULES, **(rules or {})}}} if linked else {},
    )
    if linked:
        key = f"{DOMAIN}.{entry.entry_id}.netatmo"
        hass_storage[key] = {
            "version": 1,
            "key": key,
            "data": {
                "client_id": "id",
                "client_secret": "secret-app",
                "access_token": "a0",
                "refresh_token": "r0",
                "expires_at": 0,
            },
        }
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def _go(hass, freezer, moment: str) -> None:
    """Avance l'horloge (heure de Paris) et laisse passer les minuteries."""
    freezer.move_to(dt_util.parse_datetime(moment + "+01:00"))
    async_fire_time_changed(hass)
    await hass.async_block_till_done(wait_background_tasks=True)


async def test_cycle_complet(hass: HomeAssistant, hass_storage, server, freezer) -> None:
    freezer.move_to("2026-12-20T15:50:00+01:00")
    events = async_capture_events(hass, "lodgify_heating_plan_changed")
    entry = await _setup(hass, hass_storage)
    assert hass.states.get(SELECT).state == "Hiver vide"
    assert server.switches == 0
    assert hass.states.get("sensor.gite_du_lac_temperature").state == "19.4"
    assert hass.states.get("binary_sensor.gite_du_lac_chaudiere").state == "on"

    await _go(hass, freezer, "2026-12-20T15:59:30")
    assert server.selected == "hv"
    await _go(hass, freezer, "2026-12-20T16:00:40")
    assert server.selected == "ho"
    assert hass.states.get(SELECT).state == "Hiver occupé"
    assert events[-1].data["schedule"] == "Hiver occupé"
    assert events[-1].data["previous_schedule"] == "Hiver vide"

    # Redémarrage : rien n'est rejoué
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert server.switches == 1

    await _go(hass, freezer, "2026-12-23T11:01:00")
    assert server.selected == "hv"
    assert len(events) == 2


async def test_choix_manuel_respecte(hass, hass_storage, server, freezer) -> None:
    freezer.move_to("2026-12-18T09:00:00+01:00")
    await _setup(hass, hass_storage)
    await hass.services.async_call(
        "select", "select_option", {"entity_id": SELECT, "option": "Été vide"}, blocking=True
    )
    assert server.selected == "ev"
    await _go(hass, freezer, "2026-12-18T12:00:00")
    assert server.selected == "ev"  # pas de retour forcé
    await _go(hass, freezer, "2026-12-20T16:01:00")
    assert server.selected == "ho"


async def test_bascule_automatique_desactivee(hass, hass_storage, server, freezer) -> None:
    freezer.move_to("2026-12-21T09:00:00+01:00")
    await _setup(hass, hass_storage, rules={"enabled": False})
    assert server.switches == 0
    assert hass.states.get(SELECT).attributes["planned_schedule"] == "Hiver occupé"


async def test_sort_du_mode_absent(hass, hass_storage, server, freezer) -> None:
    freezer.move_to("2026-12-21T09:00:00+01:00")
    server.selected, server.mode = "ho", "away"
    await _setup(hass, hass_storage)
    assert server.mode == "schedule"


async def test_panne_puis_reprise(hass, hass_storage, server, freezer) -> None:
    freezer.move_to("2026-12-20T15:50:00+01:00")
    failed = async_capture_events(hass, "lodgify_heating_plan_failed")
    entry = await _setup(hass, hass_storage)
    issue = f"heating_plan_failed_{entry.entry_id}_10"
    server.down = True
    for minute in (1, 7, 13):
        await _go(hass, freezer, f"2026-12-20T16:{minute:02}:00")
    assert hass.states.get("binary_sensor.lodgify_connexion_netatmo").state == "off"
    assert ir.async_get(hass).async_get_issue(DOMAIN, issue)
    assert len(failed) == 1
    # Lodgify continue de fonctionner
    assert hass.states.get("sensor.gite_du_lac_cycle_de_sejour").state == "occupe"

    server.down = False
    await _go(hass, freezer, "2026-12-20T16:20:00")
    assert server.selected == "ho"
    assert ir.async_get(hass).async_get_issue(DOMAIN, issue) is None


async def test_bascule_non_confirmee(hass, hass_storage, server, freezer) -> None:
    """Netatmo répond « ok » mais ne change rien : ce n'est pas un succès."""
    freezer.move_to("2026-12-21T09:00:00+01:00")
    server.ignore_switch = True
    entry = await _setup(hass, hass_storage)
    assert hass.states.get(SELECT).attributes["pending"] is True
    assert hass.data[DOMAIN][entry.entry_id].netatmo.failures == {"10": 1}


async def test_planning_supprime(hass, hass_storage, server, freezer) -> None:
    freezer.move_to("2026-12-21T09:00:00+01:00")
    del server.schedules["ho"]
    entry = await _setup(hass, hass_storage)
    assert server.switches == 0
    assert hass.data[DOMAIN][entry.entry_id].netatmo.failures == {"10": 1}


async def test_jetons_renouveles_et_enregistres(hass, hass_storage, server, freezer) -> None:
    freezer.move_to("2026-12-18T09:00:00+01:00")
    entry = await _setup(hass, hass_storage)
    key = f"{DOMAIN}.{entry.entry_id}.netatmo"
    assert hass_storage[key]["data"]["refresh_token"] == "r1"
    await _go(hass, freezer, "2026-12-18T13:00:00")
    assert hass_storage[key]["data"]["refresh_token"] == "r2"


async def test_autorisation_perdue(hass, hass_storage, server, freezer) -> None:
    freezer.move_to("2026-12-18T09:00:00+01:00")
    server.refresh = "autre"
    entry = await _setup(hass, hass_storage)
    assert ir.async_get(hass).async_get_issue(DOMAIN, f"netatmo_auth_{entry.entry_id}_")
    assert hass.states.get(SELECT).state == "unavailable"
    assert not hass.config_entries.flow.async_progress()  # la clé Lodgify n'est pas en cause


async def test_demande_provisoire_ignoree(hass, hass_storage, server, freezer, bookings) -> None:
    freezer.move_to("2026-12-21T09:00:00+01:00")
    bookings[0]["status"] = "Tentative"
    await _setup(hass, hass_storage)
    assert server.selected == "hv"


async def _menu(hass, entry, *steps):
    result = await hass.config_entries.options.async_init(entry.entry_id)
    for step in steps:
        result = await hass.config_entries.options.async_configure(
            result["flow_id"], {"next_step_id": step}
        )
    return result


async def test_parcours_de_connexion(hass, hass_storage, server, freezer) -> None:
    freezer.move_to("2026-12-21T09:00:00+01:00")
    entry = await _setup(hass, hass_storage, linked=False)
    assert hass.states.get(SELECT) is None
    configure = hass.config_entries.options.async_configure

    result = await _menu(hass, entry, "netatmo")
    assert result["step_id"] == "netatmo_link"
    flow = result["flow_id"]
    result = await configure(flow, {"client_id": " id ", "client_secret": "secret-app"})
    assert result["step_id"] == "netatmo_code"
    query = parse_qs(urlsplit(result["description_placeholders"]["url"]).query)
    assert "read_ntg" in query["scope"][0] and "write_ntg" in query["scope"][0]

    result = await configure(flow, {"code": "mauvais"})
    assert result["errors"] == {"base": "netatmo_code"}
    result = await configure(
        flow, {"code": f"http://localhost/?state={query['state'][0]}&code=bon-code"}
    )
    # Un seul logement, un seul domicile chauffé : le choix est sauté
    assert result["step_id"] == "netatmo_plan"
    assert result["description_placeholders"]["home"] == "Chez nous"
    options = result["data_schema"].schema["winter_occupied"].config["options"]
    assert [o["label"] for o in options] == list(server.schedules.values())

    plan = {k: v for k, v in RULES.items() if k != "home_id"}
    result = await configure(flow, {**plan, "summer_start": "31/02"})
    assert result["errors"] == {"summer_start": "invalid_date"}
    result = await configure(flow, plan)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    assert entry.options["netatmo_rules"] == {"10": RULES}
    assert server.selected == "ho"
    assert hass.states.get(SELECT).state == "Hiver occupé"

    from custom_components.lodgify.diagnostics import async_get_config_entry_diagnostics

    text = str(await async_get_config_entry_diagnostics(hass, entry))
    assert "secret-app" not in text and server.refresh not in text

    # Déconnexion : jetons, options et entités disparaissent
    result = await _menu(hass, entry, "netatmo", "netatmo_unlink")
    await configure(result["flow_id"], {})
    await hass.async_block_till_done()
    assert f"{DOMAIN}.{entry.entry_id}.netatmo" not in hass_storage
    assert "netatmo_rules" not in entry.options
    assert hass.states.get(SELECT) is None


async def test_modifier_les_plannings(hass, hass_storage, server, freezer) -> None:
    """Un planning créé après coup est proposé sans se reconnecter."""
    freezer.move_to("2026-12-18T09:00:00+01:00")
    entry = await _setup(hass, hass_storage)
    server.schedules["neuf"] = "Grand froid"
    result = await _menu(hass, entry, "netatmo", "netatmo_home")
    assert result["step_id"] == "netatmo_plan"
    plan = {k: v for k, v in RULES.items() if k != "home_id"} | {"winter_vacant": "neuf"}
    await hass.config_entries.options.async_configure(result["flow_id"], plan)
    await hass.async_block_till_done()
    assert server.selected == "neuf"


async def test_suppression_efface_les_secrets(hass, hass_storage, server, freezer) -> None:
    freezer.move_to("2026-12-18T09:00:00+01:00")
    entry = await _setup(hass, hass_storage)
    await hass.config_entries.async_remove(entry.entry_id)
    await hass.async_block_till_done()
    assert f"{DOMAIN}.{entry.entry_id}.netatmo" not in hass_storage


def test_extraction_du_code() -> None:
    assert extract_code("http://localhost/?state=s&code=abc%7Cd", "s") == "abc|d"
    assert extract_code(" abc ", "s") == "abc"
    for bad in ("", "http://localhost/?error=access_denied", "http://localhost/?state=z&code=a"):
        with pytest.raises(ValueError):
            extract_code(bad, "s")


THERMOSTAT = "climate.gite_du_lac_thermostat"
HOURS = "number.gite_du_lac_duree_de_la_consigne_manuelle"


async def _set(hass, temperature) -> None:
    await hass.services.async_call(
        "climate",
        "set_temperature",
        {"entity_id": THERMOSTAT, "temperature": temperature},
        blocking=True,
    )


async def test_consigne_manuelle(hass, hass_storage, server, freezer) -> None:
    freezer.move_to("2026-12-18T09:00:00+01:00")
    entry = await _setup(hass, hass_storage)
    start = int(dt_util.utcnow().timestamp())
    state = hass.states.get(THERMOSTAT)
    assert (state.state, state.attributes["temperature"]) == ("auto", 20)
    assert state.attributes["hvac_action"] == "heating"

    # Durée par défaut : celle de l'app Netatmo (2 h ici)
    await _set(hass, 21.5)
    assert server.setpoints[-1] == {
        "home_id": "h1",
        "room_id": "salon",
        "mode": "manual",
        "temp": "21.5",
        "endtime": str(start + 2 * 3600),
    }
    state = hass.states.get(THERMOSTAT)
    assert (state.state, state.attributes["temperature"]) == ("heat", 21.5)
    assert dt_util.parse_datetime(state.attributes["manual_until"]).timestamp() == start + 7200

    # Durée choisie dans HA
    await hass.services.async_call(
        "number", "set_value", {"entity_id": HOURS, "value": 5}, blocking=True
    )
    await _set(hass, 22)
    assert server.setpoints[-1]["endtime"] == str(start + 5 * 3600)
    assert hass.data[DOMAIN][entry.entry_id].netatmo.hours_for("10") == 5

    # Fin gérée par Netatmo : HA constate, sans rien envoyer
    sent = len(server.setpoints)
    server.room = {"therm_setpoint_mode": "home", "therm_setpoint_temperature": 20}
    await _go(hass, freezer, "2026-12-18T14:06:00")
    state = hass.states.get(THERMOSTAT)
    assert (state.state, state.attributes["manual_until"]) == ("auto", None)
    assert len(server.setpoints) == sent


async def test_retour_anticipe(hass, hass_storage, server, freezer) -> None:
    freezer.move_to("2026-12-18T09:00:00+01:00")
    await _setup(hass, hass_storage)
    await _set(hass, 22)
    await hass.services.async_call(
        "climate", "set_hvac_mode", {"entity_id": THERMOSTAT, "hvac_mode": "auto"}, blocking=True
    )
    assert server.setpoints[-1] == {"home_id": "h1", "room_id": "salon", "mode": "home"}
    assert hass.states.get(THERMOSTAT).state == "auto"


async def test_consigne_refusee(hass, hass_storage, server, freezer) -> None:
    from homeassistant.exceptions import HomeAssistantError

    freezer.move_to("2026-12-18T09:00:00+01:00")
    await _setup(hass, hass_storage)
    server.down = True
    with pytest.raises(HomeAssistantError):
        await _set(hass, 22)
    assert hass.states.get(THERMOSTAT).attributes["temperature"] == 20


CAP = "number.gite_du_lac_plafond_de_la_consigne_manuelle"


async def _cap(hass, value) -> None:
    await hass.services.async_call(
        "number", "set_value", {"entity_id": CAP, "value": value}, blocking=True
    )


def _manual(temperature, end=None, mode="manual") -> dict:
    return {
        "therm_setpoint_mode": mode,
        "therm_setpoint_temperature": temperature,
        "therm_setpoint_end_time": end,
    }


async def test_plafond(hass, hass_storage, server, freezer) -> None:
    freezer.move_to("2026-12-18T09:00:00+01:00")
    events = async_capture_events(hass, "lodgify_setpoint_capped")
    await _setup(hass, hass_storage)
    end = int(dt_util.utcnow().timestamp()) + 7200

    # Par défaut : aucun plafond
    assert hass.states.get(CAP).state == "30.0"
    assert hass.states.get(THERMOSTAT).attributes["max_temp"] == 25
    server.room = _manual(28, end)
    await _go(hass, freezer, "2026-12-18T09:06:00")
    assert server.setpoints == []

    # Réglage du plafond : la consigne en cours est corrigée, même heure de fin
    await _cap(hass, 22)
    assert server.setpoints[-1]["temp"] == "22.0"
    assert server.setpoints[-1]["endtime"] == str(end)
    assert events[-1].data["requested"] == 28 and events[-1].data["applied"] == 22
    state = hass.states.get(THERMOSTAT)
    assert (state.attributes["temperature"], state.attributes["max_temp"]) == (22, 22)

    # Au plafond ou en dessous : rien à envoyer
    await _go(hass, freezer, "2026-12-18T09:12:00")
    assert len(server.setpoints) == 1

    # Le voyageur remonte la consigne
    server.room = _manual(26, end)
    await _go(hass, freezer, "2026-12-18T09:18:00")
    assert server.room["therm_setpoint_temperature"] == 22
    assert len(server.setpoints) == len(events) == 2


async def test_plafond_ignore_le_planning(hass, hass_storage, server, freezer) -> None:
    freezer.move_to("2026-12-18T09:00:00+01:00")
    await _setup(hass, hass_storage)
    server.room = {"therm_setpoint_mode": "home", "therm_setpoint_temperature": 23}
    await _cap(hass, 20)
    assert server.setpoints == []
    # Passage en manuel depuis un planning plus chaud : plafonné aussi
    await hass.services.async_call(
        "climate", "set_hvac_mode", {"entity_id": THERMOSTAT, "hvac_mode": "heat"}, blocking=True
    )
    assert server.setpoints[-1]["temp"] == "20.0"


async def test_plafond_mode_max_sans_fin(hass, hass_storage, server, freezer) -> None:
    freezer.move_to("2026-12-18T09:00:00+01:00")
    await _setup(hass, hass_storage)
    server.room = _manual(None, mode="max")
    await _cap(hass, 22)
    assert server.setpoints[-1]["mode"] == "manual"
    assert server.setpoints[-1]["endtime"] == str(int(dt_util.utcnow().timestamp()) + 7200)


async def test_plafond_nouvel_essai(hass, hass_storage, server, freezer) -> None:
    """Correction refusée : le reste fonctionne et l'essai suivant réussit."""
    from custom_components.lodgify.netatmo import NetatmoError

    freezer.move_to("2026-12-18T09:00:00+01:00")
    entry = await _setup(hass, hass_storage)
    server.room = _manual(27, int(dt_util.utcnow().timestamp()) + 7200)
    client = hass.data[DOMAIN][entry.entry_id].netatmo.client
    with patch.object(client, "async_set_setpoint", AsyncMock(side_effect=NetatmoError("x"))):
        await _cap(hass, 22)
    assert hass.states.get(THERMOSTAT).attributes["temperature"] == 27
    await _go(hass, freezer, "2026-12-18T09:06:00")
    assert hass.states.get(THERMOSTAT).attributes["temperature"] == 22


async def test_plafond_conserve_au_redemarrage(hass, hass_storage, server, freezer) -> None:
    freezer.move_to("2026-12-18T09:00:00+01:00")
    entry = await _setup(hass, hass_storage)
    await _cap(hass, 21.5)
    # Même si Netatmo est en panne au moment de l'arrêt
    server.down = True
    await _go(hass, freezer, "2026-12-18T09:06:00")
    assert hass.states.get(CAP).state == "unavailable"
    server.down = False
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert hass.states.get(CAP).state == "21.5"


async def test_ancien_thermostat(hass, hass_storage, server, freezer) -> None:
    """Thermostat Intelligent : setstate refusé, repli sur setroomthermpoint."""
    freezer.move_to("2026-12-18T09:00:00+01:00")
    server.legacy = True
    await _setup(hass, hass_storage)
    await _set(hass, 21)
    assert server.setpoints[-1]["mode"] == "manual"
    assert server.calls.count("/api/setstate") == 1
    assert hass.states.get(THERMOSTAT).attributes["temperature"] == 21


async def test_gamme_original_utilise_setstate(hass, hass_storage, server, freezer) -> None:
    freezer.move_to("2026-12-18T09:00:00+01:00")
    await _setup(hass, hass_storage)
    await _set(hass, 21)
    assert "/api/setroomthermpoint" not in server.calls

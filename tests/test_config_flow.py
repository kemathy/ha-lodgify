"""Tests du config flow Lodgify."""

from __future__ import annotations

from unittest.mock import AsyncMock, patch

from homeassistant import config_entries
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.lodgify.api import LodgifyApiError, LodgifyAuthError
from custom_components.lodgify.const import CONF_API_KEY, DOMAIN


async def test_user_flow_success(hass: HomeAssistant) -> None:
    """Saisie d'une clé valide."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    assert result["type"] is FlowResultType.FORM

    with patch(
        "custom_components.lodgify.api.LodgifyClient.async_validate",
        AsyncMock(return_value=[{"id": 10, "name": "Gîte du Lac"}]),
    ), patch(
        "custom_components.lodgify.async_setup_entry", AsyncMock(return_value=True)
    ):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {CONF_API_KEY: "cle-secrete-123456"}
        )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Lodgify – Gîte du Lac"
    assert result["data"] == {CONF_API_KEY: "cle-secrete-123456"}


async def test_user_flow_invalid_auth(hass: HomeAssistant) -> None:
    """Clé refusée."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    with patch(
        "custom_components.lodgify.api.LodgifyClient.async_validate",
        AsyncMock(side_effect=LodgifyAuthError("nope")),
    ):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {CONF_API_KEY: "mauvaise"}
        )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "invalid_auth"}


async def test_user_flow_cannot_connect(hass: HomeAssistant) -> None:
    """API injoignable."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    with patch(
        "custom_components.lodgify.api.LodgifyClient.async_validate",
        AsyncMock(side_effect=LodgifyApiError("boom")),
    ):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {CONF_API_KEY: "x"}
        )
    assert result["errors"] == {"base": "cannot_connect"}


async def test_options_flow(hass: HomeAssistant) -> None:
    """Modification des options."""
    entry = MockConfigEntry(domain=DOMAIN, data={CONF_API_KEY: "abc"}, title="Lodgify")
    entry.add_to_hass(hass)
    with patch(
        "custom_components.lodgify.async_setup_entry", AsyncMock(return_value=True)
    ):
        await hass.config_entries.async_setup(entry.entry_id)

        # Menu → Général
        result = await hass.config_entries.options.async_init(entry.entry_id)
        assert result["type"] is FlowResultType.MENU
        result = await hass.config_entries.options.async_configure(
            result["flow_id"], {"next_step_id": "general"}
        )
        result = await hass.config_entries.options.async_configure(
            result["flow_id"],
            {
                "scan_interval_minutes": 10,
                "days_ahead": 60,
                "days_back": 3,
                "include_tentative": True,
            },
        )
        assert result["type"] is FlowResultType.CREATE_ENTRY
        assert entry.options["days_ahead"] == 60
        assert entry.options["include_tentative"] is True

        # Menu → Planification
        result = await hass.config_entries.options.async_init(entry.entry_id)
        result = await hass.config_entries.options.async_configure(
            result["flow_id"], {"next_step_id": "schedule"}
        )
        result = await hass.config_entries.options.async_configure(
            result["flow_id"],
            {
                "checkout_time": "11:00:00",
                "checkin_time": "15:00:00",
                "delay_after_checkout_minutes": 30,
                "cleaning_duration_minutes": 120,
                "margin_before_checkin_minutes": 45,
                "work_start": "08:00:00",
                "work_end": "18:00:00",
                "workdays": ["mon", "tue", "wed", "thu", "fri", "sat"],
                "defer_if_no_arrival_within_days": 3,
            },
        )

    assert result["type"] is FlowResultType.CREATE_ENTRY
    # les réglages généraux précédents sont conservés
    assert entry.options["days_ahead"] == 60
    assert entry.options["delay_after_checkout_minutes"] == 30
    assert entry.options["workdays"] == ["mon", "tue", "wed", "thu", "fri", "sat"]


async def test_options_flow_stay(hass: HomeAssistant) -> None:
    """Le formulaire du cycle de séjour se valide et enregistre les options."""
    entry = MockConfigEntry(domain=DOMAIN, data={CONF_API_KEY: "abc"}, title="Lodgify")
    entry.add_to_hass(hass)
    with patch(
        "custom_components.lodgify.async_setup_entry", AsyncMock(return_value=True)
    ):
        await hass.config_entries.async_setup(entry.entry_id)

        result = await hass.config_entries.options.async_init(entry.entry_id)
        assert result["type"] is FlowResultType.MENU
        assert "stay" in result["menu_options"]

        result = await hass.config_entries.options.async_configure(
            result["flow_id"], {"next_step_id": "stay"}
        )
        assert result["type"] is FlowResultType.FORM
        result = await hass.config_entries.options.async_configure(
            result["flow_id"],
            {
                "preheat_hours": 8,
                "preheat_adaptive": True,
                "preheat_outdoor_entity": "sensor.temperature_exterieure",
                "preheat_reference_temp": 14,
                "preheat_hours_per_degree": 0.75,
                "preheat_hours_min": 2,
                "preheat_hours_max": 20,
                "climate_control": True,
                "climate_entity": "climate.gite",
                "temp_comfort": 21,
                "temp_cleaning": 18,
                "temp_vacant": 11,
                "access_code_lead_days": 3,
            },
        )

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert entry.options["preheat_hours"] == 8
    assert entry.options["preheat_adaptive"] is True
    assert entry.options["climate_entity"] == "climate.gite"
    assert entry.options["temp_vacant"] == 11


async def test_stay_rules_resolution(hass: HomeAssistant) -> None:
    """Les surcharges par logement héritent bien des réglages globaux."""
    from custom_components.lodgify.coordinator import LodgifyCoordinator

    entry = MockConfigEntry(
        domain=DOMAIN,
        data={CONF_API_KEY: "abc"},
        options={
            "preheat_hours": 6,
            "temp_comfort": 21,
            "stay_rules": {"10": {"preheat_hours": 12}},
        },
        title="Lodgify",
    )
    entry.add_to_hass(hass)
    coordinator = LodgifyCoordinator(hass, entry)

    assert coordinator.stay_rules_for("11").preheat_hours == 6
    assert coordinator.stay_rules_for("10").preheat_hours == 12
    assert coordinator.stay_rules_for("10").temp_comfort == 21  # hérité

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

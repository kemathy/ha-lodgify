"""Config flow de l'intégration Lodgify."""

from __future__ import annotations

import logging
import secrets
from typing import Any

import voluptuous as vol
from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlow,
)
from homeassistant.core import callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    BooleanSelector,
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    EntitySelector,
    EntitySelectorConfig,
    SelectSelectorMode,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
    TimeSelector,
)
from homeassistant.util import dt as dt_util

from .api import LodgifyApiError, LodgifyAuthError, LodgifyClient
from .const import (
    CONF_ACCESS_CODE_LEAD_DAYS,
    CONF_API_KEY,
    CONF_CHECKIN_TIME,
    CONF_CHECKOUT_TIME,
    CONF_CLEANING_DURATION,
    CONF_DAYS_AHEAD,
    CONF_DAYS_BACK,
    CONF_DEFER_DAYS,
    CONF_DELAY_AFTER_CHECKOUT,
    CONF_CLIMATE_CONTROL,
    CONF_CLIMATE_ENTITY,
    CONF_INCLUDE_TENTATIVE,
    CONF_INHERIT,
    CONF_MARGIN_BEFORE_CHECKIN,
    CONF_PREHEAT_ADAPTIVE,
    CONF_PREHEAT_HOURS,
    CONF_PREHEAT_HOURS_MAX,
    CONF_PREHEAT_HOURS_MIN,
    CONF_PREHEAT_HOURS_PER_DEGREE,
    CONF_PREHEAT_OUTDOOR_ENTITY,
    CONF_PREHEAT_REFERENCE_TEMP,
    CONF_PROPERTY_ID,
    CONF_PROPERTY_RULES,
    CONF_SCAN_INTERVAL_MINUTES,
    CONF_STAY_RULES,
    CONF_TEMP_CLEANING,
    CONF_TEMP_COMFORT,
    CONF_TEMP_VACANT,
    CONF_WORKDAYS,
    CONF_WORK_END,
    CONF_WORK_START,
    DEFAULT_ACCESS_CODE_LEAD_DAYS,
    DEFAULT_CHECKIN_TIME,
    DEFAULT_CLIMATE_CONTROL,
    DEFAULT_CHECKOUT_TIME,
    DEFAULT_CLEANING_DURATION,
    DEFAULT_DAYS_AHEAD,
    DEFAULT_DAYS_BACK,
    DEFAULT_DEFER_DAYS,
    DEFAULT_DELAY_AFTER_CHECKOUT,
    DEFAULT_INCLUDE_TENTATIVE,
    DEFAULT_MARGIN_BEFORE_CHECKIN,
    DEFAULT_PREHEAT_ADAPTIVE,
    DEFAULT_PREHEAT_HOURS,
    DEFAULT_PREHEAT_HOURS_MAX,
    DEFAULT_PREHEAT_HOURS_MIN,
    DEFAULT_PREHEAT_HOURS_PER_DEGREE,
    DEFAULT_PREHEAT_REFERENCE_TEMP,
    DEFAULT_SCAN_INTERVAL_MINUTES,
    DEFAULT_TEMP_CLEANING,
    DEFAULT_TEMP_COMFORT,
    DEFAULT_TEMP_VACANT,
    DEFAULT_WORKDAYS,
    DEFAULT_WORK_END,
    DEFAULT_WORK_START,
    DOMAIN,
    CONF_LAUNDRY_BATH_MATS,
    CONF_LAUNDRY_BEDS_DOUBLE,
    CONF_LAUNDRY_BEDS_SINGLE,
    CONF_LAUNDRY_ENABLED,
    CONF_LAUNDRY_NOTICE_DAYS,
    CONF_LAUNDRY_PUBLIC_HOLIDAYS,
    CONF_LAUNDRY_RULES,
    CONF_LAUNDRY_SIGNATURE,
    CONF_LAUNDRY_WORKDAYS,
    DEFAULT_LAUNDRY_BATH_MATS,
    DEFAULT_LAUNDRY_BEDS_DOUBLE,
    DEFAULT_LAUNDRY_BEDS_SINGLE,
    DEFAULT_LAUNDRY_ENABLED,
    DEFAULT_LAUNDRY_NOTICE_DAYS,
    DEFAULT_LAUNDRY_PUBLIC_HOLIDAYS,
    DEFAULT_LAUNDRY_SIGNATURE,
    DEFAULT_LAUNDRY_WORKDAYS,
    CONF_ARRIVAL_TIME,
    CONF_CLIENT_ID,
    CONF_CLIENT_SECRET,
    CONF_DEPARTURE_TIME,
    CONF_HOME_ID,
    CONF_NETATMO_CODE,
    CONF_NETATMO_LINKED_AT,
    CONF_NETATMO_RULES,
    CONF_PLAN_ENABLED,
    CONF_SUMMER_OCCUPIED,
    CONF_SUMMER_START,
    CONF_SUMMER_VACANT,
    CONF_WINTER_OCCUPIED,
    CONF_WINTER_START,
    CONF_WINTER_VACANT,
    DEFAULT_SUMMER_START,
    DEFAULT_WINTER_START,
)
from .heating_plan import parse_day_month
from .netatmo import (
    REDIRECT_URI,
    NetatmoAuthError,
    NetatmoClient,
    NetatmoError,
    NetatmoHome,
    authorize_url,
    extract_code,
)
from .netatmo_manager import async_clear_issues, state_store, token_store
from .scheduling import WEEKDAY_KEYS

NETATMO_ENTITY_KEYS = (
    "heating_plan",
    "temperature",
    "setpoint",
    "boiler",
    "thermostat",
    "manual_hours",
    "max_manual_temperature",
)

WEEKDAY_LABELS = {
    "mon": "Lundi",
    "tue": "Mardi",
    "wed": "Mercredi",
    "thu": "Jeudi",
    "fri": "Vendredi",
    "sat": "Samedi",
    "sun": "Dimanche",
}


def _minutes(minimum: int, maximum: int, step: int = 5) -> NumberSelector:
    return NumberSelector(
        NumberSelectorConfig(
            min=minimum, max=maximum, step=step, mode=NumberSelectorMode.BOX
        )
    )


def _workdays_selector() -> SelectSelector:
    return SelectSelector(
        SelectSelectorConfig(
            options=[
                SelectOptionDict(value=key, label=WEEKDAY_LABELS[key])
                for key in WEEKDAY_KEYS
            ],
            multiple=True,
            mode=SelectSelectorMode.LIST,
        )
    )


def _schedule_schema(values: dict[str, Any], defaults: dict[str, Any]) -> dict:
    """Champs de planification communs aux réglages globaux et par logement."""

    def _default(key: str) -> Any:
        return values.get(key, defaults[key])

    return {
        vol.Optional(CONF_CHECKOUT_TIME, default=_default(CONF_CHECKOUT_TIME)): TimeSelector(),
        vol.Optional(CONF_CHECKIN_TIME, default=_default(CONF_CHECKIN_TIME)): TimeSelector(),
        vol.Optional(
            CONF_DELAY_AFTER_CHECKOUT, default=_default(CONF_DELAY_AFTER_CHECKOUT)
        ): _minutes(0, 1440, 15),
        vol.Optional(
            CONF_CLEANING_DURATION, default=_default(CONF_CLEANING_DURATION)
        ): _minutes(15, 600, 15),
        vol.Optional(
            CONF_MARGIN_BEFORE_CHECKIN, default=_default(CONF_MARGIN_BEFORE_CHECKIN)
        ): _minutes(0, 480, 15),
        vol.Optional(CONF_WORK_START, default=_default(CONF_WORK_START)): TimeSelector(),
        vol.Optional(CONF_WORK_END, default=_default(CONF_WORK_END)): TimeSelector(),
        vol.Optional(CONF_WORKDAYS, default=_default(CONF_WORKDAYS)): _workdays_selector(),
        vol.Optional(CONF_DEFER_DAYS, default=_default(CONF_DEFER_DAYS)): NumberSelector(
            NumberSelectorConfig(min=0, max=30, step=1, mode=NumberSelectorMode.BOX)
        ),
    }


def _stay_schema(values: dict[str, Any], defaults: dict[str, Any]) -> dict:
    """Champs du cycle de séjour : préchauffage, consignes, code d'accès."""

    def _default(key: str) -> Any:
        return values.get(key, defaults[key])

    def _entity(key: str, domain: str, device_class: str | None = None):
        current = values.get(key) or defaults.get(key)
        config = EntitySelectorConfig(domain=domain)
        if device_class:
            config = EntitySelectorConfig(domain=domain, device_class=device_class)
        marker = (
            vol.Optional(key, description={"suggested_value": current})
            if current
            else vol.Optional(key)
        )
        return marker, EntitySelector(config)

    outdoor_key, outdoor_sel = _entity(
        CONF_PREHEAT_OUTDOOR_ENTITY, "sensor", "temperature"
    )
    climate_key, climate_sel = _entity(CONF_CLIMATE_ENTITY, "climate")

    return {
        vol.Optional(
            CONF_PREHEAT_HOURS, default=_default(CONF_PREHEAT_HOURS)
        ): NumberSelector(
            NumberSelectorConfig(min=0, max=72, step=0.5, mode=NumberSelectorMode.BOX)
        ),
        vol.Optional(
            CONF_PREHEAT_ADAPTIVE, default=_default(CONF_PREHEAT_ADAPTIVE)
        ): BooleanSelector(),
        outdoor_key: outdoor_sel,
        vol.Optional(
            CONF_PREHEAT_REFERENCE_TEMP, default=_default(CONF_PREHEAT_REFERENCE_TEMP)
        ): NumberSelector(
            NumberSelectorConfig(min=-10, max=30, step=0.5, mode=NumberSelectorMode.BOX)
        ),
        vol.Optional(
            CONF_PREHEAT_HOURS_PER_DEGREE,
            default=_default(CONF_PREHEAT_HOURS_PER_DEGREE),
        ): NumberSelector(
            NumberSelectorConfig(min=0, max=4, step=0.1, mode=NumberSelectorMode.BOX)
        ),
        vol.Optional(
            CONF_PREHEAT_HOURS_MIN, default=_default(CONF_PREHEAT_HOURS_MIN)
        ): NumberSelector(
            NumberSelectorConfig(min=0, max=48, step=0.5, mode=NumberSelectorMode.BOX)
        ),
        vol.Optional(
            CONF_PREHEAT_HOURS_MAX, default=_default(CONF_PREHEAT_HOURS_MAX)
        ): NumberSelector(
            NumberSelectorConfig(min=1, max=96, step=0.5, mode=NumberSelectorMode.BOX)
        ),
        vol.Optional(
            CONF_CLIMATE_CONTROL, default=_default(CONF_CLIMATE_CONTROL)
        ): BooleanSelector(),
        climate_key: climate_sel,
        vol.Optional(
            CONF_TEMP_COMFORT, default=_default(CONF_TEMP_COMFORT)
        ): NumberSelector(
            NumberSelectorConfig(min=5, max=30, step=0.5, mode=NumberSelectorMode.BOX)
        ),
        vol.Optional(
            CONF_TEMP_CLEANING, default=_default(CONF_TEMP_CLEANING)
        ): NumberSelector(
            NumberSelectorConfig(min=5, max=30, step=0.5, mode=NumberSelectorMode.BOX)
        ),
        vol.Optional(
            CONF_TEMP_VACANT, default=_default(CONF_TEMP_VACANT)
        ): NumberSelector(
            NumberSelectorConfig(min=0, max=25, step=0.5, mode=NumberSelectorMode.BOX)
        ),
        vol.Optional(
            CONF_ACCESS_CODE_LEAD_DAYS, default=_default(CONF_ACCESS_CODE_LEAD_DAYS)
        ): NumberSelector(
            NumberSelectorConfig(min=0, max=60, step=1, mode=NumberSelectorMode.BOX)
        ),
    }


STAY_DEFAULTS = {
    CONF_PREHEAT_HOURS: DEFAULT_PREHEAT_HOURS,
    CONF_PREHEAT_ADAPTIVE: DEFAULT_PREHEAT_ADAPTIVE,
    CONF_PREHEAT_OUTDOOR_ENTITY: None,
    CONF_PREHEAT_REFERENCE_TEMP: DEFAULT_PREHEAT_REFERENCE_TEMP,
    CONF_PREHEAT_HOURS_PER_DEGREE: DEFAULT_PREHEAT_HOURS_PER_DEGREE,
    CONF_PREHEAT_HOURS_MIN: DEFAULT_PREHEAT_HOURS_MIN,
    CONF_PREHEAT_HOURS_MAX: DEFAULT_PREHEAT_HOURS_MAX,
    CONF_CLIMATE_CONTROL: DEFAULT_CLIMATE_CONTROL,
    CONF_CLIMATE_ENTITY: None,
    CONF_TEMP_COMFORT: DEFAULT_TEMP_COMFORT,
    CONF_TEMP_CLEANING: DEFAULT_TEMP_CLEANING,
    CONF_TEMP_VACANT: DEFAULT_TEMP_VACANT,
    CONF_ACCESS_CODE_LEAD_DAYS: DEFAULT_ACCESS_CODE_LEAD_DAYS,
}


def _count(maximum: int, minimum: int = 0) -> NumberSelector:
    return NumberSelector(
        NumberSelectorConfig(min=minimum, max=maximum, step=1, mode=NumberSelectorMode.BOX)
    )


def _laundry_schema(values: dict[str, Any], defaults: dict[str, Any]) -> dict:
    """Champs du linge communs aux réglages globaux et par logement."""

    def _default(key: str) -> Any:
        return values.get(key, defaults.get(key))

    return {
        vol.Optional(CONF_LAUNDRY_ENABLED, default=_default(CONF_LAUNDRY_ENABLED)): BooleanSelector(),
        vol.Optional(
            CONF_LAUNDRY_WORKDAYS, default=_default(CONF_LAUNDRY_WORKDAYS)
        ): _workdays_selector(),
        vol.Optional(
            CONF_LAUNDRY_PUBLIC_HOLIDAYS, default=_default(CONF_LAUNDRY_PUBLIC_HOLIDAYS)
        ): BooleanSelector(),
        vol.Optional(
            CONF_LAUNDRY_NOTICE_DAYS, default=_default(CONF_LAUNDRY_NOTICE_DAYS)
        ): _count(10),
        vol.Optional(
            CONF_LAUNDRY_BEDS_DOUBLE, default=_default(CONF_LAUNDRY_BEDS_DOUBLE)
        ): _count(20),
        vol.Optional(
            CONF_LAUNDRY_BEDS_SINGLE, default=_default(CONF_LAUNDRY_BEDS_SINGLE)
        ): _count(20),
        vol.Optional(
            CONF_LAUNDRY_BATH_MATS, default=_default(CONF_LAUNDRY_BATH_MATS)
        ): _count(10),
        vol.Optional(
            CONF_LAUNDRY_SIGNATURE, default=_default(CONF_LAUNDRY_SIGNATURE) or ""
        ): TextSelector(),
    }


LAUNDRY_DEFAULTS = {
    CONF_LAUNDRY_ENABLED: DEFAULT_LAUNDRY_ENABLED,
    CONF_LAUNDRY_WORKDAYS: DEFAULT_LAUNDRY_WORKDAYS,
    CONF_LAUNDRY_PUBLIC_HOLIDAYS: DEFAULT_LAUNDRY_PUBLIC_HOLIDAYS,
    CONF_LAUNDRY_NOTICE_DAYS: DEFAULT_LAUNDRY_NOTICE_DAYS,
    CONF_LAUNDRY_BEDS_DOUBLE: DEFAULT_LAUNDRY_BEDS_DOUBLE,
    CONF_LAUNDRY_BEDS_SINGLE: DEFAULT_LAUNDRY_BEDS_SINGLE,
    CONF_LAUNDRY_BATH_MATS: DEFAULT_LAUNDRY_BATH_MATS,
    CONF_LAUNDRY_SIGNATURE: DEFAULT_LAUNDRY_SIGNATURE,
}

SCHEDULE_DEFAULTS = {
    CONF_CHECKOUT_TIME: DEFAULT_CHECKOUT_TIME,
    CONF_CHECKIN_TIME: DEFAULT_CHECKIN_TIME,
    CONF_DELAY_AFTER_CHECKOUT: DEFAULT_DELAY_AFTER_CHECKOUT,
    CONF_CLEANING_DURATION: DEFAULT_CLEANING_DURATION,
    CONF_MARGIN_BEFORE_CHECKIN: DEFAULT_MARGIN_BEFORE_CHECKIN,
    CONF_WORK_START: DEFAULT_WORK_START,
    CONF_WORK_END: DEFAULT_WORK_END,
    CONF_WORKDAYS: DEFAULT_WORKDAYS,
    CONF_DEFER_DAYS: DEFAULT_DEFER_DAYS,
}

_LOGGER = logging.getLogger(__name__)

STEP_USER_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_API_KEY): TextSelector(
            TextSelectorConfig(type=TextSelectorType.PASSWORD)
        )
    }
)


class LodgifyConfigFlow(ConfigFlow, domain=DOMAIN):
    """Ajout d'un compte Lodgify."""

    VERSION = 1

    def __init__(self) -> None:
        self._reauth_entry: ConfigEntry | None = None

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            api_key = user_input[CONF_API_KEY].strip()
            client = LodgifyClient(async_get_clientsession(self.hass), api_key)
            try:
                properties = await client.async_validate()
            except LodgifyAuthError:
                errors["base"] = "invalid_auth"
            except LodgifyApiError:
                errors["base"] = "cannot_connect"
            except Exception:  # noqa: BLE001
                _LOGGER.exception("Erreur inattendue lors de la validation Lodgify")
                errors["base"] = "unknown"
            else:
                await self.async_set_unique_id(f"lodgify_{api_key[-8:]}")
                if self._reauth_entry:
                    self.hass.config_entries.async_update_entry(
                        self._reauth_entry, data={CONF_API_KEY: api_key}
                    )
                    await self.hass.config_entries.async_reload(
                        self._reauth_entry.entry_id
                    )
                    return self.async_abort(reason="reauth_successful")
                self._abort_if_unique_id_configured()
                title = "Lodgify"
                if len(properties) == 1:
                    name = properties[0].get("name") or properties[0].get("Name")
                    if name:
                        title = f"Lodgify – {name}"
                return self.async_create_entry(title=title, data={CONF_API_KEY: api_key})

        return self.async_show_form(
            step_id="user", data_schema=STEP_USER_SCHEMA, errors=errors
        )

    async def async_step_reauth(
        self, entry_data: dict[str, Any]
    ) -> ConfigFlowResult:
        self._reauth_entry = self.hass.config_entries.async_get_entry(
            self.context["entry_id"]
        )
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        if user_input is None:
            return self.async_show_form(
                step_id="reauth_confirm", data_schema=STEP_USER_SCHEMA
            )
        return await self.async_step_user(user_input)

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> LodgifyOptionsFlow:
        return LodgifyOptionsFlow()


class LodgifyOptionsFlow(OptionsFlow):
    """Options de l'intégration : général, planification, réglages par logement."""

    def __init__(self) -> None:
        self._options: dict[str, Any] = {}
        self._property_id: str | None = None
        # Connexion Netatmo en cours : enregistrée seulement à la fin.
        self._netatmo_tokens: dict[str, Any] = {}
        self._netatmo_state = ""
        self._netatmo_linked = False
        self._netatmo_homes: dict[str, NetatmoHome] = {}
        self._home_id: str | None = None

    # -- Menu ---------------------------------------------------------------

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        self._options = dict(self.config_entry.options)
        menu = ["general", "schedule", "stay", "laundry"]
        if self._properties():
            menu.append("netatmo")
            menu.append("property")
        return self.async_show_menu(step_id="init", menu_options=menu)

    def _properties(self) -> dict[str, str]:
        """Logements connus (id → nom)."""
        coordinator = self.hass.data.get(DOMAIN, {}).get(self.config_entry.entry_id)
        if coordinator is None or coordinator.data is None:
            return {}
        return {pid: prop["name"] for pid, prop in coordinator.data.properties.items()}

    # -- Général ------------------------------------------------------------

    async def async_step_general(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        if user_input is not None:
            self._options.update(user_input)
            return self.async_create_entry(title="", data=self._options)

        options = self._options
        schema = vol.Schema(
            {
                vol.Optional(
                    CONF_SCAN_INTERVAL_MINUTES,
                    default=options.get(
                        CONF_SCAN_INTERVAL_MINUTES, DEFAULT_SCAN_INTERVAL_MINUTES
                    ),
                ): _minutes(5, 240, 1),
                vol.Optional(
                    CONF_DAYS_AHEAD,
                    default=options.get(CONF_DAYS_AHEAD, DEFAULT_DAYS_AHEAD),
                ): NumberSelector(
                    NumberSelectorConfig(
                        min=7, max=730, step=1, mode=NumberSelectorMode.BOX
                    )
                ),
                vol.Optional(
                    CONF_DAYS_BACK,
                    default=options.get(CONF_DAYS_BACK, DEFAULT_DAYS_BACK),
                ): NumberSelector(
                    NumberSelectorConfig(
                        min=0, max=14, step=1, mode=NumberSelectorMode.BOX
                    )
                ),
                vol.Optional(
                    CONF_INCLUDE_TENTATIVE,
                    default=options.get(
                        CONF_INCLUDE_TENTATIVE, DEFAULT_INCLUDE_TENTATIVE
                    ),
                ): BooleanSelector(),
            }
        )
        return self.async_show_form(step_id="general", data_schema=schema)

    # -- Planification globale ---------------------------------------------

    async def async_step_schedule(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        if user_input is not None:
            self._options.update(user_input)
            return self.async_create_entry(title="", data=self._options)

        schema = vol.Schema(_schedule_schema(self._options, SCHEDULE_DEFAULTS))
        return self.async_show_form(step_id="schedule", data_schema=schema)

    # -- Cycle de séjour global ---------------------------------------------

    async def async_step_stay(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        if user_input is not None:
            self._options.update(user_input)
            return self.async_create_entry(title="", data=self._options)

        schema = vol.Schema(_stay_schema(self._options, STAY_DEFAULTS))
        return self.async_show_form(step_id="stay", data_schema=schema)

    # -- Linge global -------------------------------------------------------

    async def async_step_laundry(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        if user_input is not None:
            self._options.update(user_input)
            return self.async_create_entry(title="", data=self._options)

        schema = vol.Schema(_laundry_schema(self._options, LAUNDRY_DEFAULTS))
        return self.async_show_form(step_id="laundry", data_schema=schema)

    # -- Réglages par logement ---------------------------------------------

    async def async_step_property(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        properties = self._properties()
        if user_input is not None:
            self._property_id = str(user_input[CONF_PROPERTY_ID])
            return await self.async_step_property_menu()

        schema = vol.Schema(
            {
                vol.Required(CONF_PROPERTY_ID): SelectSelector(
                    SelectSelectorConfig(
                        options=[
                            SelectOptionDict(value=pid, label=name)
                            for pid, name in properties.items()
                        ],
                        mode=SelectSelectorMode.DROPDOWN,
                    )
                )
            }
        )
        return self.async_show_form(step_id="property", data_schema=schema)

    async def async_step_property_menu(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        # Home Assistant exige une méthode pour chaque step_id affiché, menus compris.
        return self.async_show_menu(
            step_id="property_menu",
            menu_options=["property_rules", "property_stay", "property_laundry"],
        )

    async def async_step_property_rules(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        assert self._property_id is not None
        rules: dict[str, Any] = dict(self._options.get(CONF_PROPERTY_RULES, {}))

        if user_input is not None:
            if user_input.pop(CONF_INHERIT, False):
                rules.pop(self._property_id, None)
            else:
                rules[self._property_id] = user_input
            self._options[CONF_PROPERTY_RULES] = rules
            return self.async_create_entry(title="", data=self._options)

        # Valeurs par défaut = réglages globaux courants
        globals_ = {
            key: self._options.get(key, default)
            for key, default in SCHEDULE_DEFAULTS.items()
        }
        current = rules.get(self._property_id, {})
        schema = vol.Schema(
            {
                vol.Optional(CONF_INHERIT, default=not current): BooleanSelector(),
                **_schedule_schema(current, globals_),
            }
        )
        return self.async_show_form(
            step_id="property_rules",
            data_schema=schema,
            description_placeholders={
                "property": self._properties().get(self._property_id, self._property_id)
            },
        )

    async def async_step_property_stay(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        assert self._property_id is not None
        rules: dict[str, Any] = dict(self._options.get(CONF_STAY_RULES, {}))

        if user_input is not None:
            if user_input.pop(CONF_INHERIT, False):
                rules.pop(self._property_id, None)
            else:
                rules[self._property_id] = user_input
            self._options[CONF_STAY_RULES] = rules
            return self.async_create_entry(title="", data=self._options)

        globals_ = {
            key: self._options.get(key, default)
            for key, default in STAY_DEFAULTS.items()
        }
        current = rules.get(self._property_id, {})
        schema = vol.Schema(
            {
                vol.Optional(CONF_INHERIT, default=not current): BooleanSelector(),
                **_stay_schema(current, globals_),
            }
        )
        return self.async_show_form(
            step_id="property_stay",
            data_schema=schema,
            description_placeholders={
                "property": self._properties().get(self._property_id, self._property_id)
            },
        )

    async def async_step_property_laundry(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        assert self._property_id is not None
        rules: dict[str, Any] = dict(self._options.get(CONF_LAUNDRY_RULES, {}))

        if user_input is not None:
            if user_input.pop(CONF_INHERIT, False):
                rules.pop(self._property_id, None)
            else:
                rules[self._property_id] = user_input
            self._options[CONF_LAUNDRY_RULES] = rules
            return self.async_create_entry(title="", data=self._options)

        globals_ = {
            key: self._options.get(key, default)
            for key, default in LAUNDRY_DEFAULTS.items()
        }
        current = rules.get(self._property_id, {})
        schema = vol.Schema(
            {
                vol.Optional(CONF_INHERIT, default=not current): BooleanSelector(),
                **_laundry_schema(current, globals_),
            }
        )
        return self.async_show_form(
            step_id="property_laundry",
            data_schema=schema,
            description_placeholders={
                "property": self._properties().get(self._property_id, self._property_id)
            },
        )

    # -- Chauffage Netatmo --------------------------------------------------

    async def async_step_netatmo(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Connexion au premier passage, menu ensuite."""
        stored = await token_store(self.hass, self.config_entry.entry_id).async_load()
        if not stored or not stored.get("refresh_token"):
            return await self.async_step_netatmo_link()
        self._netatmo_tokens = stored
        return self.async_show_menu(
            step_id="netatmo",
            menu_options=["netatmo_home", "netatmo_link", "netatmo_unlink"],
        )

    async def async_step_netatmo_link(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Identifiants de l'application créée sur dev.netatmo.com."""
        if user_input is not None:
            self._netatmo_tokens = {
                key: user_input[key].strip() for key in (CONF_CLIENT_ID, CONF_CLIENT_SECRET)
            }
            self._netatmo_state = secrets.token_urlsafe(16)
            return await self.async_step_netatmo_code()

        schema = vol.Schema(
            {
                vol.Required(
                    CONF_CLIENT_ID,
                    description={
                        "suggested_value": self._netatmo_tokens.get(CONF_CLIENT_ID)
                    },
                ): TextSelector(),
                vol.Required(CONF_CLIENT_SECRET): TextSelector(
                    TextSelectorConfig(type=TextSelectorType.PASSWORD)
                ),
            }
        )
        return self.async_show_form(
            step_id="netatmo_link",
            data_schema=schema,
            description_placeholders={
                "portal": "https://dev.netatmo.com/apps",
                "redirect": REDIRECT_URI,
            },
        )

    async def async_step_netatmo_code(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Récupère le code d'autorisation et vérifie l'accès au chauffage."""
        errors: dict[str, str] = {}
        if user_input is not None:
            client = NetatmoClient(
                async_get_clientsession(self.hass), self._netatmo_tokens
            )
            try:
                await client.async_exchange_code(
                    extract_code(user_input[CONF_NETATMO_CODE], self._netatmo_state)
                )
                homes = await client.async_get_homes()
            except (ValueError, NetatmoAuthError):
                errors["base"] = "netatmo_code"
            except NetatmoError:
                errors["base"] = "netatmo_unreachable"
            else:
                if homes:
                    self._netatmo_tokens = client.tokens
                    self._netatmo_homes = homes
                    self._netatmo_linked = True
                    return await self.async_step_netatmo_home()
                errors["base"] = "netatmo_no_schedule"

        return self.async_show_form(
            step_id="netatmo_code",
            data_schema=vol.Schema({vol.Required(CONF_NETATMO_CODE): TextSelector()}),
            errors=errors,
            description_placeholders={
                "url": authorize_url(
                    self._netatmo_tokens[CONF_CLIENT_ID], self._netatmo_state
                )
            },
        )

    async def async_step_netatmo_home(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Associe un logement à un domicile ; sauté s'il n'y a pas de choix."""
        if not self._netatmo_homes:
            coordinator = self.hass.data[DOMAIN][self.config_entry.entry_id].netatmo
            if coordinator is not None:
                await coordinator.async_refresh()  # relit les plannings créés entre-temps
                if coordinator.last_update_success:
                    self._netatmo_homes = coordinator.data or {}
        homes = self._netatmo_homes
        if not homes:
            return self.async_abort(reason="netatmo_unreachable")

        properties = self._properties()
        if user_input is not None:
            self._property_id = user_input.get(CONF_PROPERTY_ID, next(iter(properties)))
            self._home_id = user_input.get(CONF_HOME_ID, next(iter(homes)))
            return await self.async_step_netatmo_plan()
        if len(properties) == 1 and len(homes) == 1:
            return await self.async_step_netatmo_home({})

        def _dropdown(choices: dict[str, str]) -> SelectSelector:
            return SelectSelector(
                SelectSelectorConfig(
                    options=[
                        SelectOptionDict(value=value, label=label)
                        for value, label in choices.items()
                    ],
                    mode=SelectSelectorMode.DROPDOWN,
                )
            )

        rules = self._options.get(CONF_NETATMO_RULES) or {}
        schema: dict[Any, Any] = {}
        if len(properties) > 1:
            schema[vol.Required(CONF_PROPERTY_ID)] = _dropdown(properties)
        if len(homes) > 1:
            current = next((r[CONF_HOME_ID] for r in rules.values()), None)
            schema[
                vol.Required(
                    CONF_HOME_ID,
                    description={"suggested_value": current if current in homes else None},
                )
            ] = _dropdown({home.id: home.name for home in homes.values()})
        return self.async_show_form(step_id="netatmo_home", data_schema=vol.Schema(schema))

    async def async_step_netatmo_plan(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Plannings par saison et par occupation."""
        assert self._property_id is not None and self._home_id is not None
        home = self._netatmo_homes[self._home_id]
        rules: dict[str, Any] = dict(self._options.get(CONF_NETATMO_RULES) or {})
        errors: dict[str, str] = {}

        if user_input is not None:
            dates = {}
            for key in (CONF_SUMMER_START, CONF_WINTER_START):
                try:
                    dates[key] = parse_day_month(user_input[key])
                except ValueError:
                    errors[key] = "invalid_date"
            if len(dates) == 2 and len(set(dates.values())) == 1:
                errors["base"] = "same_dates"
            if not errors:
                rules[self._property_id] = {CONF_HOME_ID: home.id, **user_input}
                self._options[CONF_NETATMO_RULES] = rules
                if self._netatmo_linked:
                    await token_store(self.hass, self.config_entry.entry_id).async_save(
                        self._netatmo_tokens
                    )
                    # Change les options, donc recharge avec les nouveaux jetons.
                    self._options[CONF_NETATMO_LINKED_AT] = dt_util.utcnow().isoformat()
                return self.async_create_entry(title="", data=self._options)

        current = user_input or rules.get(self._property_id, {})
        coordinator = self.hass.data[DOMAIN][self.config_entry.entry_id]
        cleaning_rules = coordinator.rules_for(self._property_id)
        schedules = SelectSelector(
            SelectSelectorConfig(
                options=[
                    SelectOptionDict(value=schedule_id, label=name)
                    for schedule_id, name in home.schedules.items()
                ],
                mode=SelectSelectorMode.DROPDOWN,
            )
        )

        def _schedule(key: str) -> vol.Required:
            value = current.get(key)
            return vol.Required(
                key,
                description={
                    "suggested_value": value if value in home.schedules else None
                },
            )

        schema = vol.Schema(
            {
                vol.Required(
                    CONF_PLAN_ENABLED, default=current.get(CONF_PLAN_ENABLED, True)
                ): BooleanSelector(),
                _schedule(CONF_WINTER_OCCUPIED): schedules,
                _schedule(CONF_WINTER_VACANT): schedules,
                _schedule(CONF_SUMMER_OCCUPIED): schedules,
                _schedule(CONF_SUMMER_VACANT): schedules,
                vol.Required(
                    CONF_SUMMER_START,
                    default=current.get(CONF_SUMMER_START, DEFAULT_SUMMER_START),
                ): TextSelector(),
                vol.Required(
                    CONF_WINTER_START,
                    default=current.get(CONF_WINTER_START, DEFAULT_WINTER_START),
                ): TextSelector(),
                vol.Required(
                    CONF_ARRIVAL_TIME,
                    default=current.get(
                        CONF_ARRIVAL_TIME, cleaning_rules.checkin_time.isoformat()
                    ),
                ): TimeSelector(),
                vol.Required(
                    CONF_DEPARTURE_TIME,
                    default=current.get(
                        CONF_DEPARTURE_TIME, cleaning_rules.checkout_time.isoformat()
                    ),
                ): TimeSelector(),
            }
        )
        return self.async_show_form(
            step_id="netatmo_plan",
            data_schema=schema,
            errors=errors,
            description_placeholders={
                "property": self._properties().get(self._property_id, self._property_id),
                "home": home.name,
            },
        )

    async def async_step_netatmo_unlink(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Déconnecte Netatmo et efface ses jetons."""
        if user_input is None:
            return self.async_show_form(step_id="netatmo_unlink", data_schema=vol.Schema({}))
        entry_id = self.config_entry.entry_id
        await token_store(self.hass, entry_id).async_remove()
        await state_store(self.hass, entry_id).async_remove()
        async_clear_issues(self.hass, entry_id)
        registry = er.async_get(self.hass)
        unique_ids = {f"{entry_id}_netatmo"} | {
            f"{entry_id}_{property_id}_{key}"
            for property_id in self._options.get(CONF_NETATMO_RULES) or {}
            for key in NETATMO_ENTITY_KEYS
        }
        for entity in er.async_entries_for_config_entry(registry, entry_id):
            if entity.unique_id in unique_ids:
                registry.async_remove(entity.entity_id)
        self._options.pop(CONF_NETATMO_RULES, None)
        self._options.pop(CONF_NETATMO_LINKED_AT, None)
        return self.async_create_entry(title="", data=self._options)

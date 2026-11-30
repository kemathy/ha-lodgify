"""Config flow de l'intégration Lodgify."""

from __future__ import annotations

import logging
from typing import Any

import voluptuous as vol
from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlow,
)
from homeassistant.core import callback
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
)
from .scheduling import WEEKDAY_KEYS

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

    # -- Menu ---------------------------------------------------------------

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        self._options = dict(self.config_entry.options)
        menu = ["general", "schedule", "stay", "laundry"]
        if self._properties():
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

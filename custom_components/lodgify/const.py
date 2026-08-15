"""Constantes de l'intégration Lodgify."""

from __future__ import annotations

from typing import Final

DOMAIN: Final = "lodgify"
MANUFACTURER: Final = "Lodgify"

# --- Configuration ---------------------------------------------------------
CONF_API_KEY: Final = "api_key"

CONF_SCAN_INTERVAL_MINUTES: Final = "scan_interval_minutes"
CONF_DAYS_AHEAD: Final = "days_ahead"
CONF_DAYS_BACK: Final = "days_back"
CONF_INCLUDE_TENTATIVE: Final = "include_tentative"
CONF_CHECKOUT_TIME: Final = "checkout_time"
CONF_CHECKIN_TIME: Final = "checkin_time"
CONF_CLEANING_DURATION: Final = "cleaning_duration_minutes"
CONF_DELAY_AFTER_CHECKOUT: Final = "delay_after_checkout_minutes"
CONF_MARGIN_BEFORE_CHECKIN: Final = "margin_before_checkin_minutes"
CONF_WORK_START: Final = "work_start"
CONF_WORK_END: Final = "work_end"
CONF_WORKDAYS: Final = "workdays"
CONF_DEFER_DAYS: Final = "defer_if_no_arrival_within_days"
CONF_PROPERTY_RULES: Final = "property_rules"
CONF_PROPERTY_ID: Final = "property_id"
CONF_INHERIT: Final = "inherit"

DEFAULT_SCAN_INTERVAL_MINUTES: Final = 15
DEFAULT_DAYS_AHEAD: Final = 90
DEFAULT_DAYS_BACK: Final = 2
DEFAULT_INCLUDE_TENTATIVE: Final = False
DEFAULT_CHECKOUT_TIME: Final = "10:00:00"
DEFAULT_CHECKIN_TIME: Final = "16:00:00"
DEFAULT_CLEANING_DURATION: Final = 180
DEFAULT_DELAY_AFTER_CHECKOUT: Final = 0
DEFAULT_MARGIN_BEFORE_CHECKIN: Final = 60
DEFAULT_WORK_START: Final = "09:00:00"
DEFAULT_WORK_END: Final = "19:00:00"
DEFAULT_WORKDAYS: Final = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
DEFAULT_DEFER_DAYS: Final = 0

# --- Cycle de séjour : chauffage et accès -----------------------------------
CONF_PREHEAT_HOURS: Final = "preheat_hours"
CONF_PREHEAT_ADAPTIVE: Final = "preheat_adaptive"
CONF_PREHEAT_OUTDOOR_ENTITY: Final = "preheat_outdoor_entity"
CONF_PREHEAT_REFERENCE_TEMP: Final = "preheat_reference_temp"
CONF_PREHEAT_HOURS_PER_DEGREE: Final = "preheat_hours_per_degree"
CONF_PREHEAT_HOURS_MIN: Final = "preheat_hours_min"
CONF_PREHEAT_HOURS_MAX: Final = "preheat_hours_max"
CONF_CLIMATE_CONTROL: Final = "climate_control"
CONF_CLIMATE_ENTITY: Final = "climate_entity"
CONF_TEMP_COMFORT: Final = "temp_comfort"
CONF_TEMP_CLEANING: Final = "temp_cleaning"
CONF_TEMP_VACANT: Final = "temp_vacant"
CONF_ACCESS_CODE_LEAD_DAYS: Final = "access_code_lead_days"
CONF_STAY_RULES: Final = "stay_rules"

DEFAULT_PREHEAT_HOURS: Final = 4.0
DEFAULT_PREHEAT_ADAPTIVE: Final = False
DEFAULT_PREHEAT_REFERENCE_TEMP: Final = 15.0
DEFAULT_PREHEAT_HOURS_PER_DEGREE: Final = 0.5
DEFAULT_PREHEAT_HOURS_MIN: Final = 1.0
DEFAULT_PREHEAT_HOURS_MAX: Final = 24.0
DEFAULT_CLIMATE_CONTROL: Final = False
DEFAULT_TEMP_COMFORT: Final = 20.0
DEFAULT_TEMP_CLEANING: Final = 18.0
DEFAULT_TEMP_VACANT: Final = 12.0
DEFAULT_ACCESS_CODE_LEAD_DAYS: Final = 2

# Phases du cycle de séjour
PHASE_VACANT: Final = "vacant"
PHASE_PREPARATION: Final = "preparation"
PHASE_OCCUPIED: Final = "occupe"
PHASE_CLEANING: Final = "menage"

# Intervalle de recalcul du cycle (local, sans appel API)
STAY_UPDATE_SECONDS: Final = 60

# --- API -------------------------------------------------------------------
API_BASE_URL: Final = "https://api.lodgify.com"
API_TIMEOUT: Final = 30

# Statuts renvoyés par Lodgify (v2)
STATUS_BOOKED: Final = "booked"
STATUS_TENTATIVE: Final = "tentative"
STATUS_OPEN: Final = "open"
STATUS_DECLINED: Final = "declined"

ACTIVE_STATUSES: Final = (STATUS_BOOKED,)

# --- Évènements déclenchés sur le bus Home Assistant ------------------------
EVENT_BOOKING_NEW: Final = "lodgify_booking_new"
EVENT_BOOKING_CHANGED: Final = "lodgify_booking_changed"
EVENT_BOOKING_CANCELLED: Final = "lodgify_booking_cancelled"
EVENT_CLEANING_NEW: Final = "lodgify_cleaning_new"
EVENT_CLEANING_REMOVED: Final = "lodgify_cleaning_removed"
EVENT_STAY_PHASE_CHANGED: Final = "lodgify_stay_phase_changed"
EVENT_ACCESS_CODE_NEEDED: Final = "lodgify_access_code_needed"

# --- Services --------------------------------------------------------------
SERVICE_REFRESH: Final = "refresh"
SERVICE_GET_CLEANINGS: Final = "get_cleanings"
SERVICE_GET_BOOKINGS: Final = "get_bookings"
SERVICE_MARK_CLEANING: Final = "mark_cleaning"
SERVICE_SET_ACCESS_CODE: Final = "set_access_code"
SERVICE_CLEAR_ACCESS_CODE: Final = "clear_access_code"

ATTR_START_DATE: Final = "start_date"
ATTR_END_DATE: Final = "end_date"
ATTR_PROPERTY_ID: Final = "property_id"
ATTR_UID: Final = "uid"
ATTR_DONE: Final = "done"
ATTR_BOOKING_ID: Final = "booking_id"
ATTR_CODE: Final = "code"
ATTR_VALID_FROM: Final = "valid_from"
ATTR_VALID_UNTIL: Final = "valid_until"
ATTR_PROVIDER: Final = "provider"

# --- Divers ----------------------------------------------------------------
STORAGE_VERSION: Final = 1

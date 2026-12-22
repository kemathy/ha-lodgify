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

# --- Linge / blanchisserie -------------------------------------------------
CONF_LAUNDRY_ENABLED: Final = "laundry_enabled"
CONF_LAUNDRY_WORKDAYS: Final = "laundry_workdays"
CONF_LAUNDRY_PUBLIC_HOLIDAYS: Final = "laundry_public_holidays"
CONF_LAUNDRY_NOTICE_DAYS: Final = "laundry_notice_days"
CONF_LAUNDRY_BEDS_DOUBLE: Final = "laundry_beds_double"
CONF_LAUNDRY_BEDS_SINGLE: Final = "laundry_beds_single"
CONF_LAUNDRY_BATH_MATS: Final = "laundry_bath_mats"
CONF_LAUNDRY_SIGNATURE: Final = "laundry_signature"
CONF_LAUNDRY_RULES: Final = "laundry_rules"

DEFAULT_LAUNDRY_ENABLED: Final = False
DEFAULT_LAUNDRY_WORKDAYS: Final = ["mon", "tue", "wed", "thu", "fri"]
DEFAULT_LAUNDRY_PUBLIC_HOLIDAYS: Final = True
DEFAULT_LAUNDRY_NOTICE_DAYS: Final = 2
DEFAULT_LAUNDRY_BEDS_DOUBLE: Final = 2
DEFAULT_LAUNDRY_BEDS_SINGLE: Final = 4
DEFAULT_LAUNDRY_BATH_MATS: Final = 1
DEFAULT_LAUNDRY_SIGNATURE: Final = ""

# Lots notifiés conservés après le départ (jours)
LAUNDRY_RETENTION_DAYS: Final = 14

# --- Santé de la connexion ---------------------------------------------------
# Nombre d'échecs consécutifs avant de signaler un problème dans « Réparations »
API_FAILURES_BEFORE_ISSUE: Final = 4
ISSUE_API_UNREACHABLE: Final = "api_unreachable"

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

# --- Planning de chauffe Netatmo --------------------------------------------
CONF_NETATMO_RULES: Final = "netatmo_rules"
CONF_NETATMO_LINKED_AT: Final = "netatmo_linked_at"
CONF_CLIENT_ID: Final = "client_id"
CONF_CLIENT_SECRET: Final = "client_secret"
CONF_NETATMO_CODE: Final = "code"
CONF_HOME_ID: Final = "home_id"
CONF_PLAN_ENABLED: Final = "enabled"
CONF_WINTER_OCCUPIED: Final = "winter_occupied"
CONF_WINTER_VACANT: Final = "winter_vacant"
CONF_SUMMER_OCCUPIED: Final = "summer_occupied"
CONF_SUMMER_VACANT: Final = "summer_vacant"
CONF_SUMMER_START: Final = "summer_start"
CONF_WINTER_START: Final = "winter_start"
CONF_ARRIVAL_TIME: Final = "arrival_time"
CONF_DEPARTURE_TIME: Final = "departure_time"
DEFAULT_SUMMER_START: Final = "15/05"
DEFAULT_WINTER_START: Final = "01/10"
NETATMO_UPDATE_MINUTES: Final = 5
NETATMO_FAILURES_BEFORE_ISSUE: Final = 3
NETATMO_MAX_SETPOINT: Final = 30.0  # maximum du thermostat : aucun plafond
ISSUE_NETATMO_AUTH: Final = "netatmo_auth"
ISSUE_HEATING_PLAN_FAILED: Final = "heating_plan_failed"

# --- Évènements déclenchés sur le bus Home Assistant ------------------------
EVENT_BOOKING_NEW: Final = "lodgify_booking_new"
EVENT_BOOKING_CHANGED: Final = "lodgify_booking_changed"
EVENT_BOOKING_CANCELLED: Final = "lodgify_booking_cancelled"
EVENT_CLEANING_NEW: Final = "lodgify_cleaning_new"
EVENT_CLEANING_REMOVED: Final = "lodgify_cleaning_removed"
EVENT_STAY_PHASE_CHANGED: Final = "lodgify_stay_phase_changed"
EVENT_ACCESS_CODE_NEEDED: Final = "lodgify_access_code_needed"
EVENT_LAUNDRY_CHANGED: Final = "lodgify_laundry_changed"
EVENT_HEATING_PLAN_CHANGED: Final = "lodgify_heating_plan_changed"
EVENT_HEATING_PLAN_FAILED: Final = "lodgify_heating_plan_failed"
EVENT_SETPOINT_CAPPED: Final = "lodgify_setpoint_capped"

# --- Services --------------------------------------------------------------
SERVICE_REFRESH: Final = "refresh"
SERVICE_GET_CLEANINGS: Final = "get_cleanings"
SERVICE_GET_BOOKINGS: Final = "get_bookings"
SERVICE_MARK_CLEANING: Final = "mark_cleaning"
SERVICE_SET_ACCESS_CODE: Final = "set_access_code"
SERVICE_CLEAR_ACCESS_CODE: Final = "clear_access_code"
SERVICE_GET_LAUNDRY: Final = "get_laundry"
SERVICE_MARK_LAUNDRY_NOTIFIED: Final = "mark_laundry_notified"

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
ATTR_DUE_ONLY: Final = "due_only"
ATTR_PENDING_ONLY: Final = "pending_only"
ATTR_UIDS: Final = "uids"
ATTR_NOTIFIED: Final = "notified"

# --- Divers ----------------------------------------------------------------
STORAGE_VERSION: Final = 1

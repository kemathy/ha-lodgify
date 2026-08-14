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

# --- Services --------------------------------------------------------------
SERVICE_REFRESH: Final = "refresh"
SERVICE_GET_CLEANINGS: Final = "get_cleanings"
SERVICE_GET_BOOKINGS: Final = "get_bookings"
SERVICE_MARK_CLEANING: Final = "mark_cleaning"

ATTR_START_DATE: Final = "start_date"
ATTR_END_DATE: Final = "end_date"
ATTR_PROPERTY_ID: Final = "property_id"
ATTR_UID: Final = "uid"
ATTR_DONE: Final = "done"

# --- Divers ----------------------------------------------------------------
STORAGE_VERSION: Final = 1

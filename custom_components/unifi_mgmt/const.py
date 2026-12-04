"""Constants for UniFi Mgmt."""

from __future__ import annotations

DOMAIN = "unifi_mgmt"

UNIFI_DOMAIN = "unifi"

PANEL_URL_PATH = "unifi-mgmt"
STATIC_URL = "/unifi_mgmt_static"
PANEL_COMPONENT = "unifi-mgmt-panel"

WS_GET_DEVICES = f"{DOMAIN}/panel/devices"
WS_RESTART_DEVICE = f"{DOMAIN}/panel/restart"
WS_RESTART_ALL = f"{DOMAIN}/panel/restart_all"
WS_GET_SCHEDULE = f"{DOMAIN}/panel/schedule"
WS_SET_SCHEDULE = f"{DOMAIN}/panel/schedule/set"
WS_GET_HISTORY = f"{DOMAIN}/panel/history"
WS_GET_SETTINGS = f"{DOMAIN}/panel/settings"
WS_SET_SETTINGS = f"{DOMAIN}/panel/settings/set"
WS_RESTART_PROGRESS = f"{DOMAIN}/panel/restart_progress"
EVENT_RESTART_PROGRESS = f"{DOMAIN}_restart_progress"
EVENT_RESTART_FINISHED = f"{DOMAIN}_restart_finished"
WS_CANCEL_RESTART = f"{DOMAIN}/panel/cancel_restart"
WS_EXPORT_DEVICES = f"{DOMAIN}/panel/export"
WS_UPDATE_ALL = f"{DOMAIN}/panel/update_all"
WS_POWER_CYCLE_PORT = f"{DOMAIN}/panel/power_cycle_port"
WS_GET_CLIENTS = f"{DOMAIN}/panel/clients"
WS_GET_NETWORK = f"{DOMAIN}/panel/network"
WS_NETWORK_PRESS = f"{DOMAIN}/panel/network/press"
SIGNAL_SETTINGS_UPDATED = f"{DOMAIN}_settings_updated"
SERVICE_CANCEL_RESTART = "cancel_restart"
SERVICE_UPDATE_ALL = "update_all"

# Ordered runs: restart the devices, or install their firmware updates.
KIND_RESTART = "restart"
KIND_UPDATE = "update"

# Where an ordered run was started from.
SOURCE_SCHEDULE = "schedule"
SOURCE_MANUAL = "manual"

# Dispatcher signal sent whenever the schedule changes or runs.
SIGNAL_SCHEDULE_UPDATED = f"{DOMAIN}_schedule_updated"

# Repairs issue ids.
ISSUE_NO_RESTART_BUTTON = "no_restart_button"
ISSUE_SCHEDULED_RUN = "scheduled_run_problem"

ROLE_GATEWAY = "gateway"
ROLE_SWITCH = "switch"
ROLE_AP = "ap"
ROLE_OTHER = "other"

RESTART_ORDER = (ROLE_GATEWAY, ROLE_SWITCH, ROLE_AP, ROLE_OTHER)

# Defaults (overridable via settings storage)
DEFAULT_DELAY_BETWEEN_DEVICES = 5
DEFAULT_DELAY_BETWEEN_ROLES = 30
DEFAULT_ONLINE_TIMEOUT = 300

STORAGE_KEY = f"{DOMAIN}.schedule"
STORAGE_VERSION = 1
SETTINGS_STORAGE_KEY = f"{DOMAIN}.settings"
SETTINGS_STORAGE_VERSION = 1
HISTORY_STORAGE_KEY = f"{DOMAIN}.history"
HISTORY_STORAGE_VERSION = 1
HISTORY_MAX = 20

# Device list cache (in-memory + short-lived store)
DEVICE_CACHE_KEY = f"{DOMAIN}_device_cache"
DEVICE_CACHE_MAX_AGE = 300  # seconds — still verify on every open

FREQ_OFF = "off"
FREQ_WEEKLY = "weekly"
FREQ_MONTHLY = "monthly"
FREQ_YEARLY = "yearly"

SERVICE_RESTART_DEVICE = "restart_device"
SERVICE_RESTART_ALL = "restart_all"
ATTR_DEVICE_ID = "device_id"
ATTR_ROLE = "role"
ATTR_NOTIFY = "notify"

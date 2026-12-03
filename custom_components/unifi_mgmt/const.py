"""Constants for UniFi Mgmt."""

from __future__ import annotations

DOMAIN = "unifi_mgmt"

# Official UniFi Network integration domain
UNIFI_DOMAIN = "unifi"

# Panel
PANEL_URL_PATH = "unifi-mgmt"
STATIC_URL = "/unifi_mgmt_static"
PANEL_COMPONENT = "unifi-mgmt-panel"

# WebSocket commands
WS_GET_DEVICES = f"{DOMAIN}/panel/devices"
WS_RESTART_DEVICE = f"{DOMAIN}/panel/restart"
WS_RESTART_ALL = f"{DOMAIN}/panel/restart_all"
WS_GET_SCHEDULE = f"{DOMAIN}/panel/schedule"
WS_SET_SCHEDULE = f"{DOMAIN}/panel/schedule/set"

# Device roles (restart order)
ROLE_GATEWAY = "gateway"
ROLE_SWITCH = "switch"
ROLE_AP = "ap"
ROLE_OTHER = "other"

# Ordered restart sequence
RESTART_ORDER = (ROLE_GATEWAY, ROLE_SWITCH, ROLE_AP, ROLE_OTHER)

# Delay between devices within the same role (seconds)
DELAY_BETWEEN_DEVICES = 5
# Delay after finishing a role tier before starting the next (seconds)
DELAY_BETWEEN_ROLES = 30

# Schedule storage
STORAGE_KEY = f"{DOMAIN}.schedule"
STORAGE_VERSION = 1

# Schedule frequencies
FREQ_OFF = "off"
FREQ_WEEKLY = "weekly"
FREQ_MONTHLY = "monthly"
FREQ_YEARLY = "yearly"

# Services
SERVICE_RESTART_DEVICE = "restart_device"
SERVICE_RESTART_ALL = "restart_all"
ATTR_DEVICE_ID = "device_id"
ATTR_ROLE = "role"
ATTR_NOTIFY = "notify"

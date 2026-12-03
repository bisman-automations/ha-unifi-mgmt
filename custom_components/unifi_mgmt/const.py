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

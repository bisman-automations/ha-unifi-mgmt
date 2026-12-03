"""Classify UniFi devices into gateway / switch / access point for ordered restart."""

from __future__ import annotations

from homeassistant.helpers import device_registry as dr

from .const import ROLE_AP, ROLE_GATEWAY, ROLE_OTHER, ROLE_SWITCH

# Model / name substrings → role. Checked in order; first match wins.
# Prefer more specific gateway tokens before generic "switch" or "ap".
_GATEWAY_TOKENS = (
    "udm",
    "udr",
    "udw",
    "uxg",
    "ucg",
    "ugw",
    "dream machine",
    "dream router",
    "dream wall",
    "cloud gateway",
    "security gateway",
    "enterprise fortress",
    "efg",
    "gateway",
    "usg",
)

_SWITCH_TOKENS = (
    "usw",
    "ecs-",
    "switch",
    "aggregation",
    "enterprise xg",
)

_AP_TOKENS = (
    "uap",
    "u6-",
    "u6 ",
    "u7-",
    "u7 ",
    "access point",
    "beacon",
    "nanohd",
    "flexhd",
    "ac-lite",
    "ac-lr",
    "ac-pro",
    "ac-m",
    "ac-iw",
    "ac-hd",
    "ac-shd",
    "mesh",
)


def classify_device(device: dr.DeviceEntry) -> str:
    """Return ROLE_* for a UniFi network device based on model and name."""
    model = (device.model or "").lower()
    name = (device.name_by_user or device.name or "").lower()
    haystack = f"{model} {name}"

    for token in _GATEWAY_TOKENS:
        if token in haystack:
            return ROLE_GATEWAY

    for token in _SWITCH_TOKENS:
        if token in haystack:
            return ROLE_SWITCH

    for token in _AP_TOKENS:
        if token in haystack:
            return ROLE_AP

    # Fallback heuristics from common short model codes seen in the UI
    # e.g. UAPA6A9 (U7 / U6-style AP codes)
    if model.startswith("uap") or model.startswith("u6") or model.startswith("u7"):
        return ROLE_AP
    if model.startswith("usw") or model.startswith("us-"):
        return ROLE_SWITCH
    if model.startswith("udm") or model.startswith("udr") or model.startswith("ux"):
        return ROLE_GATEWAY

    return ROLE_OTHER


def role_label(role: str) -> str:
    """Human-readable role name for the UI."""
    return {
        ROLE_GATEWAY: "Gateway",
        ROLE_SWITCH: "Switch",
        ROLE_AP: "Access Point",
        ROLE_OTHER: "Other",
    }.get(role, role)

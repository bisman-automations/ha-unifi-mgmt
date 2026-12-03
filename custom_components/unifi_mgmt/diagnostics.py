"""Diagnostics for UniFi Mgmt."""

from __future__ import annotations

from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant

from .const import DOMAIN
from .panel import _build_device_list
from .schedule import async_get_schedule_manager

TO_REDACT = {"ip"}


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: ConfigEntry
) -> dict[str, Any]:
    """Return diagnostics for a config entry."""
    devices = _build_device_list(hass)
    schedule: dict[str, Any] = {}
    try:
        mgr = await async_get_schedule_manager(hass)
        schedule = mgr.data
    except Exception:  # noqa: BLE001
        schedule = {"error": "unavailable"}

    # Summaries only — no full entity dumps
    by_role: dict[str, int] = {}
    restartable = 0
    online = 0
    offline = 0
    update_available = 0
    for d in devices:
        role = d.get("role") or "other"
        by_role[role] = by_role.get(role, 0) + 1
        if d.get("can_restart"):
            restartable += 1
        if d.get("online") is True:
            online += 1
        elif d.get("online") is False:
            offline += 1
        if d.get("update_available"):
            update_available += 1

    safe_devices = []
    for d in devices:
        safe_devices.append(
            async_redact_data(
                {
                    "name": d.get("name"),
                    "model": d.get("model"),
                    "role": d.get("role"),
                    "online": d.get("online"),
                    "can_restart": d.get("can_restart"),
                    "sw_version": d.get("sw_version"),
                    "update_available": d.get("update_available"),
                    "clients": d.get("clients"),
                    "ip": d.get("ip"),
                    "uptime": d.get("uptime"),
                },
                TO_REDACT,
            )
        )

    return {
        "entry": {
            "title": entry.title,
            "domain": DOMAIN,
            "version": entry.version,
        },
        "summary": {
            "device_count": len(devices),
            "online": online,
            "offline": offline,
            "restartable": restartable,
            "update_available": update_available,
            "by_role": by_role,
        },
        "schedule": schedule,
        "devices": safe_devices,
    }

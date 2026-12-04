"""Diagnostics for UniFi Mgmt."""

from __future__ import annotations

from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er

from .const import DOMAIN
from .panel import _build_device_list, _looks_like_ip
from .schedule import async_get_schedule_manager

TO_REDACT = {"ip"}


def _entity_shapes(hass: HomeAssistant, device_id: str) -> list[dict[str, Any]]:
    """What each of a device's entities offers, without its values.

    Attribute names only (and whether any value looks like an IP address),
    so a download shows where the device's IP could be read from without
    sharing it.
    """
    shapes = []
    for entity in er.async_entries_for_device(er.async_get(hass), device_id):
        state = hass.states.get(entity.entity_id)
        attrs = dict(state.attributes) if state else {}
        shapes.append(
            {
                "domain": entity.domain,
                "translation_key": entity.translation_key,
                "disabled": entity.disabled,
                "attributes": sorted(attrs),
                "ip_in": sorted(
                    key
                    for key, value in attrs.items()
                    if isinstance(value, str) and _looks_like_ip(value)
                )
                + (
                    ["state"]
                    if state is not None and _looks_like_ip(str(state.state))
                    else []
                ),
            }
        )
    return shapes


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
                    "ip_found": bool(d.get("ip")),
                    "uptime": d.get("uptime"),
                    "entities": _entity_shapes(hass, d["device_id"]),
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

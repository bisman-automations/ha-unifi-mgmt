"""Admin-only sidebar panel for UniFi Network devices."""

from __future__ import annotations

import asyncio
import json
import logging
from pathlib import Path
from typing import Any

import voluptuous as vol

from homeassistant.components import frontend, panel_custom, websocket_api
from homeassistant.components.http import StaticPathConfig
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import device_registry as dr, entity_registry as er

from .const import (
    DELAY_BETWEEN_DEVICES,
    DELAY_BETWEEN_ROLES,
    DOMAIN,
    PANEL_COMPONENT,
    PANEL_URL_PATH,
    RESTART_ORDER,
    STATIC_URL,
    UNIFI_DOMAIN,
    WS_GET_DEVICES,
    WS_GET_SCHEDULE,
    WS_RESTART_ALL,
    WS_RESTART_DEVICE,
    WS_SET_SCHEDULE,
)
from .roles import classify_device, role_label
from .schedule import async_get_schedule_manager

_LOGGER = logging.getLogger(__name__)

FRONTEND_DIR = Path(__file__).parent / "frontend"
_PANEL_REGISTERED = f"{DOMAIN}_panel_registered"
_STATIC_REGISTERED = f"{DOMAIN}_panel_static_registered"
_PANEL_VERSION = f"{DOMAIN}_panel_version"
_API_REGISTERED = f"{DOMAIN}_panel_api_registered"


def _version() -> str:
    manifest = json.loads((Path(__file__).parent / "manifest.json").read_text())
    return manifest.get("version", "0")


def async_setup_panel_api(hass: HomeAssistant) -> None:
    """Register the administrator-only dashboard commands once."""
    if hass.data.get(_API_REGISTERED):
        return
    websocket_api.async_register_command(hass, websocket_get_devices)
    websocket_api.async_register_command(hass, websocket_restart_device)
    websocket_api.async_register_command(hass, websocket_restart_all)
    websocket_api.async_register_command(hass, websocket_get_schedule)
    websocket_api.async_register_command(hass, websocket_set_schedule)
    hass.data[_API_REGISTERED] = True


def _unifi_config_entry_ids(hass: HomeAssistant) -> set[str]:
    """Return config entry IDs that belong to the official UniFi integration."""
    return {
        entry.entry_id
        for entry in hass.config_entries.async_entries()
        if entry.domain == UNIFI_DOMAIN
    }


def _is_network_device(device: dr.DeviceEntry) -> bool:
    """Heuristic: prefer Ubiquiti network hardware over client devices."""
    manufacturer = (device.manufacturer or "").lower()
    if "ubiquiti" in manufacturer or "ui.com" in manufacturer:
        return True
    if device.model and device.model not in ("", "None"):
        return True
    return False


def _find_restart_button(
    hass: HomeAssistant, device_id: str, entity_reg: er.EntityRegistry
) -> str | None:
    """Return the entity_id of the Restart UniFi device button, if present."""
    for entity in er.async_entries_for_device(entity_reg, device_id):
        if entity.domain != "button" or entity.disabled:
            continue
        uid = (entity.unique_id or "").lower()
        name = (entity.original_name or entity.name or "").lower()
        if "restart" in uid or "restart" in name:
            return entity.entity_id
    return None


def _device_status(
    hass: HomeAssistant, device_id: str, entity_reg: er.EntityRegistry
) -> dict[str, Any]:
    """Collect useful status fields from entities on this device."""
    status: dict[str, Any] = {
        "online": None,
        "uptime": None,
        "firmware": None,
        "ip": None,
        "clients": None,
    }
    for entity in er.async_entries_for_device(entity_reg, device_id):
        if entity.disabled:
            continue
        state = hass.states.get(entity.entity_id)
        if state is None:
            continue
        uid = (entity.unique_id or "").lower()
        name = (entity.original_name or entity.name or "").lower()
        if entity.domain == "device_tracker":
            status["online"] = state.state == "home"
        if "uptime" in uid or "uptime" in name:
            status["uptime"] = state.state
        if "firmware" in uid or "version" in uid or "firmware" in name:
            status["firmware"] = state.state
        if "ip" in uid or "address" in name:
            status["ip"] = state.state
        if "clients" in uid or "client" in name:
            try:
                status["clients"] = int(float(state.state))
            except (TypeError, ValueError):
                pass
    return status


@callback
def _build_device_list(hass: HomeAssistant) -> list[dict[str, Any]]:
    """Return every UniFi Network device for the dashboard."""
    device_reg = dr.async_get(hass)
    entity_reg = er.async_get(hass)
    unifi_entry_ids = _unifi_config_entry_ids(hass)

    devices: list[dict[str, Any]] = []
    seen: set[str] = set()

    for device in device_reg.devices.values():
        if not device.config_entries & unifi_entry_ids:
            continue
        if device.id in seen:
            continue
        if device.disabled:
            continue
        if not _is_network_device(device):
            continue

        seen.add(device.id)
        restart_entity = _find_restart_button(hass, device.id, entity_reg)
        status = _device_status(hass, device.id, entity_reg)
        role = classify_device(device)

        devices.append(
            {
                "device_id": device.id,
                "name": device.name_by_user or device.name or "Unknown",
                "model": device.model or "",
                "manufacturer": device.manufacturer or "Ubiquiti",
                "sw_version": device.sw_version or status.get("firmware") or "",
                "area_id": device.area_id,
                "restart_entity_id": restart_entity,
                "can_restart": restart_entity is not None,
                "role": role,
                "role_label": role_label(role),
                "online": status["online"],
                "uptime": status["uptime"],
                "ip": status["ip"],
                "clients": status["clients"],
                "identifiers": [
                    f"{domain}:{value}" for domain, value in device.identifiers
                ],
            }
        )

    # Sort: role order, then online first, then by name
    role_rank = {r: i for i, r in enumerate(RESTART_ORDER)}
    devices.sort(
        key=lambda d: (
            role_rank.get(d["role"], 99),
            0 if d["online"] is True else 1 if d["online"] is False else 2,
            (d["name"] or "").lower(),
        )
    )
    return devices


async def _press_restart(hass: HomeAssistant, entity_id: str) -> None:
    """Press a single restart button entity."""
    await hass.services.async_call(
        "button",
        "press",
        {"entity_id": entity_id},
        blocking=True,
    )


async def async_ordered_restart(hass: HomeAssistant) -> dict[str, Any]:
    """Restart all restartable UniFi devices in order: gateway → switch → AP.

    Returns a summary of what was requested.
    """
    devices = _build_device_list(hass)
    by_role: dict[str, list[dict[str, Any]]] = {r: [] for r in RESTART_ORDER}
    for d in devices:
        if d.get("can_restart") and d.get("restart_entity_id"):
            by_role.setdefault(d["role"], []).append(d)

    results: list[dict[str, Any]] = []
    for idx, role in enumerate(RESTART_ORDER):
        group = by_role.get(role) or []
        if not group:
            continue
        for i, device in enumerate(group):
            entity_id = device["restart_entity_id"]
            try:
                await _press_restart(hass, entity_id)
                results.append(
                    {
                        "device_id": device["device_id"],
                        "name": device["name"],
                        "role": role,
                        "status": "restart_requested",
                    }
                )
                _LOGGER.info(
                    "Ordered restart: %s (%s) → %s",
                    device["name"],
                    role,
                    entity_id,
                )
            except Exception as err:  # noqa: BLE001
                _LOGGER.exception(
                    "Ordered restart failed for %s (%s)", device["name"], role
                )
                results.append(
                    {
                        "device_id": device["device_id"],
                        "name": device["name"],
                        "role": role,
                        "status": "failed",
                        "error": str(err),
                    }
                )
            # Pause between devices in the same tier
            if i < len(group) - 1:
                await asyncio.sleep(DELAY_BETWEEN_DEVICES)
        # Pause between role tiers
        if idx < len(RESTART_ORDER) - 1 and any(
            by_role.get(r) for r in RESTART_ORDER[idx + 1 :]
        ):
            await asyncio.sleep(DELAY_BETWEEN_ROLES)

    # Record that an ordered run happened
    try:
        mgr = await async_get_schedule_manager(hass)
        await mgr.async_mark_ran()
    except Exception:  # noqa: BLE001
        _LOGGER.debug("Could not mark ordered restart as ran", exc_info=True)

    return {
        "status": "completed",
        "restarted": len([r for r in results if r["status"] == "restart_requested"]),
        "failed": len([r for r in results if r["status"] == "failed"]),
        "results": results,
    }


@websocket_api.websocket_command({vol.Required("type"): WS_GET_DEVICES})
@websocket_api.require_admin
@websocket_api.async_response
async def websocket_get_devices(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Return the filtered list of UniFi Network devices."""
    connection.send_result(msg["id"], {"devices": _build_device_list(hass)})


@websocket_api.websocket_command(
    {
        vol.Required("type"): WS_RESTART_DEVICE,
        vol.Required("device_id"): str,
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def websocket_restart_device(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Press the Restart UniFi device button for the given device."""
    device_id = msg["device_id"]
    device_reg = dr.async_get(hass)
    entity_reg = er.async_get(hass)

    device = device_reg.async_get(device_id)
    if device is None:
        connection.send_error(msg["id"], "not_found", "Device not found")
        return

    unifi_entry_ids = _unifi_config_entry_ids(hass)
    if not device.config_entries & unifi_entry_ids:
        connection.send_error(
            msg["id"], "not_unifi", "Device does not belong to the UniFi integration"
        )
        return

    restart_entity = _find_restart_button(hass, device_id, entity_reg)
    if restart_entity is None:
        connection.send_error(
            msg["id"],
            "no_restart",
            "No restart button entity found for this device "
            "(admin privileges on the UniFi account are required)",
        )
        return

    try:
        await _press_restart(hass, restart_entity)
    except Exception as err:  # noqa: BLE001
        _LOGGER.exception("Failed to restart device %s", device_id)
        connection.send_error(msg["id"], "restart_failed", str(err))
        return

    connection.send_result(
        msg["id"],
        {
            "device_id": device_id,
            "entity_id": restart_entity,
            "status": "restart_requested",
        },
    )


@websocket_api.websocket_command({vol.Required("type"): WS_RESTART_ALL})
@websocket_api.require_admin
@websocket_api.async_response
async def websocket_restart_all(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Restart all UniFi network devices in order: gateway → switches → APs."""
    # Prevent overlapping bulk restarts
    running = hass.data.setdefault(DOMAIN, {}).get("restart_all_running")
    if running:
        connection.send_error(
            msg["id"],
            "already_running",
            "An ordered restart is already in progress",
        )
        return

    hass.data[DOMAIN]["restart_all_running"] = True
    try:
        summary = await async_ordered_restart(hass)
        connection.send_result(msg["id"], summary)
    except Exception as err:  # noqa: BLE001
        _LOGGER.exception("Ordered restart failed")
        connection.send_error(msg["id"], "restart_all_failed", str(err))
    finally:
        hass.data[DOMAIN]["restart_all_running"] = False


@websocket_api.websocket_command({vol.Required("type"): WS_GET_SCHEDULE})
@websocket_api.require_admin
@websocket_api.async_response
async def websocket_get_schedule(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Return the current ordered-restart schedule."""
    mgr = await async_get_schedule_manager(hass)
    connection.send_result(msg["id"], {"schedule": mgr.data})


@websocket_api.websocket_command(
    {
        vol.Required("type"): WS_SET_SCHEDULE,
        vol.Optional("enabled"): bool,
        vol.Optional("frequency"): vol.In(["off", "weekly", "monthly", "yearly"]),
        vol.Optional("weekday"): vol.All(vol.Coerce(int), vol.Range(min=0, max=6)),
        vol.Optional("day_of_month"): vol.All(vol.Coerce(int), vol.Range(min=1, max=28)),
        vol.Optional("month"): vol.All(vol.Coerce(int), vol.Range(min=1, max=12)),
        vol.Optional("hour"): vol.All(vol.Coerce(int), vol.Range(min=0, max=23)),
        vol.Optional("minute"): vol.All(vol.Coerce(int), vol.Range(min=0, max=59)),
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def websocket_set_schedule(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Update the ordered-restart schedule."""
    mgr = await async_get_schedule_manager(hass)
    updates = {
        k: msg[k]
        for k in (
            "enabled",
            "frequency",
            "weekday",
            "day_of_month",
            "month",
            "hour",
            "minute",
        )
        if k in msg
    }
    data = await mgr.async_update(updates)
    connection.send_result(msg["id"], {"schedule": data})


async def async_register_panel(hass: HomeAssistant, *, update: bool = False) -> None:
    """Add the sidebar entry. Admin-only."""
    if hass.data.get(_PANEL_REGISTERED) and not update:
        return
    if "frontend" not in hass.config.components or hass.http is None:
        _LOGGER.debug("Frontend not loaded; not adding the UniFi Mgmt sidebar panel")
        return

    if not hass.data.get(_STATIC_REGISTERED):
        version = await hass.async_add_executor_job(_version)
        hass.data[_PANEL_VERSION] = version
        await hass.http.async_register_static_paths(
            [StaticPathConfig(STATIC_URL, str(FRONTEND_DIR), cache_headers=True)]
        )
        hass.data[_STATIC_REGISTERED] = True

    version = hass.data.get(_PANEL_VERSION) or await hass.async_add_executor_job(
        _version
    )

    if hass.data.get(_PANEL_REGISTERED):
        frontend.async_remove_panel(hass, PANEL_URL_PATH, warn_if_unknown=False)

    await panel_custom.async_register_panel(
        hass,
        frontend_url_path=PANEL_URL_PATH,
        webcomponent_name=PANEL_COMPONENT,
        sidebar_title="UniFi Mgmt",
        sidebar_icon="mdi:lan",
        module_url=f"{STATIC_URL}/unifi-mgmt-panel.js?v={version}",
        embed_iframe=False,
        require_admin=True,
    )
    hass.data[_PANEL_REGISTERED] = True
    _LOGGER.debug("UniFi Mgmt sidebar panel registered (v%s)", version)

"""Admin-only sidebar panel for UniFi Network devices."""

from __future__ import annotations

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
    DOMAIN,
    PANEL_COMPONENT,
    PANEL_URL_PATH,
    STATIC_URL,
    UNIFI_DOMAIN,
    WS_GET_DEVICES,
    WS_RESTART_DEVICE,
)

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
    hass.data[_API_REGISTERED] = True


def _unifi_config_entry_ids(hass: HomeAssistant) -> set[str]:
    """Return config entry IDs that belong to the official UniFi integration."""
    return {
        entry.entry_id
        for entry in hass.config_entries.async_entries()
        if entry.domain == UNIFI_DOMAIN
    }


def _is_network_device(device: dr.DeviceEntry) -> bool:
    """Heuristic: prefer Ubiquiti network hardware over client devices.

    UniFi clients are often named after the client and have no model, or
    carry model strings that are not UniFi hardware. Network devices
    (gateways, switches, APs, etc.) almost always have a manufacturer of
    Ubiquiti and a model.
    """
    manufacturer = (device.manufacturer or "").lower()
    if "ubiquiti" in manufacturer or "ui.com" in manufacturer:
        return True
    # Fallback: device has a model and is not a pure client tracker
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
        # Official UniFi integration uses unique_id patterns containing "restart"
        # or the translation key / name containing "restart".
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
        # Device tracker for the UniFi device itself
        if entity.domain == "device_tracker":
            status["online"] = state.state == "home"
        # Uptime sensor
        if "uptime" in uid or "uptime" in name:
            status["uptime"] = state.state
        # Firmware / version
        if "firmware" in uid or "version" in uid or "firmware" in name:
            status["firmware"] = state.state
        # IP address attribute or sensor
        if "ip" in uid or "address" in name:
            status["ip"] = state.state
        # Client count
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
        # Only devices that belong to a UniFi config entry
        if not device.config_entries & unifi_entry_ids:
            continue
        if device.id in seen:
            continue
        # Skip disabled devices
        if device.disabled:
            continue
        # Prefer network hardware
        if not _is_network_device(device):
            continue

        seen.add(device.id)
        restart_entity = _find_restart_button(hass, device.id, entity_reg)
        status = _device_status(hass, device.id, entity_reg)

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
                "online": status["online"],
                "uptime": status["uptime"],
                "ip": status["ip"],
                "clients": status["clients"],
                "identifiers": [
                    f"{domain}:{value}" for domain, value in device.identifiers
                ],
            }
        )

    # Sort: online first, then by name
    devices.sort(
        key=lambda d: (
            0 if d["online"] is True else 1 if d["online"] is False else 2,
            (d["name"] or "").lower(),
        )
    )
    return devices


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
        await hass.services.async_call(
            "button",
            "press",
            {"entity_id": restart_entity},
            blocking=True,
        )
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
            [
                StaticPathConfig(
                    STATIC_URL, str(FRONTEND_DIR), cache_headers=True
                )
            ]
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
        require_admin=True,
        config={},
    )
    hass.data[_PANEL_REGISTERED] = True

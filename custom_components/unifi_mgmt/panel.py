"""Admin-only sidebar panel for UniFi Network devices."""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
from pathlib import Path
from typing import Any

import voluptuous as vol

from homeassistant.components import frontend, panel_custom, persistent_notification, websocket_api
from homeassistant.components.http import StaticPathConfig
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import device_registry as dr, entity_registry as er

from .cache import cache_age_seconds, get_cache, set_cache
from .const import (
    DOMAIN,
    PANEL_COMPONENT,
    PANEL_URL_PATH,
    RESTART_ORDER,
    STATIC_URL,
    UNIFI_DOMAIN,
    WS_GET_DEVICES,
    WS_GET_HISTORY,
    WS_GET_SCHEDULE,
    WS_GET_SETTINGS,
    WS_RESTART_ALL,
    WS_RESTART_DEVICE,
    WS_SET_SCHEDULE,
    WS_SET_SETTINGS,
    WS_RESTART_PROGRESS,
    WS_EXPORT_DEVICES,
    WS_CANCEL_RESTART,
    EVENT_RESTART_PROGRESS,
    EVENT_RESTART_FINISHED,
)
from .history import async_get_history_manager
from .roles import classify_device, role_label
from .schedule import async_get_schedule_manager
from .settings import async_get_settings_manager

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
    websocket_api.async_register_command(hass, websocket_get_history)
    websocket_api.async_register_command(hass, websocket_get_settings)
    websocket_api.async_register_command(hass, websocket_set_settings)
    websocket_api.async_register_command(hass, websocket_dry_run)
    websocket_api.async_register_command(hass, websocket_restart_progress)
    websocket_api.async_register_command(hass, websocket_cancel_restart)
    websocket_api.async_register_command(hass, websocket_export_devices)
    websocket_api.async_register_command(hass, websocket_install_update)
    hass.data[_API_REGISTERED] = True


def _unifi_config_entry_ids(hass: HomeAssistant) -> set[str]:
    """Return config entry IDs that belong to the official UniFi integration."""
    return {
        entry.entry_id
        for entry in hass.config_entries.async_entries()
        if entry.domain == UNIFI_DOMAIN
    }


def _is_virtual_device(device: dr.DeviceEntry) -> bool:
    """True for UniFi WLAN / Network Application style non-hardware entries."""
    model = (device.model or "").strip().lower()
    name = (device.name_by_user or device.name or "").strip().lower()
    hay = f"{model} {name}"
    virtual_tokens = (
        "unifi wlan",
        "uniFi wlan",
        "network application",
        "unifi network application",
        "unifi network",
        "wlan",
    )
    # Exact-ish virtual models from the UI
    if model in {"unifi wlan", "unifi network", "unifi network application"}:
        return True
    if name in {"unifi network", "unifi network application"}:
        return True
    if "wlan" in model and "uap" not in model and "u6" not in model and "u7" not in model:
        return True
    if "network application" in hay:
        return True
    return False


def _is_network_device(device: dr.DeviceEntry) -> bool:
    """Prefer UniFi Network hardware over clients and virtual entries."""
    if _is_virtual_device(device):
        return False
    manufacturer = (device.manufacturer or "").lower()
    if any(x in manufacturer for x in ("ubiquiti", "ui.com", "unifi")):
        return True
    for domain, _value in device.identifiers:
        if domain == "unifi":
            return True
    model = (device.model or "").strip()
    if model and model.lower() not in ("", "none", "unknown"):
        return True
    name = (device.name_by_user or device.name or "").lower()
    tokens = (
        "udm",
        "udr",
        "uxg",
        "usg",
        "usw",
        "uap",
        "u6",
        "u7",
        "dream machine",
        "dream router",
        "access point",
        "switch",
        "gateway",
        "cloud gateway",
    )
    return any(t in name for t in tokens)


def _find_restart_buttons(
    hass: HomeAssistant, device_id: str, entity_reg: er.EntityRegistry
) -> dict[str, str | None]:
    """Return soft/hard restart button entity_ids when present."""
    soft: str | None = None
    hard: str | None = None
    generic: str | None = None
    for entity in er.async_entries_for_device(entity_reg, device_id):
        if entity.domain != "button" or entity.disabled:
            continue
        uid = (entity.unique_id or "").lower()
        name = (entity.original_name or entity.name or "").lower()
        blob = f"{uid} {name}"
        if any(t in blob for t in ("power_cycle", "power cycle", "powercycle", "poE cycle", "poe cycle")):
            hard = entity.entity_id
            continue
        if "restart" in blob:
            if any(t in blob for t in ("hard", "force")):
                hard = hard or entity.entity_id
            elif any(t in blob for t in ("soft",)):
                soft = soft or entity.entity_id
            else:
                generic = generic or entity.entity_id
    soft = soft or generic
    return {"soft": soft, "hard": hard, "generic": generic}


def _find_restart_button(
    hass: HomeAssistant, device_id: str, entity_reg: er.EntityRegistry
) -> str | None:
    """Return preferred restart button entity_id."""
    buttons = _find_restart_buttons(hass, device_id, entity_reg)
    return buttons.get("soft") or buttons.get("hard") or buttons.get("generic")


def _pick_restart_entity(
    buttons: dict[str, str | None], mode: str
) -> str | None:
    """Pick soft/hard/auto restart entity."""
    if mode == "hard":
        return buttons.get("hard") or buttons.get("soft") or buttons.get("generic")
    if mode == "soft":
        return buttons.get("soft") or buttons.get("generic") or buttons.get("hard")
    return buttons.get("soft") or buttons.get("generic") or buttons.get("hard")


def _looks_like_ip(value: str) -> bool:
    parts = value.split(".")
    if len(parts) != 4:
        return False
    try:
        return all(0 <= int(p) <= 255 for p in parts)
    except ValueError:
        return False



def _device_site(device: dr.DeviceEntry, hass: HomeAssistant, entity_reg: er.EntityRegistry) -> str | None:
    """Best-effort site name from device labels or entity attributes."""
    # Device via labels / name hints are weak; prefer entity attributes
    for entity in er.async_entries_for_device(entity_reg, device.id):
        if entity.disabled:
            continue
        state = hass.states.get(entity.entity_id)
        if state is None:
            continue
        attrs = state.attributes or {}
        for key in ("site", "site_id", "site_name"):
            val = attrs.get(key)
            if isinstance(val, str) and val.strip():
                return val.strip()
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
        "update_available": False,
    }
    for entity in er.async_entries_for_device(entity_reg, device_id):
        if entity.disabled:
            continue
        state = hass.states.get(entity.entity_id)
        if state is None:
            continue
        uid = (entity.unique_id or "").lower()
        name = (entity.original_name or entity.name or "").lower()
        attrs = state.attributes or {}

        if entity.domain == "device_tracker":
            status["online"] = state.state == "home"
            # Client/device trackers often carry ip on attributes
            for key in ("ip", "ip_address", "host"):
                val = attrs.get(key)
                if isinstance(val, str) and _looks_like_ip(val):
                    status["ip"] = val
                    break

        if entity.domain == "update":
            # Firmware update entity
            if state.state == "on":
                status["update_available"] = True
            installed = attrs.get("installed_version") or attrs.get("installed_version")
            latest = attrs.get("latest_version")
            if installed and not status["firmware"]:
                status["firmware"] = str(installed)
            if latest and installed and str(latest) != str(installed):
                status["update_available"] = True

        if "uptime" in uid or "uptime" in name:
            status["uptime"] = state.state
            # Some uptime sensors expose seconds as a number attribute
            if status["uptime"] in (None, "unknown", "unavailable"):
                if "uptime" in attrs:
                    status["uptime"] = attrs.get("uptime")

        if (
            "firmware" in uid
            or "version" in uid
            or "firmware" in name
            or "version" in name
        ) and entity.domain in ("sensor", "binary_sensor"):
            if state.state not in (None, "unknown", "unavailable", "on", "off"):
                status["firmware"] = state.state

        # IP sensors / attributes
        if status["ip"] is None:
            if "ip" in uid or "ip address" in name or name.endswith(" address"):
                if state.state not in (None, "unknown", "unavailable") and _looks_like_ip(
                    str(state.state)
                ):
                    status["ip"] = str(state.state)
            for key in ("ip", "ip_address", "host", "lan_ip"):
                val = attrs.get(key)
                if isinstance(val, str) and _looks_like_ip(val):
                    status["ip"] = val
                    break

        if "clients" in uid or ("client" in name and entity.domain == "sensor"):
            with contextlib.suppress(TypeError, ValueError):
                status["clients"] = int(float(state.state))

    return status



def _apply_last_restarted(
    devices: list[dict[str, Any]], history_entries: list[dict[str, Any]]
) -> None:
    """Stamp devices with last_restarted from history result rows when present."""
    last_by_id: dict[str, str] = {}
    last_by_name: dict[str, str] = {}
    for entry in history_entries:
        at = entry.get("at")
        if not at:
            continue
        for row in entry.get("results") or []:
            did = row.get("device_id")
            name = (row.get("name") or "").lower()
            if did and did not in last_by_id:
                last_by_id[did] = at
            if name and name not in last_by_name:
                last_by_name[name] = at
    for d in devices:
        at = last_by_id.get(d["device_id"])
        if not at:
            at = last_by_name.get((d.get("name") or "").lower())
        if at:
            d["last_restarted"] = at


@callback
def _build_device_list(hass: HomeAssistant) -> list[dict[str, Any]]:
    """Return UniFi Network hardware devices for the dashboard.

    Optimized to skip client/virtual devices early before expensive
    per-entity scans (avoids websocket timeouts on large UniFi installs).
    """
    device_reg = dr.async_get(hass)
    entity_reg = er.async_get(hass)
    unifi_entry_ids = _unifi_config_entry_ids(hass)
    if not unifi_entry_ids:
        return []

    hide_virtual = True
    settings_obj = hass.data.get(DOMAIN, {}).get("settings")
    if settings_obj is not None:
        with contextlib.suppress(Exception):
            hide_virtual = bool(settings_obj.hide_virtual)

    # Pre-index entities by device_id once (major speedup)
    entities_by_device: dict[str, list[er.RegistryEntry]] = {}
    for entry in entity_reg.entities.values():
        if entry.device_id and not entry.disabled:
            entities_by_device.setdefault(entry.device_id, []).append(entry)

    devices: list[dict[str, Any]] = []
    seen: set[str] = set()

    for device in device_reg.devices.values():
        if device.disabled or device.id in seen:
            continue
        if not device.config_entries & unifi_entry_ids:
            continue

        virtual = _is_virtual_device(device)
        if virtual and hide_virtual:
            continue

        # Cheap network/hardware heuristic before entity scans
        is_hw = _is_network_device(device)
        ents = entities_by_device.get(device.id, [])

        # Quick restart-button scan without full status
        buttons = {"soft": None, "hard": None, "generic": None}
        for entity in ents:
            if entity.domain != "button":
                continue
            uid = (entity.unique_id or "").lower()
            name = (entity.original_name or entity.name or "").lower()
            blob = f"{uid} {name}"
            if any(
                t in blob
                for t in (
                    "power_cycle",
                    "power cycle",
                    "powercycle",
                    "poe cycle",
                )
            ):
                buttons["hard"] = entity.entity_id
            elif "restart" in blob:
                if "hard" in blob or "force" in blob:
                    buttons["hard"] = buttons["hard"] or entity.entity_id
                elif "soft" in blob:
                    buttons["soft"] = buttons["soft"] or entity.entity_id
                else:
                    buttons["generic"] = buttons["generic"] or entity.entity_id

        restart_entity = (
            buttons["soft"] or buttons["generic"] or buttons["hard"]
        )
        if not is_hw and restart_entity is None and not virtual:
            continue

        seen.add(device.id)

        # Status scan only for kept devices
        status: dict[str, Any] = {
            "online": None,
            "uptime": None,
            "firmware": None,
            "ip": None,
            "clients": None,
            "update_available": False,
            "update_entity_id": None,
        }
        site = None
        for entity in ents:
            state = hass.states.get(entity.entity_id)
            if state is None:
                continue
            uid = (entity.unique_id or "").lower()
            name = (entity.original_name or entity.name or "").lower()
            attrs = state.attributes or {}

            if entity.domain == "device_tracker":
                status["online"] = state.state == "home"
            if entity.domain == "update":
                status["update_entity_id"] = entity.entity_id
                if state.state == "on":
                    status["update_available"] = True
                inst = attrs.get("installed_version")
                if inst and not status["firmware"]:
                    status["firmware"] = str(inst)
            if "uptime" in uid or "uptime" in name:
                if state.state not in (None, "unknown", "unavailable"):
                    status["uptime"] = state.state
            if (
                entity.domain in ("sensor", "binary_sensor")
                and (
                    "firmware" in uid
                    or "version" in uid
                    or "firmware" in name
                    or "version" in name
                )
                and state.state not in (None, "unknown", "unavailable", "on", "off")
            ):
                status["firmware"] = state.state
            if status["ip"] is None:
                for key in (
                    "ip",
                    "ip_address",
                    "lan_ip",
                    "ipv4",
                    "host",
                    "address",
                ):
                    val = attrs.get(key)
                    if isinstance(val, str) and _looks_like_ip(val):
                        status["ip"] = val
                        break
                if status["ip"] is None and (
                    "ip" in uid or "ip address" in name
                ):
                    if state.state not in (None, "unknown", "unavailable") and _looks_like_ip(
                        str(state.state)
                    ):
                        status["ip"] = str(state.state)
            if "clients" in uid or (
                "client" in name and entity.domain == "sensor"
            ):
                with contextlib.suppress(TypeError, ValueError):
                    status["clients"] = int(float(state.state))
            if site is None:
                for key in ("site", "site_id", "site_name"):
                    val = attrs.get(key)
                    if isinstance(val, str) and val.strip():
                        site = val.strip()
                        break

        ip = status.get("ip")
        if not ip and device.configuration_url:
            with contextlib.suppress(Exception):
                from urllib.parse import urlparse

                host = urlparse(device.configuration_url).hostname
                if host and _looks_like_ip(host):
                    ip = host

        role = classify_device(device)
        devices.append(
            {
                "device_id": device.id,
                "name": device.name_by_user or device.name or "Unknown",
                "model": device.model or "",
                "manufacturer": device.manufacturer or "Ubiquiti",
                "sw_version": device.sw_version or status.get("firmware") or "",
                "area_id": device.area_id,
                "configuration_url": device.configuration_url,
                "restart_entity_id": restart_entity,
                "restart_soft_entity_id": buttons["soft"] or buttons["generic"],
                "restart_hard_entity_id": buttons["hard"],
                "can_restart": restart_entity is not None,
                "can_hard_restart": buttons["hard"] is not None,
                "role": role,
                "role_label": role_label(role),
                "site": site,
                "virtual": virtual,
                "online": status["online"],
                "uptime": status["uptime"],
                "ip": ip,
                "clients": status["clients"],
                "update_available": bool(status.get("update_available")),
                "update_entity_id": status.get("update_entity_id"),
                "identifiers": [
                    f"{domain}:{value}" for domain, value in device.identifiers
                ],
            }
        )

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



def _default_role_plan(
    devices: list[dict[str, Any]], role_filter: str | None
) -> list[dict[str, Any]]:
    """Build restart plan from role tiers (gateway → switch → AP → other)."""
    by_role: dict[str, list[dict[str, Any]]] = {r: [] for r in RESTART_ORDER}
    for d in devices:
        if not (d.get("can_restart") and d.get("restart_entity_id")):
            continue
        if role_filter and d.get("role") != role_filter:
            continue
        by_role.setdefault(d["role"], []).append(d)
    order = (role_filter,) if role_filter else RESTART_ORDER
    plan: list[dict[str, Any]] = []
    for role in order:
        plan.extend(by_role.get(role) or [])
    return plan


def _build_restart_plan(
    devices: list[dict[str, Any]],
    *,
    role_filter: str | None,
    custom_order: list[str] | None,
) -> list[dict[str, Any]]:
    """Build ordered restart plan.

    When custom_order is set (and no role_filter), devices are sorted by that
    list of device_ids. Unknown/new restartable devices are appended in the
    default role order. Role filter always uses role tiers only.
    """
    restartable = [
        d
        for d in devices
        if d.get("can_restart") and d.get("restart_entity_id")
    ]
    if role_filter:
        return [d for d in _default_role_plan(devices, role_filter)]

    if not custom_order:
        return _default_role_plan(devices, None)

    by_id = {d["device_id"]: d for d in restartable}
    plan: list[dict[str, Any]] = []
    seen: set[str] = set()
    for device_id in custom_order:
        device = by_id.get(device_id)
        if device and device_id not in seen:
            plan.append(device)
            seen.add(device_id)
    # Append any new restartable devices not in the saved order
    for device in _default_role_plan(devices, None):
        if device["device_id"] not in seen:
            plan.append(device)
            seen.add(device["device_id"])
    return plan


async def async_ordered_restart(
    hass: HomeAssistant,
    *,
    role_filter: str | None = None,
    notify: bool = True,
) -> dict[str, Any]:
    """Restart UniFi devices in order: gateway → switch → AP.

    Publishes live progress to hass.data and fires events for the panel.
    """
    settings = await async_get_settings_manager(hass)
    delay_devices = settings.delay_between_devices
    delay_roles = settings.delay_between_roles
    custom_order = settings.restart_order
    excluded = settings.excluded_device_ids
    skip_offline = settings.skip_offline
    device_delays = settings.device_delays
    restart_mode = settings.restart_mode

    devices = _build_device_list(hass)
    # Apply exclusions
    devices = [d for d in devices if d["device_id"] not in excluded]
    plan = _build_restart_plan(
        devices, role_filter=role_filter, custom_order=custom_order
    )
    # Resolve restart entity by mode
    for d in plan:
        buttons = {
            "soft": d.get("restart_soft_entity_id"),
            "hard": d.get("restart_hard_entity_id"),
            "generic": d.get("restart_entity_id"),
        }
        d["restart_entity_id"] = _pick_restart_entity(buttons, restart_mode)

    total = len(plan)
    results: list[dict[str, Any]] = []

    def _set_progress(**kwargs: Any) -> None:
        progress = {
            "running": True,
            "role_filter": role_filter,
            "total": total,
            "index": 0,
            "current_name": None,
            "current_role": None,
            "current_device_id": None,
            "phase": "starting",
            "completed": [],
            "failed": [],
            **kwargs,
        }
        hass.data.setdefault(DOMAIN, {})["restart_progress"] = progress
        hass.bus.async_fire(EVENT_RESTART_PROGRESS, progress)

    hass.data.setdefault(DOMAIN, {})["cancel_restart"] = False
    _set_progress(phase="starting", index=0)

    if notify:
        persistent_notification.async_create(
            hass,
            "Ordered UniFi restart started"
            + (f" (role: {role_filter})" if role_filter else "")
            + f" — {total} device(s).",
            title="UniFi Mgmt",
            notification_id=f"{DOMAIN}_restart_all",
        )

    step = 0
    for i, device in enumerate(plan):
        if hass.data.get(DOMAIN, {}).get("cancel_restart"):
            _set_progress(
                phase="cancelled",
                index=step,
                running=True,
                completed=[
                    r
                    for r in results
                    if r["status"] in ("restart_requested", "skipped_offline")
                ],
                failed=[r for r in results if r["status"] == "failed"],
            )
            break
        step += 1
        role = device.get("role") or "other"
        entity_id = device.get("restart_entity_id")
        if skip_offline and device.get("online") is False:
            results.append(
                {
                    "device_id": device["device_id"],
                    "name": device["name"],
                    "role": role,
                    "status": "skipped_offline",
                }
            )
            _set_progress(
                phase="restarting",
                index=step,
                current_name=device["name"],
                current_role=role,
                current_device_id=device["device_id"],
                completed=[
                    r
                    for r in results
                    if r["status"] in ("restart_requested", "skipped_offline")
                ],
                failed=[r for r in results if r["status"] == "failed"],
            )
            continue
        if not entity_id:
            results.append(
                {
                    "device_id": device["device_id"],
                    "name": device["name"],
                    "role": role,
                    "status": "skipped_no_button",
                }
            )
            continue
        _set_progress(
            phase="restarting",
            index=step,
            current_name=device["name"],
            current_role=role,
            current_device_id=device["device_id"],
            completed=[r for r in results if r["status"] == "restart_requested"],
            failed=[r for r in results if r["status"] == "failed"],
        )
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
                "Ordered restart (%s/%s): %s (%s) → %s",
                step,
                total,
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
        _set_progress(
            phase="restarting",
            index=step,
            current_name=device["name"],
            current_role=role,
            current_device_id=device["device_id"],
            completed=[r for r in results if r["status"] == "restart_requested"],
            failed=[r for r in results if r["status"] == "failed"],
        )
        if i >= len(plan) - 1:
            continue
        next_role = plan[i + 1].get("role") or "other"
        # Extra pause when the next device is a different role tier
        if next_role != role and delay_roles:
            _set_progress(
                phase="waiting_tier",
                index=step,
                current_role=role,
                wait_seconds=delay_roles,
                completed=[r for r in results if r["status"] == "restart_requested"],
                failed=[r for r in results if r["status"] == "failed"],
            )
            await asyncio.sleep(delay_roles)
        else:
            extra = int(device_delays.get(device["device_id"], 0) or 0)
            wait = delay_devices + extra
            if wait:
                _set_progress(
                    phase="waiting_device",
                    index=step,
                    current_name=device["name"],
                    current_role=role,
                    wait_seconds=wait,
                    completed=[
                        r
                        for r in results
                        if r["status"] == "restart_requested"
                    ],
                    failed=[r for r in results if r["status"] == "failed"],
                )
                await asyncio.sleep(wait)

    try:
        mgr = await async_get_schedule_manager(hass)
        await mgr.async_mark_ran()
    except Exception:  # noqa: BLE001
        _LOGGER.debug("Could not mark ordered restart as ran", exc_info=True)

    restarted = len([r for r in results if r["status"] == "restart_requested"])
    failed = len([r for r in results if r["status"] == "failed"])
    summary = {
        "status": "completed",
        "role_filter": role_filter,
        "restarted": restarted,
        "failed": failed,
        "results": results,
    }

    try:
        hist = await async_get_history_manager(hass)
        await hist.async_add(summary)
    except Exception:  # noqa: BLE001
        _LOGGER.debug("Could not record restart history", exc_info=True)

    final_progress = {
        "running": False,
        "role_filter": role_filter,
        "total": total,
        "index": total,
        "phase": ("cancelled" if hass.data.get(DOMAIN, {}).get("cancel_restart") else "done"),
        "current_name": None,
        "current_role": None,
        "completed": [r for r in results if r["status"] == "restart_requested"],
        "failed": [r for r in results if r["status"] == "failed"],
        "summary": summary,
    }
    hass.data.setdefault(DOMAIN, {})["restart_progress"] = final_progress
    hass.bus.async_fire(EVENT_RESTART_PROGRESS, final_progress)
    hass.bus.async_fire(EVENT_RESTART_FINISHED, summary)

    if notify:
        msg = f"Ordered restart finished: {restarted} requested"
        if failed:
            msg += f", {failed} failed"
        if role_filter:
            msg += f" (role: {role_filter})"
        persistent_notification.async_create(
            hass,
            msg + ".",
            title="UniFi Mgmt",
            notification_id=f"{DOMAIN}_restart_all",
        )

    return summary


@websocket_api.websocket_command(
    {
        vol.Required("type"): WS_GET_DEVICES,
        vol.Optional("force", default=False): bool,
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def websocket_get_devices(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Return UniFi devices quickly; fall back to cache on errors/timeouts."""
    force = bool(msg.get("force"))
    cached = get_cache(hass)

    def _build() -> list[dict[str, Any]]:
        return _build_device_list(hass)

    try:
        # Build is sync/CPU-bound over registries — keep it tight
        devices = _build()
    except Exception as err:  # noqa: BLE001
        _LOGGER.exception("device list build failed")
        if cached and cached.get("devices") is not None:
            connection.send_result(
                msg["id"],
                {
                    "devices": cached["devices"],
                    "cached": True,
                    "stale": True,
                    "cache_age": cache_age_seconds(cached),
                    "error": str(err),
                },
            )
            return
        connection.send_error(msg["id"], "devices_failed", str(err))
        return

    # History stamp is best-effort and must not block the response
    try:
        hist_mgr = hass.data.get(DOMAIN, {}).get("history")
        if hist_mgr is not None:
            _apply_last_restarted(devices, hist_mgr.entries)
    except Exception:  # noqa: BLE001
        pass

    record = set_cache(hass, devices)
    device_reg = dr.async_get(hass)
    unifi_ids = _unifi_config_entry_ids(hass)
    linked = sum(
        1
        for d in device_reg.devices.values()
        if d.config_entries & unifi_ids and not d.disabled
    )
    connection.send_result(
        msg["id"],
        {
            "devices": devices,
            "cached": False,
            "stale": False,
            "cache_age": 0,
            "fingerprint": record["fingerprint"],
            "forced": force,
            "debug": {
                "unifi_entry_count": len(unifi_ids),
                "unifi_linked_devices": linked,
                "shown": len(devices),
            },
        },
    )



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


@websocket_api.websocket_command(
    {
        vol.Required("type"): WS_RESTART_ALL,
        vol.Optional("role"): vol.In(list(RESTART_ORDER)),
        vol.Optional("notify", default=True): bool,
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def websocket_restart_all(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Restart UniFi network devices in order (optionally one role)."""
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
        summary = await async_ordered_restart(
            hass,
            role_filter=msg.get("role"),
            notify=msg.get("notify", True),
        )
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
    try:
        mgr = await async_get_schedule_manager(hass)
        connection.send_result(msg["id"], {"schedule": mgr.data})
    except Exception as err:  # noqa: BLE001
        _LOGGER.exception("schedule load failed")
        connection.send_result(
            msg["id"],
            {
                "schedule": {
                    "enabled": False,
                    "frequency": "off",
                    "weekday": 6,
                    "day_of_month": 1,
                    "month": 1,
                    "hour": 3,
                    "minute": 0,
                    "last_run": None,
                    "next_run": None,
                },
                "error": str(err),
            },
        )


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



@websocket_api.websocket_command({vol.Required("type"): WS_GET_HISTORY})
@websocket_api.require_admin
@websocket_api.async_response
async def websocket_get_history(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Return recent ordered-restart history."""
    try:
        hist = await async_get_history_manager(hass)
        connection.send_result(msg["id"], {"history": hist.entries})
    except Exception as err:  # noqa: BLE001
        _LOGGER.exception("history load failed")
        connection.send_result(msg["id"], {"history": [], "error": str(err)})


@websocket_api.websocket_command({vol.Required("type"): WS_GET_SETTINGS})
@websocket_api.require_admin
@websocket_api.async_response
async def websocket_get_settings(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Return panel settings (delays)."""
    try:
        mgr = await async_get_settings_manager(hass)
        connection.send_result(msg["id"], {"settings": mgr.data})
    except Exception as err:  # noqa: BLE001
        _LOGGER.exception("settings load failed")
        connection.send_result(
            msg["id"],
            {
                "settings": {
                    "delay_between_devices": 5,
                    "delay_between_roles": 30,
                    "gateway_offline_notify": True,
                    "restart_order": [],
                    "excluded_device_ids": [],
                    "skip_offline": True,
                    "device_delays": {},
                    "restart_mode": "auto",
                    "hide_virtual": True,
                },
                "error": str(err),
            },
        )


@websocket_api.websocket_command(
    {
        vol.Required("type"): WS_SET_SETTINGS,
        vol.Optional("delay_between_devices"): vol.All(
            vol.Coerce(int), vol.Range(min=0, max=120)
        ),
        vol.Optional("delay_between_roles"): vol.All(
            vol.Coerce(int), vol.Range(min=0, max=600)
        ),
        vol.Optional("gateway_offline_notify"): bool,
        vol.Optional("restart_order"): [str],
        vol.Optional("excluded_device_ids"): [str],
        vol.Optional("skip_offline"): bool,
        vol.Optional("device_delays"): dict,
        vol.Optional("restart_mode"): vol.In(["auto", "soft", "hard"]),
        vol.Optional("hide_virtual"): bool,
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def websocket_set_settings(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Update panel settings."""
    mgr = await async_get_settings_manager(hass)
    updates = {
        k: msg[k]
        for k in (
            "delay_between_devices",
            "delay_between_roles",
            "gateway_offline_notify",
            "restart_order",
            "excluded_device_ids",
            "skip_offline",
            "device_delays",
            "restart_mode",
            "hide_virtual",
        )
        if k in msg
    }
    data = await mgr.async_update(updates)
    connection.send_result(msg["id"], {"settings": data})


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/panel/dry_run",
        vol.Optional("role"): vol.In(list(RESTART_ORDER)),
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def websocket_dry_run(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Preview ordered restart without pressing any buttons."""
    role_filter = msg.get("role")
    devices = _build_device_list(hass)
    settings = await async_get_settings_manager(hass)
    raw_plan = _build_restart_plan(
        devices,
        role_filter=role_filter,
        custom_order=settings.restart_order,
    )
    excluded = settings.excluded_device_ids
    plan = []
    for device in raw_plan:
        status = "will_restart"
        note = None
        if device["device_id"] in excluded:
            status = "excluded"
            note = "excluded from ordered runs"
        elif settings.skip_offline and device.get("online") is False:
            status = "skipped_offline"
            note = "offline"
        elif not device.get("restart_entity_id"):
            status = "no_button"
            note = "no restart button"
        plan.append(
            {
                "device_id": device["device_id"],
                "name": device["name"],
                "role": device.get("role"),
                "role_label": device.get("role_label"),
                "restart_entity_id": device.get("restart_entity_id"),
                "online": device.get("online"),
                "status": status,
                "note": note,
            }
        )
    connection.send_result(
        msg["id"],
        {
            "plan": plan,
            "count": len(plan),
            "will_restart": len([p for p in plan if p["status"] == "will_restart"]),
            "role_filter": role_filter,
            "custom_order": bool(settings.restart_order) and not role_filter,
            "skip_offline": settings.skip_offline,
            "restart_mode": settings.restart_mode,
            "delay_between_devices": settings.delay_between_devices,
            "delay_between_roles": settings.delay_between_roles,
        },
    )



@websocket_api.websocket_command({vol.Required("type"): WS_RESTART_PROGRESS})
@websocket_api.require_admin
@websocket_api.async_response
async def websocket_restart_progress(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Return current ordered-restart progress, if any."""
    progress = hass.data.get(DOMAIN, {}).get("restart_progress") or {
        "running": False,
        "phase": "idle",
        "total": 0,
        "index": 0,
    }
    connection.send_result(msg["id"], {"progress": progress})



@websocket_api.websocket_command({vol.Required("type"): WS_CANCEL_RESTART})
@websocket_api.require_admin
@websocket_api.async_response
async def websocket_cancel_restart(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Request cancel of the in-progress ordered restart after the current device."""
    domain_data = hass.data.setdefault(DOMAIN, {})
    if not domain_data.get("restart_all_running"):
        connection.send_result(
            msg["id"], {"status": "idle", "message": "No ordered restart running"}
        )
        return
    domain_data["cancel_restart"] = True
    progress = domain_data.get("restart_progress") or {}
    progress = {**progress, "phase": "cancelling", "cancel_requested": True}
    domain_data["restart_progress"] = progress
    hass.bus.async_fire(EVENT_RESTART_PROGRESS, progress)
    connection.send_result(
        msg["id"],
        {
            "status": "cancelling",
            "message": "Will stop after the current device finishes",
        },
    )


@websocket_api.websocket_command({vol.Required("type"): WS_EXPORT_DEVICES})
@websocket_api.require_admin
@websocket_api.async_response
async def websocket_export_devices(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Return device inventory as CSV text."""
    import csv
    import io

    devices = _build_device_list(hass)
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        [
            "name",
            "model",
            "role",
            "site",
            "ip",
            "firmware",
            "online",
            "clients",
            "can_restart",
            "update_available",
            "device_id",
        ]
    )
    for d in devices:
        writer.writerow(
            [
                d.get("name"),
                d.get("model"),
                d.get("role"),
                d.get("site"),
                d.get("ip"),
                d.get("sw_version"),
                d.get("online"),
                d.get("clients"),
                d.get("can_restart"),
                d.get("update_available"),
                d.get("device_id"),
            ]
        )
    connection.send_result(msg["id"], {"csv": buf.getvalue(), "count": len(devices)})



@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/panel/install_update",
        vol.Required("device_id"): str,
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def websocket_install_update(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Install firmware update for a UniFi device if an update entity exists."""
    device_id = msg["device_id"]
    devices = _build_device_list(hass)
    match = next((d for d in devices if d["device_id"] == device_id), None)
    if match is None:
        connection.send_error(msg["id"], "not_found", "Device not found")
        return
    entity_id = match.get("update_entity_id")
    if not entity_id:
        connection.send_error(
            msg["id"], "no_update", "No update entity for this device"
        )
        return
    try:
        await hass.services.async_call(
            "update",
            "install",
            {"entity_id": entity_id},
            blocking=False,
        )
    except Exception as err:  # noqa: BLE001
        connection.send_error(msg["id"], "update_failed", str(err))
        return
    connection.send_result(
        msg["id"],
        {"device_id": device_id, "entity_id": entity_id, "status": "install_requested"},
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

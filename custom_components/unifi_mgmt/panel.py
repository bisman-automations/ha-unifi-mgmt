"""Admin-only sidebar panel for UniFi Network devices."""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
from collections.abc import Callable
from pathlib import Path
from typing import Any

import voluptuous as vol
from homeassistant.components import (
    frontend,
    panel_custom,
    websocket_api,
)
from homeassistant.components.http import StaticPathConfig
from homeassistant.core import HomeAssistant, State, callback
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import issue_registry as ir
from homeassistant.util import dt as dt_util

from . import network_monitor
from .alerts import async_alert, notify_services
from .cache import cache_age_seconds, get_cache, set_cache
from .const import (
    DOMAIN,
    EVENT_RESTART_FINISHED,
    EVENT_RESTART_PROGRESS,
    ISSUE_NO_RESTART_BUTTON,
    ISSUE_SCHEDULED_RUN,
    KIND_RESTART,
    KIND_UPDATE,
    PANEL_COMPONENT,
    PANEL_URL_PATH,
    RESTART_ORDER,
    ROLE_AP,
    SOURCE_MANUAL,
    SOURCE_SCHEDULE,
    STATIC_URL,
    UNIFI_DOMAIN,
    WS_CANCEL_RESTART,
    WS_EXPORT_DEVICES,
    WS_GET_CLIENTS,
    WS_GET_DEVICES,
    WS_GET_HISTORY,
    WS_GET_NETWORK,
    WS_GET_SCHEDULE,
    WS_GET_SETTINGS,
    WS_NETWORK_PRESS,
    WS_POWER_CYCLE_PORT,
    WS_RESTART_ALL,
    WS_RESTART_DEVICE,
    WS_RESTART_PROGRESS,
    WS_SET_SCHEDULE,
    WS_SET_SETTINGS,
    WS_UPDATE_ALL,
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
    websocket_api.async_register_command(hass, websocket_update_all)
    websocket_api.async_register_command(hass, websocket_power_cycle_port)
    websocket_api.async_register_command(hass, websocket_get_clients)
    websocket_api.async_register_command(hass, websocket_get_network)
    websocket_api.async_register_command(hass, websocket_network_press)
    hass.data[_API_REGISTERED] = True


def _unifi_config_entry_ids(hass: HomeAssistant) -> set[str]:
    """Return config entry IDs that belong to the official UniFi integration."""
    return {
        entry.entry_id
        for entry in hass.config_entries.async_entries()
        if entry.domain == UNIFI_DOMAIN
    }


def _device_entry_ids(device: dr.DeviceEntry) -> set[str]:
    """The config entries a device belongs to.

    Home Assistant 2026.8 gave every device one ``config_entry_id``; reading
    ``config_entries`` is deprecated from 2026.10. Objects without it (test
    stand-ins) fall back to the set.
    """
    entry_id = getattr(device, "config_entry_id", None)
    if entry_id:
        return {entry_id}
    return set(getattr(device, "config_entries", ()) or ())


def _unifi_devices(hass: HomeAssistant) -> list[dr.DeviceEntry]:
    """Every device registered by a UniFi Network config entry, once each."""
    device_reg = dr.async_get(hass)
    found: dict[str, dr.DeviceEntry] = {}
    for entry_id in _unifi_config_entry_ids(hass):
        for device in dr.async_entries_for_config_entry(device_reg, entry_id):
            found.setdefault(device.id, device)
    return list(found.values())


def _is_unifi_device(hass: HomeAssistant, device: dr.DeviceEntry) -> bool:
    return bool(_device_entry_ids(device) & _unifi_config_entry_ids(hass))


def _is_virtual_device(device: dr.DeviceEntry) -> bool:
    """True for UniFi WLAN / Network Application style non-hardware entries."""
    model = (device.model or "").strip().lower()
    name = (device.name_by_user or device.name or "").strip().lower()
    hay = f"{model} {name}"
    # Exact-ish virtual models from the UI
    if model in {"unifi wlan", "unifi network", "unifi network application"}:
        return True
    if name in {"unifi network", "unifi network application"}:
        return True
    if (
        "wlan" in model
        and "uap" not in model
        and "u6" not in model
        and "u7" not in model
    ):
        return True
    return "network application" in hay


def _is_network_device(device: dr.DeviceEntry) -> bool:
    """True for UniFi Network hardware, false for clients and virtual entries.

    The UniFi integration registers its hardware with Ubiquiti as the
    manufacturer and a model. Clients (a light switch, a phone) get only a
    MAC and the vendor from it, so the device name is never trusted: a
    client called "Front Light Switch" is not a UniFi switch.
    """
    if _is_virtual_device(device):
        return False
    manufacturer = (device.manufacturer or "").lower()
    if any(x in manufacturer for x in ("ubiquiti", "ui.com", "unifi")):
        return True
    for domain, _value in device.identifiers:
        if domain == "unifi":
            return True
    model = (device.model or "").strip()
    return bool(model) and model.lower() not in ("none", "unknown")


_POWER_CYCLE_TOKENS = ("power_cycle", "power cycle", "powercycle", "poe cycle")


def _is_power_cycle(blob: str) -> bool:
    """A PoE port power-cycle button (it restarts what's on the port)."""
    return any(t in blob for t in _POWER_CYCLE_TOKENS)


def _port_name(entity: er.RegistryEntry) -> str:
    """'Port 3' from a 'Port 3 PoE power cycle' button."""
    name = (entity.name or entity.original_name or "").strip()
    lowered = name.lower()
    for suffix in (" poe power cycle", " power cycle", " poe cycle"):
        if lowered.endswith(suffix):
            return name[: -len(suffix)].strip() or name
    return name or entity.entity_id


def _port_sort_key(port: dict[str, str]) -> tuple:
    """Port 2 before Port 10."""
    digits = "".join(c if c.isdigit() else " " for c in port["name"]).split()
    return (int(digits[0]) if digits else 10**6, port["name"].lower())


def _scan_buttons(
    entities: list[er.RegistryEntry],
) -> tuple[dict[str, str | None], list[dict[str, str]]]:
    """Restart buttons (soft/hard/generic) and PoE port power-cycle buttons.

    The UniFi integration puts a switch's per-port power-cycle buttons on the
    switch itself. Those restart what's plugged into a port, never the switch,
    so they are listed as ports and never used as the switch's restart.
    """
    buttons: dict[str, str | None] = {"soft": None, "hard": None, "generic": None}
    ports: list[dict[str, str]] = []
    for entity in entities:
        if entity.domain != "button" or entity.disabled:
            continue
        uid = (entity.unique_id or "").lower()
        name = (entity.original_name or entity.name or "").lower()
        blob = f"{uid} {name}"
        if _is_power_cycle(blob):
            ports.append({"entity_id": entity.entity_id, "name": _port_name(entity)})
            continue
        if "restart" in blob:
            if any(t in blob for t in ("hard", "force")):
                buttons["hard"] = buttons["hard"] or entity.entity_id
            elif "soft" in blob:
                buttons["soft"] = buttons["soft"] or entity.entity_id
            else:
                buttons["generic"] = buttons["generic"] or entity.entity_id
    ports.sort(key=_port_sort_key)
    return buttons, ports


def _find_restart_buttons(
    hass: HomeAssistant, device_id: str, entity_reg: er.EntityRegistry
) -> dict[str, str | None]:
    """Return soft/hard restart button entity_ids when present."""
    buttons, _ports = _scan_buttons(er.async_entries_for_device(entity_reg, device_id))
    buttons["soft"] = buttons["soft"] or buttons["generic"]
    return buttons


def _find_restart_button(
    hass: HomeAssistant, device_id: str, entity_reg: er.EntityRegistry
) -> str | None:
    """Return preferred restart button entity_id."""
    buttons = _find_restart_buttons(hass, device_id, entity_reg)
    return buttons.get("soft") or buttons.get("hard") or buttons.get("generic")


def _pick_restart_entity(buttons: dict[str, str | None], mode: str) -> str | None:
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


def _trackers_by_mac(hass: HomeAssistant) -> dict[str, State]:
    """Every device tracker that reports a MAC, by formatted MAC."""
    found: dict[str, State] = {}
    for state in hass.states.async_all("device_tracker"):
        mac = state.attributes.get("mac")
        if isinstance(mac, str):
            found[dr.format_mac(mac)] = state
    return found


def _device_macs(device: dr.DeviceEntry) -> list[str]:
    return [
        dr.format_mac(value)
        for kind, value in device.connections
        if kind == dr.CONNECTION_NETWORK_MAC
    ]


@callback
def _build_device_list(hass: HomeAssistant) -> list[dict[str, Any]]:
    """Return UniFi Network hardware devices for the dashboard.

    Optimized to skip client/virtual devices early before expensive
    per-entity scans (avoids websocket timeouts on large UniFi installs).
    """
    entity_reg = er.async_get(hass)
    if not _unifi_config_entry_ids(hass):
        return []

    hide_virtual = True
    settings_obj = hass.data.get(DOMAIN, {}).get("settings")
    if settings_obj is not None:
        with contextlib.suppress(Exception):
            hide_virtual = bool(settings_obj.hide_virtual)

    devices: list[dict[str, Any]] = []
    seen: set[str] = set()
    trackers_by_mac = _trackers_by_mac(hass)

    for device in _unifi_devices(hass):
        if device.disabled or device.id in seen:
            continue

        virtual = _is_virtual_device(device)
        if virtual and hide_virtual:
            continue

        # Cheap network/hardware heuristic before entity scans
        is_hw = _is_network_device(device)
        ents = [
            entity
            for entity in er.async_entries_for_device(entity_reg, device.id)
            if not entity.disabled
        ]

        buttons, poe_ports = _scan_buttons(ents)
        restart_entity = buttons["soft"] or buttons["generic"] or buttons["hard"]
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
            "tracker_entity_id": None,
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
                status["tracker_entity_id"] = entity.entity_id
            if entity.domain == "update":
                status["update_entity_id"] = entity.entity_id
                if state.state == "on":
                    status["update_available"] = True
                inst = attrs.get("installed_version")
                if inst and not status["firmware"]:
                    status["firmware"] = str(inst)
            if ("uptime" in uid or "uptime" in name) and state.state not in (
                None,
                "unknown",
                "unavailable",
            ):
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
                if (
                    status["ip"] is None
                    and ("ip" in uid or "ip address" in name)
                    and _looks_like_ip(str(state.state))
                ):
                    status["ip"] = str(state.state)
            if "clients" in uid or ("client" in name and entity.domain == "sensor"):
                with contextlib.suppress(TypeError, ValueError):
                    status["clients"] = int(float(state.state))
            if site is None:
                for key in ("site", "site_id", "site_name"):
                    val = attrs.get(key)
                    if isinstance(val, str) and val.strip():
                        site = val.strip()
                        break

        # The UniFi device tracker can sit on another device entry;
        # match it by the MAC address the device registered.
        mac_tracker = next(
            (
                trackers_by_mac[mac]
                for mac in _device_macs(device)
                if mac in trackers_by_mac
            ),
            None,
        )
        if mac_tracker is not None and status["tracker_entity_id"] is None:
            status["tracker_entity_id"] = mac_tracker.entity_id
            status["online"] = mac_tracker.state == "home"
        ip = status.get("ip")
        if not ip and mac_tracker is not None:
            tracked_ip = mac_tracker.attributes.get("ip")
            if isinstance(tracked_ip, str) and _looks_like_ip(tracked_ip):
                ip = tracked_ip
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
                "tracker_entity_id": status["tracker_entity_id"],
                "mac": next(iter(_device_macs(device)), None),
                "poe_ports": poe_ports,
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


@callback
def _build_client_list(
    hass: HomeAssistant, hardware: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """Everything the UniFi integration tracks that isn't UniFi hardware.

    Phones, laptops, smart plugs, light switches: each UniFi client device
    tracker, with where it's connected (the access point, by its MAC) and
    the Wi-Fi network. A disconnected client only reports its MAC and name.
    """
    entity_reg = er.async_get(hass)
    device_reg = dr.async_get(hass)
    hardware_by_mac = {d["mac"]: d for d in hardware if d.get("mac")}
    clients: list[dict[str, Any]] = []
    seen: set[str] = set()
    for entry_id in _unifi_config_entry_ids(hass):
        for entity in er.async_entries_for_config_entry(entity_reg, entry_id):
            if entity.domain != "device_tracker" or entity.disabled:
                continue
            state = hass.states.get(entity.entity_id)
            attrs = state.attributes if state is not None else {}
            raw_mac = attrs.get("mac") or (entity.unique_id or "").rsplit("-", 1)[-1]
            if not isinstance(raw_mac, str) or raw_mac.count(":") != 5:
                continue
            mac = dr.format_mac(raw_mac)
            if mac in hardware_by_mac or mac in seen:
                continue
            seen.add(mac)
            online = state is not None and state.state == "home"
            device = device_reg.async_get_device(
                connections={(dr.CONNECTION_NETWORK_MAC, mac)}
            )
            ap_mac = attrs.get("ap_mac")
            via = (
                hardware_by_mac.get(dr.format_mac(ap_mac))
                if isinstance(ap_mac, str)
                else None
            )
            essid = attrs.get("essid") if online else None
            ip = attrs.get("ip") if online else None
            name = (
                ((device.name_by_user or device.name) if device is not None else None)
                or (state.name if state is not None else None)
                or attrs.get("name")
                or mac
            )
            clients.append(
                {
                    "entity_id": entity.entity_id,
                    "device_id": device.id if device is not None else None,
                    "name": name,
                    "mac": mac,
                    "ip": ip if isinstance(ip, str) and _looks_like_ip(ip) else None,
                    "online": online if state is not None else None,
                    "wired": (not essid and not ap_mac) if online else None,
                    "essid": essid,
                    "connected_to": via["name"] if via else None,
                    "connected_to_device_id": via["device_id"] if via else None,
                    "manufacturer": attrs.get("oui")
                    or (device.manufacturer if device is not None else None),
                    "vlan": attrs.get("vlan") if online else None,
                    "guest": bool(attrs.get("is_guest")) if online else None,
                }
            )
    clients.sort(key=lambda c: (0 if c["online"] else 1, c["name"].lower()))
    return clients


async def _press_restart(hass: HomeAssistant, entity_id: str) -> None:
    """Press a single restart button entity."""
    await hass.services.async_call(
        "button",
        "press",
        {"entity_id": entity_id},
        blocking=True,
    )


def _can_restart(device: dict[str, Any]) -> bool:
    return bool(device.get("can_restart") and device.get("restart_entity_id"))


def _can_update(device: dict[str, Any]) -> bool:
    return bool(device.get("update_available") and device.get("update_entity_id"))


def _default_role_plan(
    devices: list[dict[str, Any]],
    role_filter: str | None,
    eligible: Callable[[dict[str, Any]], bool] = _can_restart,
) -> list[dict[str, Any]]:
    """Build the plan from role tiers (gateway → switch → AP → other)."""
    by_role: dict[str, list[dict[str, Any]]] = {r: [] for r in RESTART_ORDER}
    for d in devices:
        if not eligible(d):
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
    eligible: Callable[[dict[str, Any]], bool] = _can_restart,
) -> list[dict[str, Any]]:
    """Build the ordered plan.

    When custom_order is set (and no role_filter), devices are sorted by that
    list of device_ids. Unknown/new devices are appended in the default role
    order. Role filter always uses role tiers only.
    """
    if role_filter:
        return list(_default_role_plan(devices, role_filter, eligible))

    if not custom_order:
        return _default_role_plan(devices, None, eligible)

    by_id = {d["device_id"]: d for d in devices if eligible(d)}
    plan: list[dict[str, Any]] = []
    seen: set[str] = set()
    for device_id in custom_order:
        device = by_id.get(device_id)
        if device and device_id not in seen:
            plan.append(device)
            seen.add(device_id)
    # Append any new devices not in the saved order
    for device in _default_role_plan(devices, None, eligible):
        if device["device_id"] not in seen:
            plan.append(device)
            seen.add(device["device_id"])
    return plan


def _is_busy(device: dict[str, Any], limit: int) -> bool:
    """An access point with more clients than the limit (0: never busy)."""
    clients = device.get("clients")
    return (
        limit > 0
        and device.get("role") == ROLE_AP
        and isinstance(clients, int)
        and clients > limit
    )


# How often a run checks whether a device is back, and how long it gives a
# device to go offline after the restart before assuming it already came back.
ONLINE_POLL_SECONDS = 5.0
GO_OFFLINE_GRACE_SECONDS = 90.0


async def _async_wait_until_back(
    hass: HomeAssistant, tracker_entity_id: str | None, timeout: int
) -> bool | None:
    """Wait for a restarted device to drop off and come back online.

    True once it's back, False when it isn't back within ``timeout`` seconds,
    None when there's no device tracker to tell (the run just goes on).
    """
    if not tracker_entity_id or hass.states.get(tracker_entity_id) is None:
        return None

    def _home() -> bool:
        state = hass.states.get(tracker_entity_id)
        return state is not None and state.state == "home"

    loop = asyncio.get_running_loop()
    deadline = loop.time() + timeout
    # A restart takes a moment to show: wait for the device to drop off first
    # so it isn't counted as back before it even went away.
    went_away = not _home()
    grace = loop.time() + min(GO_OFFLINE_GRACE_SECONDS, timeout)
    while not went_away and loop.time() < grace:
        await asyncio.sleep(ONLINE_POLL_SECONDS)
        went_away = not _home()
    if not went_away:
        return True
    while loop.time() < deadline:
        if _home():
            return True
        await asyncio.sleep(ONLINE_POLL_SECONDS)
    return _home()


@callback
def _build_client_list(
    hass: HomeAssistant, hardware: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """Everything the UniFi integration tracks that isn't UniFi hardware.

    Phones, laptops, smart plugs, light switches: each UniFi client device
    tracker, with where it's connected (the access point, by its MAC) and
    the Wi-Fi network. A disconnected client only reports its MAC and name.
    """
    entity_reg = er.async_get(hass)
    device_reg = dr.async_get(hass)
    hardware_by_mac = {d["mac"]: d for d in hardware if d.get("mac")}
    clients: list[dict[str, Any]] = []
    seen: set[str] = set()
    for entry_id in _unifi_config_entry_ids(hass):
        for entity in er.async_entries_for_config_entry(entity_reg, entry_id):
            if entity.domain != "device_tracker" or entity.disabled:
                continue
            state = hass.states.get(entity.entity_id)
            attrs = state.attributes if state is not None else {}
            raw_mac = attrs.get("mac") or (entity.unique_id or "").rsplit("-", 1)[-1]
            if not isinstance(raw_mac, str) or raw_mac.count(":") != 5:
                continue
            mac = dr.format_mac(raw_mac)
            if mac in hardware_by_mac or mac in seen:
                continue
            seen.add(mac)
            online = state is not None and state.state == "home"
            device = device_reg.async_get_device(
                connections={(dr.CONNECTION_NETWORK_MAC, mac)}
            )
            ap_mac = attrs.get("ap_mac")
            via = (
                hardware_by_mac.get(dr.format_mac(ap_mac))
                if isinstance(ap_mac, str)
                else None
            )
            essid = attrs.get("essid") if online else None
            ip = attrs.get("ip") if online else None
            name = (
                ((device.name_by_user or device.name) if device is not None else None)
                or (state.name if state is not None else None)
                or attrs.get("name")
                or mac
            )
            clients.append(
                {
                    "entity_id": entity.entity_id,
                    "device_id": device.id if device is not None else None,
                    "name": name,
                    "mac": mac,
                    "ip": ip if isinstance(ip, str) and _looks_like_ip(ip) else None,
                    "online": online if state is not None else None,
                    "wired": (not essid and not ap_mac) if online else None,
                    "essid": essid,
                    "connected_to": via["name"] if via else None,
                    "connected_to_device_id": via["device_id"] if via else None,
                    "manufacturer": attrs.get("oui")
                    or (device.manufacturer if device is not None else None),
                    "vlan": attrs.get("vlan") if online else None,
                    "guest": bool(attrs.get("is_guest")) if online else None,
                }
            )
    clients.sort(key=lambda c: (0 if c["online"] else 1, c["name"].lower()))
    return clients


async def _press_restart(hass: HomeAssistant, entity_id: str) -> None:
    """Press a single restart button entity."""
    await hass.services.async_call(
        "button",
        "press",
        {"entity_id": entity_id},
        blocking=True,
    )


async def _install_update(hass: HomeAssistant, entity_id: str) -> None:
    """Start a firmware update; the device restarts itself when it's done."""
    await hass.services.async_call(
        "update",
        "install",
        {"entity_id": entity_id},
        blocking=True,
    )


_REQUESTED = ("restart_requested", "update_requested")
_SKIPPED = ("skipped_offline", "skipped_busy", "skipped_no_button")


def _requested(results: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [r for r in results if r["status"] in _REQUESTED]


def _failed(results: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [r for r in results if r["status"] == "failed"]


@callback
def async_update_button_issue(
    hass: HomeAssistant, devices: list[dict[str, Any]], excluded: set[str]
) -> None:
    """Raise a repair while listed hardware has no usable Restart button."""
    missing = sorted(
        d["name"]
        for d in devices
        if not d.get("can_restart")
        and not d.get("virtual")
        and d["device_id"] not in excluded
    )
    if not missing:
        ir.async_delete_issue(hass, DOMAIN, ISSUE_NO_RESTART_BUTTON)
        return
    ir.async_create_issue(
        hass,
        DOMAIN,
        ISSUE_NO_RESTART_BUTTON,
        is_fixable=False,
        severity=ir.IssueSeverity.WARNING,
        translation_key=ISSUE_NO_RESTART_BUTTON,
        translation_placeholders={"devices": ", ".join(missing)},
    )


@callback
def _update_scheduled_run_issue(hass: HomeAssistant, summary: dict[str, Any]) -> None:
    """Raise a repair when a scheduled run went wrong; clear it when one goes well."""
    status = summary["status"]
    if status == "completed" and not summary["failed"]:
        ir.async_delete_issue(hass, DOMAIN, ISSUE_SCHEDULED_RUN)
        return
    if status == "stopped":
        detail = summary.get("stopped_reason") or "A device didn't come back online."
    elif status == "cancelled":
        detail = "It was cancelled before it got through every device."
    else:
        names = ", ".join(r["name"] for r in _failed(summary["results"]))
        detail = f"These devices couldn't be restarted: {names}."
    ir.async_create_issue(
        hass,
        DOMAIN,
        ISSUE_SCHEDULED_RUN,
        is_fixable=False,
        severity=ir.IssueSeverity.WARNING,
        translation_key=ISSUE_SCHEDULED_RUN,
        translation_placeholders={
            "when": dt_util.as_local(
                dt_util.parse_datetime(summary["started_at"]) or dt_util.now()
            ).strftime("%Y-%m-%d %H:%M"),
            "detail": detail,
        },
    )


async def async_ordered_restart(
    hass: HomeAssistant,
    *,
    role_filter: str | None = None,
    notify: bool = True,
    source: str = SOURCE_MANUAL,
) -> dict[str, Any]:
    """Restart UniFi devices in order: gateway → switch → AP."""
    return await async_ordered_run(
        hass, KIND_RESTART, role_filter=role_filter, notify=notify, source=source
    )


async def async_ordered_update(
    hass: HomeAssistant,
    *,
    role_filter: str | None = None,
    notify: bool = True,
) -> dict[str, Any]:
    """Install firmware updates in order: gateway → switch → AP."""
    return await async_ordered_run(
        hass, KIND_UPDATE, role_filter=role_filter, notify=notify
    )


async def async_ordered_run(
    hass: HomeAssistant,
    kind: str,
    *,
    role_filter: str | None = None,
    notify: bool = True,
    source: str = SOURCE_MANUAL,
) -> dict[str, Any]:
    """Restart, or update, UniFi devices one at a time in order.

    After each device it waits until the device is back online (when that's
    switched on and the device has a tracker) and stops the run when one
    doesn't come back. Publishes live progress to hass.data and fires events
    for the panel and the sensors.
    """
    updating = kind == KIND_UPDATE
    verb = "update" if updating else "restart"
    settings = await async_get_settings_manager(hass)
    delay_devices = settings.delay_between_devices
    delay_roles = settings.delay_between_roles
    custom_order = settings.restart_order
    excluded = settings.excluded_device_ids
    skip_offline = settings.skip_offline
    device_delays = settings.device_delays
    restart_mode = settings.restart_mode
    wait_for_online = settings.wait_for_online
    online_timeout = settings.online_timeout
    busy_limit = 0 if updating else settings.skip_busy_clients

    all_devices = _build_device_list(hass)
    if not updating:
        async_update_button_issue(hass, all_devices, excluded)
    devices = [d for d in all_devices if d["device_id"] not in excluded]
    plan = _build_restart_plan(
        devices,
        role_filter=role_filter,
        custom_order=custom_order,
        eligible=_can_update if updating else _can_restart,
    )
    # Resolve the entity each device gets: its update, or its restart button
    for d in plan:
        if updating:
            d["action_entity_id"] = d.get("update_entity_id")
            continue
        buttons = {
            "soft": d.get("restart_soft_entity_id"),
            "hard": d.get("restart_hard_entity_id"),
            "generic": d.get("restart_entity_id"),
        }
        d["action_entity_id"] = _pick_restart_entity(buttons, restart_mode)

    total = len(plan)
    results: list[dict[str, Any]] = []
    started_at = dt_util.utcnow().isoformat()
    stopped_reason: str | None = None

    def _set_progress(**kwargs: Any) -> None:
        progress = {
            "running": True,
            "kind": kind,
            "role_filter": role_filter,
            "total": total,
            "index": 0,
            "current_name": None,
            "current_role": None,
            "current_device_id": None,
            "phase": "starting",
            "completed": _requested(results),
            "failed": _failed(results),
            "started_at": started_at,
            **kwargs,
        }
        hass.data.setdefault(DOMAIN, {})["restart_progress"] = progress
        hass.bus.async_fire(EVENT_RESTART_PROGRESS, progress)

    def _result(device: dict[str, Any], status: str, **extra: Any) -> None:
        results.append(
            {
                "device_id": device["device_id"],
                "name": device["name"],
                "role": device.get("role") or "other",
                "status": status,
                **extra,
            }
        )

    hass.data.setdefault(DOMAIN, {})["cancel_restart"] = False
    _set_progress(phase="starting", index=0)

    if notify:
        await async_alert(
            hass,
            f"Ordered {verb} started"
            + (f" (role: {role_filter})" if role_filter else "")
            + f" — {total} device(s).",
            title="UniFi Mgmt",
            notification_id=f"{DOMAIN}_restart_all",
            push=False,
        )

    step = 0
    for i, device in enumerate(plan):
        if hass.data.get(DOMAIN, {}).get("cancel_restart"):
            _set_progress(phase="cancelled", index=step)
            break
        step += 1
        role = device.get("role") or "other"
        current = {
            "index": step,
            "current_name": device["name"],
            "current_role": role,
            "current_device_id": device["device_id"],
        }
        entity_id = device.get("action_entity_id")
        if skip_offline and device.get("online") is False:
            _result(device, "skipped_offline")
            _set_progress(phase="restarting", **current)
            continue
        if _is_busy(device, busy_limit):
            _result(device, "skipped_busy", clients=device.get("clients"))
            _set_progress(phase="restarting", **current)
            continue
        if not entity_id:
            _result(device, "skipped_no_button")
            continue
        _set_progress(phase="updating" if updating else "restarting", **current)
        try:
            if updating:
                await _install_update(hass, entity_id)
            else:
                await _press_restart(hass, entity_id)
        except Exception as err:  # noqa: BLE001
            _LOGGER.exception(
                "Ordered %s failed for %s (%s)", verb, device["name"], role
            )
            _result(device, "failed", error=str(err))
            _set_progress(phase="restarting", **current)
        else:
            _LOGGER.info(
                "Ordered %s (%s/%s): %s (%s) → %s",
                verb,
                step,
                total,
                device["name"],
                role,
                entity_id,
            )
            _result(device, f"{verb}_requested")
            if wait_for_online:
                _set_progress(
                    phase="waiting_online", wait_seconds=online_timeout, **current
                )
                back = await _async_wait_until_back(
                    hass, device.get("tracker_entity_id"), online_timeout
                )
                results[-1]["back"] = back
                if back is False:
                    stopped_reason = (
                        f"{device['name']} didn't come back online within "
                        f"{online_timeout} seconds, so the run stopped there."
                    )
                    _LOGGER.warning("Ordered %s stopped: %s", verb, stopped_reason)
                    break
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
            )
            await asyncio.sleep(delay_roles)
        else:
            extra = int(device_delays.get(device["device_id"], 0) or 0)
            wait = delay_devices + extra
            if wait:
                _set_progress(phase="waiting_device", wait_seconds=wait, **current)
                await asyncio.sleep(wait)

    if not updating:
        try:
            mgr = await async_get_schedule_manager(hass)
            await mgr.async_mark_ran()
        except Exception:  # noqa: BLE001
            _LOGGER.debug("Could not mark ordered restart as ran", exc_info=True)

    requested = len(_requested(results))
    failed = len(_failed(results))
    skipped = len([r for r in results if r["status"] in _SKIPPED])
    cancelled = bool(hass.data.get(DOMAIN, {}).get("cancel_restart"))
    status = "stopped" if stopped_reason else "cancelled" if cancelled else "completed"
    finished_at = dt_util.utcnow().isoformat()
    summary = {
        "status": status,
        "kind": kind,
        "source": source,
        "started_at": started_at,
        "finished_at": finished_at,
        "role_filter": role_filter,
        # "restarted" counts the devices sent their action, updates included.
        "restarted": requested,
        "failed": failed,
        "skipped": skipped,
        "stopped_reason": stopped_reason,
        "results": results,
    }

    try:
        hist = await async_get_history_manager(hass)
        await hist.async_add(summary)
    except Exception:  # noqa: BLE001
        _LOGGER.debug("Could not record restart history", exc_info=True)

    final_progress = {
        "running": False,
        "kind": kind,
        "role_filter": role_filter,
        "total": total,
        # A cancelled or stopped run ends part way: show how far it got.
        "index": step,
        "phase": "done" if status == "completed" else status,
        "started_at": started_at,
        "finished_at": finished_at,
        "current_name": None,
        "current_role": None,
        "completed": _requested(results),
        "failed": _failed(results),
        "stopped_reason": stopped_reason,
        "summary": summary,
    }
    hass.data.setdefault(DOMAIN, {})["restart_progress"] = final_progress
    hass.bus.async_fire(EVENT_RESTART_PROGRESS, final_progress)
    hass.bus.async_fire(EVENT_RESTART_FINISHED, summary)

    if source == SOURCE_SCHEDULE:
        _update_scheduled_run_issue(hass, summary)

    if notify:
        action = "update" if updating else "restart"
        after = f"after {step} of {total}"
        if status == "stopped":
            msg = f"Ordered {action} stopped {after}: {stopped_reason}"
        elif status == "cancelled":
            msg = f"Ordered {action} cancelled {after}: {requested} requested"
        else:
            msg = f"Ordered {action} finished: {requested} requested"
        if failed:
            msg += f", {failed} failed"
        if skipped:
            msg += f", {skipped} skipped"
        if role_filter:
            msg += f" (role: {role_filter})"
        await async_alert(
            hass,
            msg if msg.endswith(".") else msg + ".",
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

    settings_mgr = hass.data.get(DOMAIN, {}).get("settings")
    excluded = settings_mgr.excluded_device_ids if settings_mgr is not None else set()
    async_update_button_issue(hass, devices, excluded)

    record = set_cache(hass, devices)
    unifi_ids = _unifi_config_entry_ids(hass)
    linked = sum(1 for d in _unifi_devices(hass) if not d.disabled)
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

    if not _is_unifi_device(hass, device):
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


async def async_run_exclusive(
    hass: HomeAssistant,
    kind: str,
    *,
    role_filter: str | None = None,
    notify: bool = True,
    source: str = SOURCE_MANUAL,
) -> dict[str, Any]:
    """Run one ordered restart or update at a time.

    Raises AlreadyRunning while another run is going.
    """
    domain_data = hass.data.setdefault(DOMAIN, {})
    if domain_data.get("restart_all_running"):
        raise AlreadyRunning
    domain_data["restart_all_running"] = True
    try:
        return await async_ordered_run(
            hass, kind, role_filter=role_filter, notify=notify, source=source
        )
    finally:
        domain_data["restart_all_running"] = False


class AlreadyRunning(Exception):
    """An ordered restart or update is already in progress."""

    def __str__(self) -> str:
        return "An ordered restart or update is already in progress"


async def _ws_run(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
    kind: str,
) -> None:
    try:
        summary = await async_run_exclusive(
            hass, kind, role_filter=msg.get("role"), notify=msg.get("notify", True)
        )
    except AlreadyRunning as err:
        connection.send_error(msg["id"], "already_running", str(err))
        return
    except Exception as err:  # noqa: BLE001
        _LOGGER.exception("Ordered %s failed", kind)
        connection.send_error(msg["id"], f"{kind}_all_failed", str(err))
        return
    connection.send_result(msg["id"], summary)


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
    await _ws_run(hass, connection, msg, KIND_RESTART)


@websocket_api.websocket_command(
    {
        vol.Required("type"): WS_UPDATE_ALL,
        vol.Optional("role"): vol.In(list(RESTART_ORDER)),
        vol.Optional("notify", default=True): bool,
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def websocket_update_all(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Install firmware updates in order (optionally one role)."""
    await _ws_run(hass, connection, msg, KIND_UPDATE)


@websocket_api.websocket_command({vol.Required("type"): WS_GET_NETWORK})
@websocket_api.require_admin
@websocket_api.async_response
async def websocket_get_network(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """The Network tab, from the UniFi Network Monitor integration if set up."""
    connection.send_result(msg["id"], network_monitor.build_network(hass))


@websocket_api.websocket_command(
    {
        vol.Required("type"): WS_NETWORK_PRESS,
        vol.Required("key"): vol.In(list(network_monitor.BUTTONS)),
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def websocket_network_press(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Press one of UniFi Network Monitor's buttons (run a speedtest)."""
    entity_id = network_monitor.button_entity(hass, msg["key"])
    if entity_id is None:
        connection.send_error(msg["id"], "not_found", "That button isn't available")
        return
    try:
        await _press_restart(hass, entity_id)
    except Exception as err:  # noqa: BLE001
        connection.send_error(msg["id"], "press_failed", str(err))
        return
    connection.send_result(msg["id"], {"entity_id": entity_id, "status": "pressed"})


@websocket_api.websocket_command({vol.Required("type"): WS_GET_CLIENTS})
@websocket_api.require_admin
@websocket_api.async_response
async def websocket_get_clients(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Everything connected to the UniFi network that isn't UniFi hardware."""
    clients = _build_client_list(hass, _build_device_list(hass))
    connection.send_result(
        msg["id"],
        {
            "clients": clients,
            "online": sum(1 for c in clients if c["online"]),
        },
    )


@websocket_api.websocket_command(
    {
        vol.Required("type"): WS_POWER_CYCLE_PORT,
        vol.Required("device_id"): str,
        vol.Required("entity_id"): str,
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def websocket_power_cycle_port(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Power-cycle one PoE port of a UniFi switch (restarts what's on it)."""
    device = dr.async_get(hass).async_get(msg["device_id"])
    if device is None or not _is_unifi_device(hass, device):
        connection.send_error(msg["id"], "not_found", "UniFi device not found")
        return
    _buttons, ports = _scan_buttons(
        er.async_entries_for_device(er.async_get(hass), device.id)
    )
    port = next((p for p in ports if p["entity_id"] == msg["entity_id"]), None)
    if port is None:
        connection.send_error(
            msg["id"], "not_a_port", "That isn't a PoE port of this device"
        )
        return
    try:
        await _press_restart(hass, port["entity_id"])
    except Exception as err:  # noqa: BLE001
        _LOGGER.exception("Power cycle failed for %s", port["entity_id"])
        connection.send_error(msg["id"], "power_cycle_failed", str(err))
        return
    connection.send_result(
        msg["id"],
        {"device_id": device.id, "port": port["name"], "status": "power_cycled"},
    )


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
        vol.Optional("day_of_month"): vol.All(
            vol.Coerce(int), vol.Range(min=1, max=28)
        ),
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
        connection.send_result(
            msg["id"],
            {"settings": mgr.data, "notify_services": notify_services(hass)},
        )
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
                    "wait_for_online": True,
                    "online_timeout": 300,
                    "notify_target": "",
                    "skip_busy_clients": 0,
                },
                "notify_services": [],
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
        vol.Optional("wait_for_online"): bool,
        vol.Optional("online_timeout"): vol.All(
            vol.Coerce(int), vol.Range(min=30, max=1800)
        ),
        vol.Optional("notify_target"): str,
        vol.Optional("skip_busy_clients"): vol.All(
            vol.Coerce(int), vol.Range(min=0, max=1000)
        ),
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
            "wait_for_online",
            "online_timeout",
            "notify_target",
            "skip_busy_clients",
        )
        if k in msg
    }
    data = await mgr.async_update(updates)
    connection.send_result(
        msg["id"], {"settings": data, "notify_services": notify_services(hass)}
    )


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/panel/dry_run",
        vol.Optional("role"): vol.In(list(RESTART_ORDER)),
        vol.Optional("kind", default=KIND_RESTART): vol.In([KIND_RESTART, KIND_UPDATE]),
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def websocket_dry_run(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Preview an ordered restart or update without doing anything."""
    role_filter = msg.get("role")
    updating = msg["kind"] == KIND_UPDATE
    devices = _build_device_list(hass)
    settings = await async_get_settings_manager(hass)
    raw_plan = _build_restart_plan(
        devices,
        role_filter=role_filter,
        custom_order=settings.restart_order,
        eligible=_can_update if updating else _can_restart,
    )
    excluded = settings.excluded_device_ids
    busy_limit = 0 if updating else settings.skip_busy_clients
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
        elif _is_busy(device, busy_limit):
            status = "skipped_busy"
            note = f"{device.get('clients')} clients"
        elif not device.get("update_entity_id" if updating else "restart_entity_id"):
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
            "kind": msg["kind"],
            "count": len(plan),
            "will_restart": len([p for p in plan if p["status"] == "will_restart"]),
            "role_filter": role_filter,
            "custom_order": bool(settings.restart_order) and not role_filter,
            "skip_offline": settings.skip_offline,
            "skip_busy_clients": busy_limit,
            "wait_for_online": settings.wait_for_online,
            "online_timeout": settings.online_timeout,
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

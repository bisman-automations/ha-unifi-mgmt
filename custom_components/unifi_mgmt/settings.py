"""User settings for UniFi Mgmt."""

from __future__ import annotations

from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.storage import Store

from .const import (
    DEFAULT_DELAY_BETWEEN_DEVICES,
    DEFAULT_DELAY_BETWEEN_ROLES,
    DEFAULT_ONLINE_TIMEOUT,
    DOMAIN,
    SETTINGS_STORAGE_KEY,
    SETTINGS_STORAGE_VERSION,
    SIGNAL_SETTINGS_UPDATED,
)

DEFAULT_SETTINGS: dict[str, Any] = {
    "delay_between_devices": DEFAULT_DELAY_BETWEEN_DEVICES,
    "delay_between_roles": DEFAULT_DELAY_BETWEEN_ROLES,
    "gateway_offline_notify": True,
    "restart_order": [],
    "excluded_device_ids": [],
    "skip_offline": True,
    "device_delays": {},  # device_id -> extra seconds after that device
    "restart_mode": "auto",  # auto | soft | hard
    "hide_virtual": True,
    # Wait until each device is back online before going on (ordered runs).
    "wait_for_online": True,
    "online_timeout": DEFAULT_ONLINE_TIMEOUT,  # seconds before the run stops
    # A notify action (e.g. "mobile_app_phone") that also gets run results
    # and the gateway offline alert. Empty: Home Assistant notifications only.
    "notify_target": "",
    # Skip access points with more than this many clients. 0: never skip.
    "skip_busy_clients": 0,
}


class SettingsManager:
    """Persistent panel settings."""

    def __init__(self, hass: HomeAssistant) -> None:
        self.hass = hass
        self._store = Store(hass, SETTINGS_STORAGE_VERSION, SETTINGS_STORAGE_KEY)
        self._data: dict[str, Any] = dict(DEFAULT_SETTINGS)

    async def async_load(self) -> None:
        """Load settings from disk."""
        data = await self._store.async_load()
        if data:
            merged = dict(DEFAULT_SETTINGS)
            merged.update(data)
            for key in ("restart_order", "excluded_device_ids"):
                val = merged.get(key) or []
                if not isinstance(val, list):
                    val = []
                merged[key] = [str(x) for x in val]
            delays = merged.get("device_delays") or {}
            if not isinstance(delays, dict):
                delays = {}
            merged["device_delays"] = {
                str(k): max(0, min(600, int(v))) for k, v in delays.items()
            }
            mode = merged.get("restart_mode") or "auto"
            if mode not in ("auto", "soft", "hard"):
                mode = "auto"
            merged["restart_mode"] = mode
            self._data = merged

    @property
    def data(self) -> dict[str, Any]:
        return dict(self._data)

    @property
    def delay_between_devices(self) -> int:
        return int(
            self._data.get("delay_between_devices", DEFAULT_DELAY_BETWEEN_DEVICES)
        )

    @property
    def delay_between_roles(self) -> int:
        return int(self._data.get("delay_between_roles", DEFAULT_DELAY_BETWEEN_ROLES))

    @property
    def gateway_offline_notify(self) -> bool:
        return bool(self._data.get("gateway_offline_notify", True))

    @property
    def restart_order(self) -> list[str]:
        return [str(x) for x in (self._data.get("restart_order") or [])]

    @property
    def excluded_device_ids(self) -> set[str]:
        return {str(x) for x in (self._data.get("excluded_device_ids") or [])}

    @property
    def skip_offline(self) -> bool:
        return bool(self._data.get("skip_offline", True))

    @property
    def device_delays(self) -> dict[str, int]:
        return dict(self._data.get("device_delays") or {})

    @property
    def restart_mode(self) -> str:
        return str(self._data.get("restart_mode") or "auto")

    @property
    def hide_virtual(self) -> bool:
        return bool(self._data.get("hide_virtual", True))

    @property
    def wait_for_online(self) -> bool:
        return bool(self._data.get("wait_for_online", True))

    @property
    def online_timeout(self) -> int:
        return int(self._data.get("online_timeout", DEFAULT_ONLINE_TIMEOUT))

    @property
    def notify_target(self) -> str:
        return str(self._data.get("notify_target") or "")

    @property
    def skip_busy_clients(self) -> int:
        return int(self._data.get("skip_busy_clients", 0) or 0)

    async def async_update(self, updates: dict[str, Any]) -> dict[str, Any]:
        """Apply updates and persist."""
        if "delay_between_devices" in updates:
            self._data["delay_between_devices"] = max(
                0, min(120, int(updates["delay_between_devices"]))
            )
        if "delay_between_roles" in updates:
            self._data["delay_between_roles"] = max(
                0, min(600, int(updates["delay_between_roles"]))
            )
        if "gateway_offline_notify" in updates:
            self._data["gateway_offline_notify"] = bool(
                updates["gateway_offline_notify"]
            )
        if "restart_order" in updates:
            order = updates["restart_order"] or []
            if not isinstance(order, list):
                raise ValueError("restart_order must be a list")
            self._data["restart_order"] = [str(x) for x in order]
        if "excluded_device_ids" in updates:
            ids = updates["excluded_device_ids"] or []
            if not isinstance(ids, list):
                raise ValueError("excluded_device_ids must be a list")
            self._data["excluded_device_ids"] = [str(x) for x in ids]
        if "skip_offline" in updates:
            self._data["skip_offline"] = bool(updates["skip_offline"])
        if "device_delays" in updates:
            delays = updates["device_delays"] or {}
            if not isinstance(delays, dict):
                raise ValueError("device_delays must be a dict")
            self._data["device_delays"] = {
                str(k): max(0, min(600, int(v))) for k, v in delays.items()
            }
        if "restart_mode" in updates:
            mode = updates["restart_mode"] or "auto"
            if mode not in ("auto", "soft", "hard"):
                raise ValueError("restart_mode must be auto, soft, or hard")
            self._data["restart_mode"] = mode
        if "hide_virtual" in updates:
            self._data["hide_virtual"] = bool(updates["hide_virtual"])
        if "wait_for_online" in updates:
            self._data["wait_for_online"] = bool(updates["wait_for_online"])
        if "online_timeout" in updates:
            self._data["online_timeout"] = max(
                30, min(1800, int(updates["online_timeout"]))
            )
        if "notify_target" in updates:
            self._data["notify_target"] = normalize_notify_target(
                updates["notify_target"]
            )
        if "skip_busy_clients" in updates:
            self._data["skip_busy_clients"] = max(
                0, min(1000, int(updates["skip_busy_clients"] or 0))
            )
        await self._store.async_save(self._data)
        async_dispatcher_send(self.hass, SIGNAL_SETTINGS_UPDATED)
        return self.data


def normalize_notify_target(value: Any) -> str:
    """A notify action name without its domain: "notify.phone" -> "phone"."""
    target = str(value or "").strip()
    if target.startswith("notify."):
        target = target[len("notify.") :]
    return target


async def async_get_settings_manager(hass: HomeAssistant) -> SettingsManager:
    """Return the singleton settings manager."""
    domain_data = hass.data.setdefault(DOMAIN, {})
    mgr = domain_data.get("settings")
    if mgr is None:
        mgr = SettingsManager(hass)
        await mgr.async_load()
        domain_data["settings"] = mgr
    return mgr

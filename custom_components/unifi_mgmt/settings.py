"""User settings for UniFi Mgmt (delays, alerts, restart order)."""

from __future__ import annotations

from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers.storage import Store

from .const import (
    DEFAULT_DELAY_BETWEEN_DEVICES,
    DEFAULT_DELAY_BETWEEN_ROLES,
    DOMAIN,
    SETTINGS_STORAGE_KEY,
    SETTINGS_STORAGE_VERSION,
)

DEFAULT_SETTINGS: dict[str, Any] = {
    "delay_between_devices": DEFAULT_DELAY_BETWEEN_DEVICES,
    "delay_between_roles": DEFAULT_DELAY_BETWEEN_ROLES,
    "gateway_offline_notify": True,
    # Ordered list of Home Assistant device_ids. Empty = use role order.
    "restart_order": [],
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
            order = merged.get("restart_order") or []
            if not isinstance(order, list):
                order = []
            merged["restart_order"] = [str(x) for x in order]
            self._data = merged

    @property
    def data(self) -> dict[str, Any]:
        return dict(self._data)

    @property
    def delay_between_devices(self) -> int:
        return int(
            self._data.get(
                "delay_between_devices", DEFAULT_DELAY_BETWEEN_DEVICES
            )
        )

    @property
    def delay_between_roles(self) -> int:
        return int(
            self._data.get("delay_between_roles", DEFAULT_DELAY_BETWEEN_ROLES)
        )

    @property
    def gateway_offline_notify(self) -> bool:
        return bool(self._data.get("gateway_offline_notify", True))

    @property
    def restart_order(self) -> list[str]:
        order = self._data.get("restart_order") or []
        return [str(x) for x in order]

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
            order = updates["restart_order"]
            if order is None:
                order = []
            if not isinstance(order, list):
                raise ValueError("restart_order must be a list of device_ids")
            self._data["restart_order"] = [str(x) for x in order]
        await self._store.async_save(self._data)
        return self.data


async def async_get_settings_manager(hass: HomeAssistant) -> SettingsManager:
    """Return the singleton settings manager."""
    domain_data = hass.data.setdefault(DOMAIN, {})
    mgr = domain_data.get("settings")
    if mgr is None:
        mgr = SettingsManager(hass)
        await mgr.async_load()
        domain_data["settings"] = mgr
    return mgr

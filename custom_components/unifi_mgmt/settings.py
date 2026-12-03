"""User settings for UniFi Mgmt (delays, etc.)."""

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
}


class SettingsManager:
    def __init__(self, hass: HomeAssistant) -> None:
        self.hass = hass
        self._store = Store(hass, SETTINGS_STORAGE_VERSION, SETTINGS_STORAGE_KEY)
        self._data: dict[str, Any] = dict(DEFAULT_SETTINGS)

    async def async_load(self) -> None:
        data = await self._store.async_load()
        if data:
            merged = dict(DEFAULT_SETTINGS)
            merged.update(data)
            self._data = merged

    @property
    def data(self) -> dict[str, Any]:
        return dict(self._data)

    @property
    def delay_between_devices(self) -> int:
        return int(self._data.get("delay_between_devices", DEFAULT_DELAY_BETWEEN_DEVICES))

    @property
    def delay_between_roles(self) -> int:
        return int(self._data.get("delay_between_roles", DEFAULT_DELAY_BETWEEN_ROLES))

    async def async_update(self, updates: dict[str, Any]) -> dict[str, Any]:
        if "delay_between_devices" in updates:
            self._data["delay_between_devices"] = max(
                0, min(120, int(updates["delay_between_devices"]))
            )
        if "delay_between_roles" in updates:
            self._data["delay_between_roles"] = max(
                0, min(600, int(updates["delay_between_roles"]))
            )
        await self._store.async_save(self._data)
        return self.data


async def async_get_settings_manager(hass: HomeAssistant) -> SettingsManager:
    domain_data = hass.data.setdefault(DOMAIN, {})
    mgr = domain_data.get("settings")
    if mgr is None:
        mgr = SettingsManager(hass)
        await mgr.async_load()
        domain_data["settings"] = mgr
    return mgr

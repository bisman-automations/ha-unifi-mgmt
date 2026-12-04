"""Switches: the restart schedule on/off and waiting for devices to come back."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity, SwitchEntityDescription
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import (
    FREQ_OFF,
    FREQ_WEEKLY,
    SIGNAL_SCHEDULE_UPDATED,
    SIGNAL_SETTINGS_UPDATED,
)
from .entity import UnifiMgmtEntity
from .schedule import async_get_schedule_manager
from .settings import async_get_settings_manager

SCHEDULE = SwitchEntityDescription(
    key="scheduled_restart",
    translation_key="scheduled_restart",
    entity_category=EntityCategory.CONFIG,
)
WAIT = SwitchEntityDescription(
    key="wait_for_online",
    translation_key="wait_for_online",
    entity_category=EntityCategory.CONFIG,
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Add the schedule and wait switches."""
    async_add_entities([ScheduleSwitch(entry, SCHEDULE), WaitSwitch(entry, WAIT)])


class ScheduleSwitch(UnifiMgmtEntity, SwitchEntity):
    """The scheduled ordered restart. Turning it on with no schedule picks weekly."""

    async def async_added_to_hass(self) -> None:
        self._mgr = await async_get_schedule_manager(self.hass)
        self._read()
        self.async_on_remove(
            async_dispatcher_connect(self.hass, SIGNAL_SCHEDULE_UPDATED, self._changed)
        )

    @callback
    def _changed(self) -> None:
        self._read()
        self.async_write_ha_state()

    def _read(self) -> None:
        data = self._mgr.data
        self._attr_is_on = bool(data.get("enabled")) and data.get("frequency") not in (
            None,
            FREQ_OFF,
        )

    async def async_turn_on(self, **kwargs: Any) -> None:
        if self._mgr.data.get("frequency") in (None, FREQ_OFF):
            await self._mgr.async_update({"frequency": FREQ_WEEKLY, "enabled": True})
        else:
            await self._mgr.async_update({"enabled": True})

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self._mgr.async_update({"enabled": False})


class WaitSwitch(UnifiMgmtEntity, SwitchEntity):
    """Wait until each device is back online during ordered runs."""

    async def async_added_to_hass(self) -> None:
        self._settings = await async_get_settings_manager(self.hass)
        self._attr_is_on = self._settings.wait_for_online
        self.async_on_remove(
            async_dispatcher_connect(self.hass, SIGNAL_SETTINGS_UPDATED, self._changed)
        )

    @callback
    def _changed(self) -> None:
        if self._attr_is_on != self._settings.wait_for_online:
            self._attr_is_on = self._settings.wait_for_online
            self.async_write_ha_state()

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self._settings.async_update({"wait_for_online": True})

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self._settings.async_update({"wait_for_online": False})

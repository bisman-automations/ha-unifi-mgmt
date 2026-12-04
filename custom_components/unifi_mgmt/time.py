"""Time: when the scheduled ordered restart runs (local time)."""

from __future__ import annotations

from datetime import time

from homeassistant.components.time import TimeEntity, TimeEntityDescription
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import SIGNAL_SCHEDULE_UPDATED
from .entity import UnifiMgmtEntity
from .schedule import async_get_schedule_manager

SCHEDULE_TIME = TimeEntityDescription(
    key="schedule_time",
    translation_key="schedule_time",
    entity_category=EntityCategory.CONFIG,
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Add the schedule time."""
    async_add_entities([ScheduleTime(entry, SCHEDULE_TIME)])


class ScheduleTime(UnifiMgmtEntity, TimeEntity):
    """The time of day the scheduled restart runs."""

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
        self._attr_native_value = time(
            int(data.get("hour", 3)), int(data.get("minute", 0))
        )

    async def async_set_value(self, value: time) -> None:
        await self._mgr.async_update({"hour": value.hour, "minute": value.minute})

"""Select: how often the scheduled ordered restart runs."""

from __future__ import annotations

from homeassistant.components.select import SelectEntity, SelectEntityDescription
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import (
    FREQ_MONTHLY,
    FREQ_OFF,
    FREQ_WEEKLY,
    FREQ_YEARLY,
    SIGNAL_SCHEDULE_UPDATED,
)
from .entity import UnifiMgmtEntity
from .schedule import async_get_schedule_manager

FREQUENCY = SelectEntityDescription(
    key="schedule_frequency",
    translation_key="schedule_frequency",
    entity_category=EntityCategory.CONFIG,
    options=[FREQ_OFF, FREQ_WEEKLY, FREQ_MONTHLY, FREQ_YEARLY],
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Add the schedule frequency select."""
    async_add_entities([FrequencySelect(entry, FREQUENCY)])


class FrequencySelect(UnifiMgmtEntity, SelectEntity):
    """Off, weekly, monthly or yearly. The day stays as set on the page."""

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
        freq = self._mgr.data.get("frequency") or FREQ_OFF
        self._attr_current_option = freq if freq in self.options else FREQ_OFF

    async def async_select_option(self, option: str) -> None:
        await self._mgr.async_update({"frequency": option})

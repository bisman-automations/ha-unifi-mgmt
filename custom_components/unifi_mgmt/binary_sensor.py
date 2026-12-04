"""Binary sensor: on while an ordered restart or update is running."""

from __future__ import annotations

from typing import Any

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
    BinarySensorEntityDescription,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN, EVENT_RESTART_PROGRESS
from .entity import UnifiMgmtEntity

RUNNING = BinarySensorEntityDescription(
    key="running",
    translation_key="running",
    device_class=BinarySensorDeviceClass.RUNNING,
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Add the ordered run binary sensor."""
    async_add_entities([RunningBinarySensor(entry, RUNNING)])


class RunningBinarySensor(UnifiMgmtEntity, BinarySensorEntity):
    """On while an ordered run goes; attributes say where it is."""

    async def async_added_to_hass(self) -> None:
        self._read(self.hass.data.get(DOMAIN, {}).get("restart_progress") or {})
        self.async_on_remove(
            self.hass.bus.async_listen(EVENT_RESTART_PROGRESS, self._progress)
        )

    @callback
    def _progress(self, event: Event) -> None:
        was = (self._attr_is_on, self._attr_extra_state_attributes)
        self._read(event.data)
        # Progress comes often; only write when something shown changed.
        if (self._attr_is_on, self._attr_extra_state_attributes) != was:
            self.async_write_ha_state()

    def _read(self, progress: dict[str, Any]) -> None:
        self._attr_is_on = bool(progress.get("running"))
        if not self._attr_is_on:
            self._attr_extra_state_attributes = {}
            return
        self._attr_extra_state_attributes = {
            "kind": progress.get("kind", "restart"),
            "phase": progress.get("phase"),
            "device": progress.get("current_name"),
            "step": progress.get("index", 0),
            "total": progress.get("total", 0),
        }

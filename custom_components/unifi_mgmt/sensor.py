"""Sensors: the next scheduled restart and how the last ordered run went."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.util import dt as dt_util

from .const import DOMAIN, EVENT_RESTART_FINISHED, SIGNAL_SCHEDULE_UPDATED
from .entity import UnifiMgmtEntity
from .history import async_get_history_manager
from .schedule import async_get_schedule_manager

LAST_RUN_STATES = ["completed", "cancelled", "stopped"]

NEXT_RESTART = SensorEntityDescription(
    key="next_restart",
    translation_key="next_restart",
    device_class=SensorDeviceClass.TIMESTAMP,
)
LAST_RUN = SensorEntityDescription(
    key="last_run",
    translation_key="last_run",
    device_class=SensorDeviceClass.ENUM,
    options=LAST_RUN_STATES,
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Add the schedule and last-run sensors."""
    async_add_entities(
        [NextRestartSensor(entry, NEXT_RESTART), LastRunSensor(entry, LAST_RUN)]
    )


def _parse(value: Any) -> datetime | None:
    if not isinstance(value, str):
        return None
    parsed = dt_util.parse_datetime(value)
    if parsed is not None and parsed.tzinfo is None:
        parsed = dt_util.as_local(parsed)
    return parsed


class NextRestartSensor(UnifiMgmtEntity, SensorEntity):
    """When the scheduled ordered restart runs next (unknown when it's off)."""

    async def async_added_to_hass(self) -> None:
        self._read(await async_get_schedule_manager(self.hass))
        self.async_on_remove(
            async_dispatcher_connect(
                self.hass, SIGNAL_SCHEDULE_UPDATED, self._schedule_changed
            )
        )

    @callback
    def _schedule_changed(self) -> None:
        mgr = self.hass.data.get(DOMAIN, {}).get("schedule")
        if mgr is not None:
            self._read(mgr)
            self.async_write_ha_state()

    def _read(self, mgr) -> None:
        data = mgr.data
        self._attr_native_value = _parse(data.get("next_run"))
        self._attr_extra_state_attributes = {
            "frequency": data.get("frequency"),
            "last_run": data.get("last_run"),
        }


class LastRunSensor(UnifiMgmtEntity, SensorEntity):
    """How the last ordered restart or update ended."""

    async def async_added_to_hass(self) -> None:
        history = await async_get_history_manager(self.hass)
        if history.entries:
            self._read(history.entries[0])
        self.async_on_remove(
            self.hass.bus.async_listen(EVENT_RESTART_FINISHED, self._finished)
        )

    @callback
    def _finished(self, event: Event) -> None:
        self._read(event.data)
        self.async_write_ha_state()

    def _read(self, run: dict[str, Any]) -> None:
        status = run.get("status")
        self._attr_native_value = status if status in LAST_RUN_STATES else None
        self._attr_extra_state_attributes = {
            "kind": run.get("kind", "restart"),
            "source": run.get("source", "manual"),
            "started_at": run.get("started_at"),
            "finished_at": run.get("finished_at") or run.get("at"),
            "role_filter": run.get("role_filter"),
            "requested": run.get("restarted", 0),
            "failed": run.get("failed", 0),
            "skipped": run.get("skipped", 0),
            "stopped_reason": run.get("stopped_reason"),
        }

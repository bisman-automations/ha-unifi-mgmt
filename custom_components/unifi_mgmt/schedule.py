"""Ordered restart schedule storage and timer for UniFi Mgmt."""

from __future__ import annotations

import logging
from datetime import datetime, timedelta
from typing import Any

from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.event import async_track_point_in_time
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .const import (
    DOMAIN,
    FREQ_MONTHLY,
    FREQ_OFF,
    FREQ_WEEKLY,
    FREQ_YEARLY,
    SIGNAL_SCHEDULE_UPDATED,
    STORAGE_KEY,
    STORAGE_VERSION,
)

_LOGGER = logging.getLogger(__name__)

DEFAULT_SCHEDULE: dict[str, Any] = {
    "enabled": False,
    "frequency": FREQ_OFF,  # off | weekly | monthly | yearly
    "weekday": 6,  # 0=Mon … 6=Sun (ISO); default Sunday
    "day_of_month": 1,  # 1–28
    "month": 1,  # 1–12 (for yearly)
    "hour": 3,  # local hour 0–23
    "minute": 0,
    "last_run": None,  # ISO timestamp of last ordered restart (manual or scheduled)
    "next_run": None,  # ISO timestamp of next scheduled run
}


class ScheduleManager:
    """Load / save schedule and fire ordered restarts at the right time."""

    def __init__(self, hass: HomeAssistant) -> None:
        self.hass = hass
        self._store = Store(hass, STORAGE_VERSION, STORAGE_KEY)
        self._data: dict[str, Any] = dict(DEFAULT_SCHEDULE)
        self._unsub: callable | None = None
        self._restart_cb: callable | None = None

    async def async_load(self) -> None:
        """Load schedule from disk and arm the next timer."""
        data = await self._store.async_load()
        if data:
            merged = dict(DEFAULT_SCHEDULE)
            merged.update(data)
            self._data = merged
        self._recompute_next()
        self._arm_timer()

    def set_restart_callback(self, cb: callable) -> None:
        """Register the async callable that performs an ordered restart."""
        self._restart_cb = cb

    @property
    def data(self) -> dict[str, Any]:
        return dict(self._data)

    async def async_update(self, updates: dict[str, Any]) -> dict[str, Any]:
        """Apply updates, persist, and re-arm the timer."""
        for key in (
            "enabled",
            "frequency",
            "weekday",
            "day_of_month",
            "month",
            "hour",
            "minute",
        ):
            if key in updates:
                self._data[key] = updates[key]

        # Normalize
        freq = self._data.get("frequency") or FREQ_OFF
        if freq == FREQ_OFF:
            self._data["enabled"] = False
        else:
            # Enabling via frequency implies enabled
            if "enabled" not in updates:
                self._data["enabled"] = True

        self._data["weekday"] = max(0, min(6, int(self._data.get("weekday", 6))))
        self._data["day_of_month"] = max(
            1, min(28, int(self._data.get("day_of_month", 1)))
        )
        self._data["month"] = max(1, min(12, int(self._data.get("month", 1))))
        self._data["hour"] = max(0, min(23, int(self._data.get("hour", 3))))
        self._data["minute"] = max(0, min(59, int(self._data.get("minute", 0))))

        self._recompute_next()
        await self._store.async_save(self._data)
        self._arm_timer()
        self._changed()
        return self.data

    async def async_mark_ran(self) -> None:
        """Record that an ordered restart just finished."""
        now = dt_util.now()
        self._data["last_run"] = now.isoformat()
        self._recompute_next()
        await self._store.async_save(self._data)
        self._arm_timer()
        self._changed()

    def _recompute_next(self) -> None:
        """Set next_run based on current settings, or None if disabled."""
        if not self._data.get("enabled") or self._data.get("frequency") in (
            None,
            FREQ_OFF,
        ):
            self._data["next_run"] = None
            return

        next_dt = self._next_occurrence(dt_util.now())
        self._data["next_run"] = next_dt.isoformat() if next_dt else None

    def _next_occurrence(self, after: datetime) -> datetime | None:
        """Return the next local datetime matching the schedule after `after`."""
        freq = self._data.get("frequency")
        hour = int(self._data.get("hour", 3))
        minute = int(self._data.get("minute", 0))
        local_tz = after.tzinfo

        if freq == FREQ_WEEKLY:
            target_weekday = int(self._data.get("weekday", 6))  # 0=Mon
            # Start from tomorrow so we never pick "now" if we're already past
            candidate = (after + timedelta(days=1)).replace(
                hour=hour, minute=minute, second=0, microsecond=0
            )
            for _ in range(8):
                if candidate.weekday() == target_weekday and candidate > after:
                    return candidate
                candidate += timedelta(days=1)
            return None

        if freq == FREQ_MONTHLY:
            day = int(self._data.get("day_of_month", 1))
            # Try this month, then next months
            y, m = after.year, after.month
            for _ in range(14):
                try:
                    candidate = datetime(y, m, day, hour, minute, tzinfo=local_tz)
                except ValueError:
                    candidate = None
                if candidate and candidate > after:
                    return candidate
                m += 1
                if m > 12:
                    m = 1
                    y += 1
            return None

        if freq == FREQ_YEARLY:
            month = int(self._data.get("month", 1))
            day = int(self._data.get("day_of_month", 1))
            y = after.year
            for _ in range(3):
                try:
                    candidate = datetime(y, month, day, hour, minute, tzinfo=local_tz)
                except ValueError:
                    candidate = None
                if candidate and candidate > after:
                    return candidate
                y += 1
            return None

        return None

    def _arm_timer(self) -> None:
        """Cancel any existing listener and schedule the next one."""
        if self._unsub is not None:
            self._unsub()
            self._unsub = None

        next_iso = self._data.get("next_run")
        if not next_iso:
            return

        try:
            next_dt = dt_util.parse_datetime(next_iso)
        except TypeError, ValueError:
            next_dt = None
        if next_dt is None:
            return
        if next_dt.tzinfo is None:
            next_dt = dt_util.as_local(next_dt)

        @callback
        def _fire(_now: datetime) -> None:
            self.hass.async_create_task(self._async_fire())

        self._unsub = async_track_point_in_time(self.hass, _fire, next_dt)
        _LOGGER.debug("UniFi Mgmt scheduled ordered restart at %s", next_dt)

    def _changed(self) -> None:
        """Let the sensors know the next or last run changed."""
        async_dispatcher_send(self.hass, SIGNAL_SCHEDULE_UPDATED)

    async def _async_fire(self) -> None:
        """Run the ordered restart and schedule the following occurrence."""
        _LOGGER.info("UniFi Mgmt scheduled ordered restart starting")
        if self._restart_cb:
            try:
                await self._restart_cb()
            except Exception:  # noqa: BLE001
                _LOGGER.exception("Scheduled ordered restart failed")
        await self.async_mark_ran()


async def async_get_schedule_manager(hass: HomeAssistant) -> ScheduleManager:
    """Return the singleton ScheduleManager, creating it on first use."""
    domain_data = hass.data.setdefault(DOMAIN, {})
    mgr = domain_data.get("schedule")
    if mgr is None:
        mgr = ScheduleManager(hass)
        await mgr.async_load()
        domain_data["schedule"] = mgr
    return mgr

"""Restart history storage for UniFi Mgmt."""

from __future__ import annotations

from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .const import DOMAIN, HISTORY_MAX, HISTORY_STORAGE_KEY, HISTORY_STORAGE_VERSION


class HistoryManager:
    def __init__(self, hass: HomeAssistant) -> None:
        self.hass = hass
        self._store = Store(hass, HISTORY_STORAGE_VERSION, HISTORY_STORAGE_KEY)
        self._entries: list[dict[str, Any]] = []

    async def async_load(self) -> None:
        data = await self._store.async_load()
        if isinstance(data, dict) and isinstance(data.get("entries"), list):
            self._entries = list(data["entries"])[:HISTORY_MAX]

    @property
    def entries(self) -> list[dict[str, Any]]:
        return list(self._entries)

    async def async_add(self, summary: dict[str, Any]) -> list[dict[str, Any]]:
        results = summary.get("results") or []
        compact = [
            {
                "device_id": r.get("device_id"),
                "name": r.get("name"),
                "role": r.get("role"),
                "status": r.get("status"),
                **({"back": r["back"]} if "back" in r else {}),
            }
            for r in results
        ]
        entry = {
            "at": dt_util.now().isoformat(),
            "role_filter": summary.get("role_filter"),
            "restarted": summary.get("restarted", 0),
            "failed": summary.get("failed", 0),
            "status": summary.get("status", "completed"),
            "kind": summary.get("kind", "restart"),
            "source": summary.get("source", "manual"),
            "started_at": summary.get("started_at"),
            "finished_at": summary.get("finished_at"),
            "skipped": summary.get("skipped", 0),
            "stopped_reason": summary.get("stopped_reason"),
            "results": compact,
        }
        self._entries.insert(0, entry)
        self._entries = self._entries[:HISTORY_MAX]
        await self._store.async_save({"entries": self._entries})
        return self.entries


async def async_get_history_manager(hass: HomeAssistant) -> HistoryManager:
    domain_data = hass.data.setdefault(DOMAIN, {})
    mgr = domain_data.get("history")
    if mgr is None:
        mgr = HistoryManager(hass)
        await mgr.async_load()
        domain_data["history"] = mgr
    return mgr

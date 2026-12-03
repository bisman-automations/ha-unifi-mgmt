"""In-memory device list cache with freshness verification."""

from __future__ import annotations

import hashlib
import json
import time
from typing import Any

from homeassistant.core import HomeAssistant

from .const import DEVICE_CACHE_KEY, DEVICE_CACHE_MAX_AGE, DOMAIN


def _fingerprint(devices: list[dict[str, Any]]) -> str:
    """Stable fingerprint of the list for change detection."""
    rows = []
    for d in devices:
        rows.append(
            (
                d.get("device_id"),
                d.get("name"),
                d.get("model"),
                d.get("online"),
                d.get("sw_version"),
                d.get("ip"),
                d.get("clients"),
                d.get("can_restart"),
                d.get("update_available"),
                d.get("role"),
                d.get("site"),
            )
        )
    raw = json.dumps(rows, sort_keys=True, default=str)
    return hashlib.sha1(raw.encode()).hexdigest()[:16]


def get_cache(hass: HomeAssistant) -> dict[str, Any] | None:
    """Return cached payload or None."""
    return hass.data.get(DOMAIN, {}).get(DEVICE_CACHE_KEY)


def set_cache(hass: HomeAssistant, devices: list[dict[str, Any]]) -> dict[str, Any]:
    """Store devices and return the cache record."""
    record = {
        "devices": devices,
        "fingerprint": _fingerprint(devices),
        "updated_at": time.time(),
        "count": len(devices),
    }
    hass.data.setdefault(DOMAIN, {})[DEVICE_CACHE_KEY] = record
    return record


def cache_age_seconds(record: dict[str, Any] | None) -> float | None:
    if not record:
        return None
    return max(0.0, time.time() - float(record.get("updated_at") or 0))


def is_fresh(
    record: dict[str, Any] | None,
    max_age: float = DEVICE_CACHE_MAX_AGE,
) -> bool:
    age = cache_age_seconds(record)
    return age is not None and age <= max_age

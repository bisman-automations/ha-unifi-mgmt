"""Watch UniFi gateways and notify when one goes offline."""

from __future__ import annotations

import logging
from typing import Any

from homeassistant.components import persistent_notification
from homeassistant.const import EVENT_STATE_CHANGED
from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.helpers import device_registry as dr, entity_registry as er

from .const import DOMAIN, ROLE_GATEWAY, UNIFI_DOMAIN
from .roles import classify_device
from .settings import async_get_settings_manager

_LOGGER = logging.getLogger(__name__)


async def async_setup_gateway_monitor(hass: HomeAssistant) -> None:
    """Subscribe to state changes for UniFi gateway trackers."""
    if hass.data.get(DOMAIN, {}).get("gateway_monitor"):
        return

    @callback
    def _on_state(event: Event) -> None:
        entity_id = event.data.get("entity_id")
        if not entity_id or not entity_id.startswith("device_tracker."):
            return
        old = event.data.get("old_state")
        new = event.data.get("new_state")
        if old is None or new is None:
            return
        if old.state != "home" or new.state == "home":
            return

        entity_reg = er.async_get(hass)
        entry = entity_reg.async_get(entity_id)
        if entry is None or entry.device_id is None:
            return
        device_reg = dr.async_get(hass)
        device = device_reg.async_get(entry.device_id)
        if device is None:
            return
        unifi_ids = {
            e.entry_id
            for e in hass.config_entries.async_entries()
            if e.domain == UNIFI_DOMAIN
        }
        if not device.config_entries & unifi_ids:
            return
        if classify_device(device) != ROLE_GATEWAY:
            return

        async def _notify() -> None:
            settings = await async_get_settings_manager(hass)
            if not settings.gateway_offline_notify:
                return
            name = device.name_by_user or device.name or "Gateway"
            persistent_notification.async_create(
                hass,
                f"**{name}** went offline.",
                title="UniFi Mgmt — gateway offline",
                notification_id=f"{DOMAIN}_gateway_offline_{device.id}",
            )
            _LOGGER.warning("UniFi gateway offline: %s (%s)", name, device.id)

        hass.async_create_task(_notify())

    unsub = hass.bus.async_listen(EVENT_STATE_CHANGED, _on_state)
    hass.data.setdefault(DOMAIN, {})["gateway_monitor"] = unsub
    _LOGGER.debug("Gateway offline monitor registered")

"""UniFi Mgmt: sidebar dashboard for UniFi Network devices."""

from __future__ import annotations

import logging

import voluptuous as vol
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.typing import ConfigType

from .const import (
    ATTR_DEVICE_ID,
    ATTR_NOTIFY,
    ATTR_ROLE,
    DOMAIN,
    KIND_RESTART,
    KIND_UPDATE,
    RESTART_ORDER,
    SERVICE_CANCEL_RESTART,
    SERVICE_RESTART_ALL,
    SERVICE_RESTART_DEVICE,
    SERVICE_UPDATE_ALL,
    SOURCE_SCHEDULE,
)
from .history import async_get_history_manager
from .monitor import async_setup_gateway_monitor
from .panel import (
    AlreadyRunning,
    _find_restart_button,
    _is_unifi_device,
    _press_restart,
    async_register_panel,
    async_run_exclusive,
    async_setup_panel_api,
)
from .schedule import async_get_schedule_manager
from .settings import async_get_settings_manager

_LOGGER = logging.getLogger(__name__)

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

PLATFORMS = [
    Platform.BINARY_SENSOR,
    Platform.BUTTON,
    Platform.SELECT,
    Platform.SENSOR,
    Platform.SWITCH,
    Platform.TIME,
]

SERVICE_RESTART_DEVICE_SCHEMA = vol.Schema(
    {
        vol.Required(ATTR_DEVICE_ID): cv.string,
    }
)

SERVICE_RESTART_ALL_SCHEMA = vol.Schema(
    {
        vol.Optional(ATTR_ROLE): vol.In(list(RESTART_ORDER)),
        vol.Optional(ATTR_NOTIFY, default=True): cv.boolean,
    }
)


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Set up UniFi Mgmt."""
    async_setup_panel_api(hass)
    await async_register_panel(hass)

    mgr = await async_get_schedule_manager(hass)
    mgr.set_restart_callback(lambda: _async_scheduled_run(hass))
    await async_get_history_manager(hass)
    await async_get_settings_manager(hass)
    await async_setup_gateway_monitor(hass)

    async def handle_restart_device(call: ServiceCall) -> None:
        device_id = call.data[ATTR_DEVICE_ID]
        device_reg = dr.async_get(hass)
        entity_reg = er.async_get(hass)
        device = device_reg.async_get(device_id)
        if device is None:
            raise ValueError(f"Device not found: {device_id}")
        if not _is_unifi_device(hass, device):
            raise ValueError("Device does not belong to the UniFi integration")
        entity_id = _find_restart_button(hass, device_id, entity_reg)
        if entity_id is None:
            raise ValueError(
                "No restart button for this device (UniFi admin privileges required)"
            )
        await _press_restart(hass, entity_id)
        _LOGGER.info("Service restart_device: %s → %s", device_id, entity_id)

    async def _run(call: ServiceCall, kind: str) -> None:
        try:
            await async_run_exclusive(
                hass,
                kind,
                role_filter=call.data.get(ATTR_ROLE),
                notify=call.data.get(ATTR_NOTIFY, True),
            )
        except AlreadyRunning as err:
            raise HomeAssistantError(str(err)) from err

    async def handle_restart_all(call: ServiceCall) -> None:
        await _run(call, KIND_RESTART)

    async def handle_update_all(call: ServiceCall) -> None:
        await _run(call, KIND_UPDATE)

    hass.services.async_register(
        DOMAIN,
        SERVICE_RESTART_DEVICE,
        handle_restart_device,
        schema=SERVICE_RESTART_DEVICE_SCHEMA,
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_RESTART_ALL,
        handle_restart_all,
        schema=SERVICE_RESTART_ALL_SCHEMA,
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_UPDATE_ALL,
        handle_update_all,
        schema=SERVICE_RESTART_ALL_SCHEMA,
    )

    async def handle_cancel_restart(call: ServiceCall) -> None:
        domain_data = hass.data.setdefault(DOMAIN, {})
        if not domain_data.get("restart_all_running"):
            return
        domain_data["cancel_restart"] = True

    hass.services.async_register(
        DOMAIN,
        SERVICE_CANCEL_RESTART,
        handle_cancel_restart,
    )
    return True


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up UniFi Mgmt from a config entry."""
    await async_register_panel(hass, update=True)
    mgr = await async_get_schedule_manager(hass)
    mgr.set_restart_callback(lambda: _async_scheduled_run(hass))
    await async_setup_gateway_monitor(hass)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a config entry."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def _async_scheduled_run(hass: HomeAssistant) -> None:
    """The schedule's ordered restart; skipped while another run is going."""
    try:
        await async_run_exclusive(hass, KIND_RESTART, source=SOURCE_SCHEDULE)
    except AlreadyRunning:
        _LOGGER.warning("Scheduled ordered restart skipped: another run is going")

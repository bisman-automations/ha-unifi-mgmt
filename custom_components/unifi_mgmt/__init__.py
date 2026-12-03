"""UniFi Mgmt: sidebar dashboard for UniFi Network devices."""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.typing import ConfigType

from .const import DOMAIN
from .panel import async_ordered_restart, async_register_panel, async_setup_panel_api
from .schedule import async_get_schedule_manager

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Set up UniFi Mgmt."""
    async_setup_panel_api(hass)
    await async_register_panel(hass)

    # Ensure schedule manager is loaded and wired even before a config entry
    mgr = await async_get_schedule_manager(hass)
    mgr.set_restart_callback(lambda: async_ordered_restart(hass))
    return True


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up UniFi Mgmt from a config entry."""
    await async_register_panel(hass, update=True)
    mgr = await async_get_schedule_manager(hass)
    mgr.set_restart_callback(lambda: async_ordered_restart(hass))
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a config entry."""
    return True

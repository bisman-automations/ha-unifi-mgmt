"""Config flow for UniFi Mgmt."""

from __future__ import annotations

from typing import Any

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr

from .const import DOMAIN, UNIFI_DOMAIN


async def _async_has_unifi(hass: HomeAssistant) -> bool:
    """Return True if at least one UniFi Network integration entry exists."""
    return any(
        entry.domain == UNIFI_DOMAIN for entry in hass.config_entries.async_entries()
    )


class UnifiMgmtConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle a config flow for UniFi Mgmt."""

    VERSION = 1

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Handle the initial step."""
        if self._async_current_entries():
            return self.async_abort(reason="single_instance_allowed")

        if not await _async_has_unifi(self.hass):
            return self.async_abort(reason="no_unifi")

        if user_input is not None:
            return self.async_create_entry(title="UniFi Mgmt", data={})

        return self.async_show_form(step_id="user")

    async def async_step_import(
        self, user_input: dict[str, Any]
    ) -> ConfigFlowResult:
        """Handle import from YAML (not used)."""
        return await self.async_step_user(user_input)

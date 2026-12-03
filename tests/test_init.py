"""Basic tests for UniFi Mgmt."""

from __future__ import annotations

from homeassistant.core import HomeAssistant
from homeassistant.setup import async_setup_component
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.unifi_mgmt.const import DOMAIN


async def test_setup_component(hass: HomeAssistant) -> None:
    """The integration domain can be set up."""
    assert await async_setup_component(hass, DOMAIN, {})
    await hass.async_block_till_done()


async def test_config_entry(hass: HomeAssistant) -> None:
    """A config entry can be set up when UniFi is present."""
    # Simulate a UniFi entry so the flow would succeed in real use.
    unifi_entry = MockConfigEntry(domain="unifi", data={}, title="UniFi Network")
    unifi_entry.add_to_hass(hass)

    entry = MockConfigEntry(domain=DOMAIN, data={}, title="UniFi Mgmt")
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

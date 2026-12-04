"""Device list, ordered restart and diagnostics against Home Assistant's registries."""

from __future__ import annotations

from unittest.mock import patch

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_mock_service,
)

from custom_components.unifi_mgmt import panel
from custom_components.unifi_mgmt.const import DOMAIN
from custom_components.unifi_mgmt.diagnostics import (
    async_get_config_entry_diagnostics,
)
from custom_components.unifi_mgmt.settings import async_get_settings_manager

MAC_AP = "aa:bb:cc:00:00:01"
MAC_SW = "aa:bb:cc:00:00:02"


@pytest.fixture
async def unifi(hass: HomeAssistant):
    """A UniFi entry with a switch and an access point, each with a restart button."""
    entry = MockConfigEntry(domain="unifi", data={}, title="UniFi Network")
    entry.add_to_hass(hass)
    other = MockConfigEntry(domain="other", data={}, title="Other")
    other.add_to_hass(hass)
    device_reg = dr.async_get(hass)
    entity_reg = er.async_get(hass)
    made = {}
    for key, mac, model, name in (
        ("sw", MAC_SW, "USW-Flex", "Office Switch"),
        ("ap", MAC_AP, "U6-LR", "Hall AP"),
    ):
        device = device_reg.async_get_or_create(
            config_entry_id=entry.entry_id,
            identifiers={("unifi", mac)},
            connections={(dr.CONNECTION_NETWORK_MAC, mac)},
            manufacturer="Ubiquiti Networks",
            model=model,
            name=name,
        )
        button = entity_reg.async_get_or_create(
            "button",
            "unifi",
            f"device_restart-{mac}",
            config_entry=entry,
            device_id=device.id,
            original_name="Restart",
        )
        hass.states.async_set(button.entity_id, "unknown")
        made[key] = (device, button.entity_id)
    # A device of another integration is never listed.
    device_reg.async_get_or_create(
        config_entry_id=other.entry_id,
        identifiers={("other", "x")},
        manufacturer="Ubiquiti Networks",
        model="USW-Lite",
        name="Not UniFi",
    )
    return entry, made


async def test_lists_only_unifi_devices(hass: HomeAssistant, unifi) -> None:
    devices = panel._build_device_list(hass)
    assert sorted(d["name"] for d in devices) == ["Hall AP", "Office Switch"]
    assert all(d["can_restart"] for d in devices)


async def test_clients_named_like_hardware_are_not_listed(
    hass: HomeAssistant, unifi
) -> None:
    """A UniFi client called "... Light Switch" is not a UniFi switch."""
    entry, _made = unifi
    dr.async_get(hass).async_get_or_create(
        config_entry_id=entry.entry_id,
        connections={(dr.CONNECTION_NETWORK_MAC, "aa:bb:cc:00:00:99")},
        manufacturer="Lutron Electronics",
        name="Front Light Switch",
    )
    devices = panel._build_device_list(hass)
    assert sorted(d["name"] for d in devices) == ["Hall AP", "Office Switch"]


async def test_ip_from_tracker_with_same_mac(hass: HomeAssistant, unifi) -> None:
    """A tracker that isn't on the device still gives it its IP, by MAC."""
    hass.states.async_set(
        "device_tracker.hall_ap",
        "home",
        {"mac": MAC_AP.upper(), "ip": "192.0.2.10", "source_type": "router"},
    )
    devices = {d["name"]: d for d in panel._build_device_list(hass)}
    assert devices["Hall AP"]["ip"] == "192.0.2.10"
    assert devices["Office Switch"]["ip"] is None


async def test_cancelled_run_stops_and_says_so(hass: HomeAssistant, unifi) -> None:
    settings = await async_get_settings_manager(hass)
    await settings.async_update(
        {"delay_between_devices": 0, "delay_between_roles": 0, "skip_offline": False}
    )
    pressed = []

    async def press(hass_, entity_id):
        pressed.append(entity_id)
        hass.data[DOMAIN]["cancel_restart"] = True

    with patch.object(panel, "_press_restart", press):
        summary = await panel.async_ordered_restart(hass, notify=False)

    assert len(pressed) == 1
    assert summary["status"] == "cancelled"
    assert summary["started_at"] and summary["finished_at"]
    progress = hass.data[DOMAIN]["restart_progress"]
    assert progress["phase"] == "cancelled"
    assert progress["running"] is False
    assert progress["index"] == 1 and progress["total"] == 2
    assert progress["finished_at"] == summary["finished_at"]


async def test_finished_run_has_times(hass: HomeAssistant, unifi) -> None:
    settings = await async_get_settings_manager(hass)
    await settings.async_update({"delay_between_devices": 0, "delay_between_roles": 0})
    calls = async_mock_service(hass, "button", "press")
    summary = await panel.async_ordered_restart(hass, notify=False)
    assert summary["status"] == "completed" and summary["restarted"] == 2
    assert len(calls) == 2
    progress = hass.data[DOMAIN]["restart_progress"]
    assert progress["phase"] == "done" and progress["index"] == 2
    assert progress["started_at"] <= progress["finished_at"]


async def test_diagnostics_show_where_an_ip_could_come_from(
    hass: HomeAssistant, unifi
) -> None:
    entry, made = unifi
    entity_reg = er.async_get(hass)
    device, _ = made["sw"]
    tracker = entity_reg.async_get_or_create(
        "device_tracker", "unifi", f"tracker-{MAC_SW}", device_id=device.id
    )
    hass.states.async_set(
        tracker.entity_id, "home", {"ip": "192.0.2.20", "mac": MAC_SW}
    )
    mine = MockConfigEntry(domain=DOMAIN, data={}, title="UniFi Mgmt")
    mine.add_to_hass(hass)
    diag = await async_get_config_entry_diagnostics(hass, mine)
    switch = next(d for d in diag["devices"] if d["name"] == "Office Switch")
    assert switch["ip"] == "**REDACTED**" and switch["ip_found"] is True
    shape = next(e for e in switch["entities"] if e["domain"] == "device_tracker")
    assert shape["ip_in"] == ["ip"] and "mac" in shape["attributes"]
    assert "192.0.2.20" not in str(diag)


async def test_gateway_offline_alert(hass: HomeAssistant) -> None:
    from homeassistant.components import persistent_notification

    from custom_components.unifi_mgmt.monitor import async_setup_gateway_monitor

    entry = MockConfigEntry(domain="unifi", data={}, title="UniFi Network")
    entry.add_to_hass(hass)
    device = dr.async_get(hass).async_get_or_create(
        config_entry_id=entry.entry_id,
        identifiers={("unifi", "gw")},
        manufacturer="Ubiquiti Networks",
        model="UDM-SE",
        name="Gateway",
    )
    tracker = er.async_get(hass).async_get_or_create(
        "device_tracker", "unifi", "gw", config_entry=entry, device_id=device.id
    )
    hass.states.async_set(tracker.entity_id, "home")
    await async_setup_gateway_monitor(hass)
    with patch.object(persistent_notification, "async_create") as create:
        hass.states.async_set("sensor.unrelated", "1")
        hass.states.async_set(tracker.entity_id, "not_home")
        await hass.async_block_till_done()
    assert create.call_count == 1
    assert "Gateway" in create.call_args.args[1]

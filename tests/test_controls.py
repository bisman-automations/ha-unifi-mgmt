"""The UniFi Mgmt device's controls, and the Network tab's data."""

from __future__ import annotations

from datetime import time

from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_mock_service,
)

from custom_components.unifi_mgmt import network_monitor
from custom_components.unifi_mgmt.const import DOMAIN
from custom_components.unifi_mgmt.settings import async_get_settings_manager


async def _setup(hass: HomeAssistant) -> tuple[MockConfigEntry, callable]:
    MockConfigEntry(domain="unifi", data={}, title="UniFi Network").add_to_hass(hass)
    mine = MockConfigEntry(domain=DOMAIN, data={}, title="UniFi Mgmt")
    mine.add_to_hass(hass)
    assert await hass.config_entries.async_setup(mine.entry_id)
    await hass.async_block_till_done()
    entity_reg = er.async_get(hass)

    def entity_id(domain: str, key: str) -> str:
        found = entity_reg.async_get_entity_id(domain, DOMAIN, f"{mine.entry_id}_{key}")
        assert found, f"{domain} {key}"
        return found

    return mine, entity_id


async def test_schedule_controls(hass: HomeAssistant) -> None:
    mine, entity_id = await _setup(hass)
    switch = entity_id("switch", "scheduled_restart")
    select = entity_id("select", "schedule_frequency")
    when = entity_id("time", "schedule_time")
    assert hass.states.get(switch).state == "off"
    assert hass.states.get(select).state == "off"
    assert hass.states.get(when).state == "03:00:00"

    # Turning the schedule on with nothing set picks weekly.
    await hass.services.async_call(
        "switch", "turn_on", {"entity_id": switch}, blocking=True
    )
    mgr = hass.data[DOMAIN]["schedule"]
    assert mgr.data["frequency"] == "weekly" and mgr.data["enabled"] is True
    assert hass.states.get(select).state == "weekly"
    assert hass.states.get(switch).state == "on"

    await hass.services.async_call(
        "time", "set_value", {"entity_id": when, "time": "04:15:00"}, blocking=True
    )
    assert (mgr.data["hour"], mgr.data["minute"]) == (4, 15)
    assert hass.states.get(when).state == time(4, 15).isoformat()

    await hass.services.async_call(
        "select",
        "select_option",
        {"entity_id": select, "option": "monthly"},
        blocking=True,
    )
    assert mgr.data["frequency"] == "monthly"

    await hass.services.async_call(
        "switch", "turn_off", {"entity_id": switch}, blocking=True
    )
    assert mgr.data["enabled"] is False and mgr.data["next_run"] is None
    assert hass.states.get(switch).state == "off"
    await mgr.async_update({"frequency": "off"})
    assert await hass.config_entries.async_unload(mine.entry_id)


async def test_wait_switch_follows_the_page(hass: HomeAssistant) -> None:
    mine, entity_id = await _setup(hass)
    wait = entity_id("switch", "wait_for_online")
    assert hass.states.get(wait).state == "on"
    settings = await async_get_settings_manager(hass)
    await settings.async_update({"wait_for_online": False})  # from the page
    await hass.async_block_till_done()
    assert hass.states.get(wait).state == "off"
    await hass.services.async_call(
        "switch", "turn_on", {"entity_id": wait}, blocking=True
    )
    assert settings.wait_for_online is True
    assert await hass.config_entries.async_unload(mine.entry_id)


async def test_run_buttons(hass: HomeAssistant) -> None:
    mine, entity_id = await _setup(hass)
    finished = []
    hass.bus.async_listen(
        "unifi_mgmt_restart_finished", lambda e: finished.append(e.data["kind"])
    )
    await hass.services.async_call(
        "button",
        "press",
        {"entity_id": entity_id("button", "update_all")},
        blocking=True,
    )
    await hass.async_block_till_done()
    assert finished == ["update"]

    # Cancel asks the running run to stop.
    hass.data[DOMAIN]["restart_all_running"] = True
    await hass.services.async_call(
        "button",
        "press",
        {"entity_id": entity_id("button", "cancel_run")},
        blocking=True,
    )
    assert hass.data[DOMAIN]["cancel_restart"] is True
    hass.data[DOMAIN]["restart_all_running"] = False
    assert await hass.config_entries.async_unload(mine.entry_id)


async def test_network_tab_reads_unifi_network_monitor(hass: HomeAssistant) -> None:
    assert network_monitor.build_network(hass) == {
        "available": False,
        "sections": [],
        "buttons": [],
    }
    monitor = MockConfigEntry(domain="unifi_network_monitor", data={}, title="UNM")
    monitor.add_to_hass(hass)
    entity_reg = er.async_get(hass)

    def add(domain, key, state, attrs=None, disabled=False):
        ent = entity_reg.async_get_or_create(
            domain,
            "unifi_network_monitor",
            f"unm_{key}",
            config_entry=monitor,
            translation_key=key,
            disabled_by=er.RegistryEntryDisabler.INTEGRATION if disabled else None,
        )
        if not disabled:
            hass.states.async_set(ent.entity_id, state, attrs or {})
        return ent.entity_id

    add("binary_sensor", "gateway_internet", "on", {"device_class": "connectivity"})
    add("sensor", "health_wan1_latency_avg", "12", {"unit_of_measurement": "ms"})
    add("sensor", "gateway_wan2_isp", "unknown")  # single WAN: left out
    add("sensor", "gateway_wan1_month_total", "123.4", {"unit_of_measurement": "GB"})
    add("sensor", "gateway_cpu", "5", disabled=True)  # not one we show anyway
    add("sensor", "gateway_last_high", "Disabled", disabled=True)
    speedtest = add("button", "gateway_wan1_speedtest", "unknown")
    add("sensor", "some_new_key", "1")

    data = network_monitor.build_network(hass)
    assert data["available"] is True
    sections = {s["key"]: [i["key"] for i in s["items"]] for s in data["sections"]}
    assert sections == {
        "internet": ["gateway_internet", "health_wan1_latency_avg"],
        "usage": ["gateway_wan1_month_total"],
    }
    latency = data["sections"][0]["items"][1]
    assert latency["state"] == "12" and latency["unit"] == "ms"
    assert data["buttons"] == [
        {
            "key": "gateway_wan1_speedtest",
            "label": "Run WAN1 speedtest",
            "entity_id": speedtest,
        }
    ]
    assert network_monitor.button_entity(hass, "gateway_wan1_speedtest") == speedtest
    assert network_monitor.button_entity(hass, "gateway_wan2_speedtest") is None
    assert network_monitor.button_entity(hass, "gateway_cpu") is None

    pressed = async_mock_service(hass, "button", "press")
    from custom_components.unifi_mgmt import panel

    await panel._press_restart(hass, speedtest)
    assert pressed[0].data["entity_id"] == speedtest

"""Waiting for devices, ordered updates, entities, alerts, PoE ports, repairs
and busy access points."""

from __future__ import annotations

import asyncio
from unittest.mock import patch

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import issue_registry as ir
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_mock_service,
)

from custom_components.unifi_mgmt import panel
from custom_components.unifi_mgmt.const import (
    DOMAIN,
    ISSUE_NO_RESTART_BUTTON,
    ISSUE_SCHEDULED_RUN,
    KIND_UPDATE,
    SOURCE_SCHEDULE,
)
from custom_components.unifi_mgmt.settings import async_get_settings_manager

DEVICES = (
    # key, mac, model, name
    ("gw", "aa:bb:cc:00:01:01", "UDM-SE", "Rack Gateway"),
    ("sw", "aa:bb:cc:00:01:02", "USW-Lite-8-PoE", "Office Switch"),
    ("ap", "aa:bb:cc:00:01:03", "U6-LR", "Hall AP"),
)


@pytest.fixture
async def net(hass: HomeAssistant):
    """A gateway, a switch with two PoE ports and an AP, each with a tracker."""
    entry = MockConfigEntry(domain="unifi", data={}, title="UniFi Network")
    entry.add_to_hass(hass)
    device_reg = dr.async_get(hass)
    entity_reg = er.async_get(hass)
    made: dict[str, dict] = {}
    for key, mac, model, name in DEVICES:
        device = device_reg.async_get_or_create(
            config_entry_id=entry.entry_id,
            identifiers={("unifi", mac)},
            connections={(dr.CONNECTION_NETWORK_MAC, mac)},
            manufacturer="Ubiquiti Networks",
            model=model,
            name=name,
        )

        def add(domain, uid, original_name, state, attrs=None, device=device):
            ent = entity_reg.async_get_or_create(
                domain,
                "unifi",
                uid,
                config_entry=entry,
                device_id=device.id,
                original_name=original_name,
            )
            hass.states.async_set(ent.entity_id, state, attrs or {})
            return ent.entity_id

        made[key] = {
            "device": device,
            "restart": add("button", f"device_restart-{mac}", "Restart", "unknown"),
            "tracker": add(
                "device_tracker", f"tracker-{mac}", None, "home", {"mac": mac}
            ),
            "update": add(
                "update",
                f"device_update-{mac}",
                None,
                "on",
                {"installed_version": "1.0", "latest_version": "1.1"},
            ),
        }
        if key == "sw":
            made[key]["ports"] = [
                add(
                    "button",
                    f"power_cycle-{mac}_{n}",
                    f"Port {n} PoE power cycle",
                    "unknown",
                )
                for n in (10, 2)
            ]
        if key == "ap":
            add("sensor", f"clients-{mac}", "Clients", "30")
    settings = await async_get_settings_manager(hass)
    await settings.async_update({"delay_between_devices": 0, "delay_between_roles": 0})
    return entry, made


@pytest.fixture(autouse=True)
def fast_waits():
    with (
        patch.object(panel, "ONLINE_POLL_SECONDS", 0.01),
        patch.object(panel, "GO_OFFLINE_GRACE_SECONDS", 0.05),
    ):
        yield


def _bounce(hass: HomeAssistant, tracker: str, *, back: bool = True) -> None:
    """The tracker drops off right away and (maybe) comes back a bit later."""
    hass.states.async_set(tracker, "not_home")

    async def later():
        await asyncio.sleep(0.03)
        hass.states.async_set(tracker, "home")

    if back:
        hass.async_create_task(later())


async def test_waits_for_each_device_to_come_back(hass: HomeAssistant, net) -> None:
    _entry, made = net
    trackers = {d["restart"]: d["tracker"] for d in made.values()}
    order = []

    async def press(hass_, entity_id):
        order.append(entity_id)
        _bounce(hass, trackers[entity_id])

    with patch.object(panel, "_press_restart", press):
        summary = await panel.async_ordered_restart(hass, notify=False)

    assert summary["status"] == "completed"
    assert order == [made[k]["restart"] for k in ("gw", "sw", "ap")]
    assert all(r["back"] is True for r in summary["results"])


async def test_run_stops_when_a_device_does_not_come_back(
    hass: HomeAssistant, net
) -> None:
    _entry, made = net
    settings = await async_get_settings_manager(hass)
    # Below the 30 s the page allows, so the test doesn't wait.
    settings._data["online_timeout"] = 0.1
    pressed = []

    async def press(hass_, entity_id):
        pressed.append(entity_id)
        _bounce(hass, made["gw"]["tracker"], back=False)

    with patch.object(panel, "_press_restart", press):
        summary = await panel.async_ordered_restart(hass, notify=False)

    assert pressed == [made["gw"]["restart"]]
    assert summary["status"] == "stopped"
    assert summary["results"][0]["back"] is False
    assert "Rack Gateway" in summary["stopped_reason"]
    assert hass.data[DOMAIN]["restart_progress"]["phase"] == "stopped"


async def test_no_tracker_means_no_wait(hass: HomeAssistant, net) -> None:
    _entry, made = net
    for d in made.values():
        hass.states.async_remove(d["tracker"])
    async_mock_service(hass, "button", "press")
    summary = await panel.async_ordered_restart(hass, notify=False)
    assert summary["status"] == "completed"
    assert {r["back"] for r in summary["results"]} == {None}


async def test_ordered_update_installs_in_order(hass: HomeAssistant, net) -> None:
    _entry, made = net
    settings = await async_get_settings_manager(hass)
    await settings.async_update({"wait_for_online": False})
    hass.states.async_set(made["sw"]["update"], "off")  # already up to date
    installs = async_mock_service(hass, "update", "install")
    presses = async_mock_service(hass, "button", "press")

    summary = await panel.async_ordered_update(hass, notify=False)

    assert [c.data["entity_id"] for c in installs] == [
        made["gw"]["update"],
        made["ap"]["update"],
    ]
    assert not presses
    assert summary["kind"] == KIND_UPDATE and summary["restarted"] == 2
    assert {r["status"] for r in summary["results"]} == {"update_requested"}


async def test_poe_ports_are_listed_not_used_as_restart(
    hass: HomeAssistant, net
) -> None:
    _entry, made = net
    settings = await async_get_settings_manager(hass)
    await settings.async_update({"restart_mode": "hard", "wait_for_online": False})
    switch = next(
        d for d in panel._build_device_list(hass) if d["name"] == "Office Switch"
    )
    assert [p["name"] for p in switch["poe_ports"]] == ["Port 2", "Port 10"]
    assert switch["restart_entity_id"] == made["sw"]["restart"]
    assert switch["can_hard_restart"] is False

    calls = async_mock_service(hass, "button", "press")
    await panel.async_ordered_restart(hass, role_filter="switch", notify=False)
    assert len(calls) == 1
    assert calls[0].data["entity_id"] == made["sw"]["restart"]


async def test_busy_access_point_is_skipped(hass: HomeAssistant, net) -> None:
    settings = await async_get_settings_manager(hass)
    await settings.async_update({"skip_busy_clients": 20, "wait_for_online": False})
    async_mock_service(hass, "button", "press")
    summary = await panel.async_ordered_restart(hass, notify=False)
    ap = next(r for r in summary["results"] if r["name"] == "Hall AP")
    assert ap["status"] == "skipped_busy" and ap["clients"] == 30
    assert summary["restarted"] == 2 and summary["skipped"] == 1

    await settings.async_update({"skip_busy_clients": 50})
    summary = await panel.async_ordered_restart(hass, notify=False)
    assert summary["restarted"] == 3


async def test_results_go_to_the_notify_target(hass: HomeAssistant, net) -> None:
    settings = await async_get_settings_manager(hass)
    await settings.async_update(
        {"notify_target": "notify.phone", "wait_for_online": False}
    )
    assert settings.notify_target == "phone"
    sent = async_mock_service(hass, "notify", "phone")
    async_mock_service(hass, "button", "press")
    await panel.async_ordered_restart(hass, notify=True)
    await hass.async_block_till_done()
    # Only the result is pushed; "started" stays in Home Assistant.
    assert len(sent) == 1
    assert sent[0].data["title"] == "UniFi Mgmt"
    assert "finished: 3 requested" in sent[0].data["message"]


async def test_missing_notify_target_does_not_break_the_run(
    hass: HomeAssistant, net
) -> None:
    settings = await async_get_settings_manager(hass)
    await settings.async_update({"notify_target": "gone", "wait_for_online": False})
    async_mock_service(hass, "button", "press")
    summary = await panel.async_ordered_restart(hass, notify=True)
    assert summary["status"] == "completed"


async def test_repair_for_device_without_restart_button(
    hass: HomeAssistant, net
) -> None:
    _entry, made = net
    er.async_get(hass).async_update_entity(
        made["ap"]["restart"], disabled_by=er.RegistryEntryDisabler.USER
    )
    issues = ir.async_get(hass)
    panel.async_update_button_issue(hass, panel._build_device_list(hass), set())
    issue = issues.async_get_issue(DOMAIN, ISSUE_NO_RESTART_BUTTON)
    assert issue is not None
    assert issue.translation_placeholders == {"devices": "Hall AP"}

    # Excluding the device clears it.
    excluded = {made["ap"]["device"].id}
    panel.async_update_button_issue(hass, panel._build_device_list(hass), excluded)
    assert issues.async_get_issue(DOMAIN, ISSUE_NO_RESTART_BUTTON) is None


async def test_repair_when_a_scheduled_run_goes_wrong(hass: HomeAssistant, net) -> None:
    settings = await async_get_settings_manager(hass)
    await settings.async_update({"wait_for_online": False})
    issues = ir.async_get(hass)

    async def fail(hass_, entity_id):
        raise RuntimeError("controller said no")

    with patch.object(panel, "_press_restart", fail):
        await panel.async_ordered_restart(hass, notify=False, source=SOURCE_SCHEDULE)
    issue = issues.async_get_issue(DOMAIN, ISSUE_SCHEDULED_RUN)
    assert issue is not None
    assert "Rack Gateway" in issue.translation_placeholders["detail"]

    # A manual run doesn't touch it; the next good scheduled run clears it.
    async_mock_service(hass, "button", "press")
    await panel.async_ordered_restart(hass, notify=False)
    assert issues.async_get_issue(DOMAIN, ISSUE_SCHEDULED_RUN) is not None
    await panel.async_ordered_restart(hass, notify=False, source=SOURCE_SCHEDULE)
    assert issues.async_get_issue(DOMAIN, ISSUE_SCHEDULED_RUN) is None


async def test_only_one_run_at_a_time(hass: HomeAssistant, net) -> None:
    hass.data.setdefault(DOMAIN, {})["restart_all_running"] = True
    with pytest.raises(panel.AlreadyRunning):
        await panel.async_run_exclusive(hass, KIND_UPDATE)


async def test_entities(hass: HomeAssistant, net) -> None:
    mine = MockConfigEntry(domain=DOMAIN, data={}, title="UniFi Mgmt")
    mine.add_to_hass(hass)
    assert await hass.config_entries.async_setup(mine.entry_id)
    await hass.async_block_till_done()
    entity_reg = er.async_get(hass)

    def entity_id(domain, key):
        return entity_reg.async_get_entity_id(domain, DOMAIN, f"{mine.entry_id}_{key}")

    next_restart = entity_id("sensor", "next_restart")
    last_run = entity_id("sensor", "last_run")
    running = entity_id("binary_sensor", "running")
    assert hass.states.get(next_restart).state == "unknown"
    assert hass.states.get(last_run).state == "unknown"
    assert hass.states.get(running).state == "off"

    mgr = hass.data[DOMAIN]["schedule"]
    await mgr.async_update({"frequency": "weekly", "weekday": 0, "hour": 3})
    await hass.async_block_till_done()
    assert hass.states.get(next_restart).state not in ("unknown", "unavailable")

    settings = await async_get_settings_manager(hass)
    await settings.async_update({"wait_for_online": False})
    seen_running = []

    async def press(hass_, entity_id_):
        seen_running.append(hass.states.get(running).state)

    with patch.object(panel, "_press_restart", press):
        await panel.async_ordered_restart(hass, notify=False)
    await hass.async_block_till_done()
    assert seen_running == ["on", "on", "on"]
    assert hass.states.get(running).state == "off"
    state = hass.states.get(last_run)
    assert state.state == "completed"
    assert state.attributes["requested"] == 3
    assert state.attributes["kind"] == "restart"

    assert await hass.config_entries.async_unload(mine.entry_id)
    await mgr.async_update({"frequency": "off"})  # no timer left behind


async def test_connected_devices(hass: HomeAssistant, net) -> None:
    entry, made = net
    entity_reg = er.async_get(hass)
    ap_mac = DEVICES[2][1]

    def client(mac, state, **attrs):
        ent = entity_reg.async_get_or_create(
            "device_tracker", "unifi", f"default-{mac}", config_entry=entry
        )
        hass.states.async_set(ent.entity_id, state, {"mac": mac, **attrs})

    client(
        "11:22:33:44:55:01",
        "home",
        friendly_name="Front Light Switch",
        ip="192.0.2.50",
        essid="Home",
        ap_mac=ap_mac.upper(),
        oui="Lutron Electronics",
    )
    client("11:22:33:44:55:02", "home", friendly_name="Desk PC", ip="192.0.2.51")
    client("11:22:33:44:55:03", "not_home", friendly_name="Old Phone")

    hardware = panel._build_device_list(hass)
    clients = {c["name"]: c for c in panel._build_client_list(hass, hardware)}

    # UniFi hardware is on the other tab, not here.
    assert set(clients) == {"Front Light Switch", "Desk PC", "Old Phone"}
    switch = clients["Front Light Switch"]
    assert switch["online"] is True and switch["wired"] is False
    assert switch["connected_to"] == "Hall AP" and switch["essid"] == "Home"
    assert switch["manufacturer"] == "Lutron Electronics"
    assert clients["Desk PC"]["wired"] is True
    assert clients["Desk PC"]["connected_to"] is None
    assert clients["Old Phone"]["online"] is False
    assert clients["Old Phone"]["wired"] is None
    # Online first.
    assert list(clients)[-1] == "Old Phone"


async def test_connected_device_found_without_deprecated_lookup(
    hass: HomeAssistant, net
) -> None:
    """A client's own device (another integration's, by MAC) gives its name,
    found with async_get_devices: async_get_device is deprecated from Home
    Assistant 2026.10 and removed in 2027.8 (1.2.1)."""
    entry, _made = net
    entity_reg = er.async_get(hass)
    device_reg = dr.async_get(hass)
    other = MockConfigEntry(domain="shelly")
    other.add_to_hass(hass)
    plug = device_reg.async_get_or_create(
        config_entry_id=other.entry_id,
        connections={(dr.CONNECTION_NETWORK_MAC, "11:22:33:44:55:09")},
        name="Porch Plug",
        manufacturer="Shelly",
    )
    ent = entity_reg.async_get_or_create(
        "device_tracker", "unifi", "default-11:22:33:44:55:09", config_entry=entry
    )
    hass.states.async_set(ent.entity_id, "home", {"mac": "11:22:33:44:55:09"})

    hardware = panel._build_device_list(hass)
    with patch.object(
        dr.DeviceRegistry,
        "async_get_device",
        side_effect=AssertionError("deprecated lookup"),
    ):
        [client] = panel._build_client_list(hass, hardware)
    assert client["device_id"] == plug.id
    assert client["name"] == "Porch Plug"
    assert client["manufacturer"] == "Shelly"

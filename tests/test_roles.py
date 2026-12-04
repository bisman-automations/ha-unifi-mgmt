"""Tests for UniFi Mgmt role classification and virtual filter."""

from __future__ import annotations

from types import SimpleNamespace

from custom_components.unifi_mgmt.const import ROLE_AP, ROLE_GATEWAY, ROLE_SWITCH
from custom_components.unifi_mgmt.panel import _build_restart_plan, _is_virtual_device
from custom_components.unifi_mgmt.roles import classify_device, role_label


def _dev(**kwargs):
    defaults = {
        "model": "",
        "name": "",
        "name_by_user": None,
        "manufacturer": "Ubiquiti",
    }
    defaults.update(kwargs)
    return SimpleNamespace(**defaults)


def test_classify_gateway():
    assert classify_device(_dev(model="UDM-SE", name="Gateway")) == ROLE_GATEWAY


def test_classify_switch():
    assert classify_device(_dev(model="USW-Flex", name="Office Switch")) == ROLE_SWITCH


def test_classify_ap():
    assert classify_device(_dev(model="U6-LR", name="Hall AP")) == ROLE_AP


def test_role_label():
    assert role_label(ROLE_GATEWAY) == "Gateway"


def test_virtual_wlan():
    assert _is_virtual_device(_dev(model="UniFi WLAN", name="Guest")) is True


def test_virtual_network_app():
    assert (
        _is_virtual_device(_dev(model="UniFi Network Application", name="Controller"))
        is True
    )


def test_hardware_not_virtual():
    assert _is_virtual_device(_dev(model="U6-LR", name="AP")) is False


def test_build_restart_plan_custom_order():
    devices = [
        {
            "device_id": "a",
            "name": "AP",
            "role": "ap",
            "can_restart": True,
            "restart_entity_id": "button.a",
        },
        {
            "device_id": "g",
            "name": "GW",
            "role": "gateway",
            "can_restart": True,
            "restart_entity_id": "button.g",
        },
        {
            "device_id": "s",
            "name": "SW",
            "role": "switch",
            "can_restart": True,
            "restart_entity_id": "button.s",
        },
    ]
    default = _build_restart_plan(devices, role_filter=None, custom_order=None)
    assert [d["device_id"] for d in default] == ["g", "s", "a"]

    custom = _build_restart_plan(
        devices, role_filter=None, custom_order=["a", "g", "s"]
    )
    assert [d["device_id"] for d in custom] == ["a", "g", "s"]

    role_only = _build_restart_plan(
        devices, role_filter="ap", custom_order=["g", "s", "a"]
    )
    assert [d["device_id"] for d in role_only] == ["a"]

"""Read the UniFi Network Monitor integration's entities for the Network tab.

UniFi Network Monitor (github.com/PlayFaster/ha-unifi-network-monitor) adds
what the UniFi Network integration doesn't: internet and WAN status, data
usage, speedtests, UniFi alerts, rogue access points and gateway health.
UniFi Mgmt doesn't talk to it; it reads its entities from the entity
registry by their translation keys, which stay put when entities are
renamed. Anything missing (not set up, a group turned off, a disabled
entity) is just left out.
"""

from __future__ import annotations

from typing import Any

from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import entity_registry as er

MONITOR_DOMAIN = "unifi_network_monitor"

# (section, translation key, label). Order is the order on the page.
FIELDS: tuple[tuple[str, str, str], ...] = (
    ("internet", "gateway_internet", "Internet"),
    ("internet", "health_all_ok", "Network problem"),
    ("internet", "gateway_wan_mode", "Multi-WAN mode"),
    ("internet", "gateway_wan1_up", "WAN1 link"),
    ("internet", "gateway_wan1_active", "WAN1 in use"),
    ("internet", "health_wan1_latency_avg", "WAN1 latency"),
    ("internet", "gateway_wan1_isp", "WAN1 ISP"),
    ("internet", "gateway_wan2_up", "WAN2 link"),
    ("internet", "gateway_wan2_active", "WAN2 in use"),
    ("internet", "health_wan2_latency_avg", "WAN2 latency"),
    ("internet", "gateway_wan2_isp", "WAN2 ISP"),
    ("usage", "gateway_wan1_today_total", "WAN1 today"),
    ("usage", "gateway_wan1_month_total", "WAN1 this month"),
    ("usage", "gateway_wan1_month_projected", "WAN1 month projected"),
    ("usage", "gateway_wan2_today_total", "WAN2 today"),
    ("usage", "gateway_wan2_month_total", "WAN2 this month"),
    ("usage", "gateway_wan2_month_projected", "WAN2 month projected"),
    ("speedtest", "gateway_wan1_speedtest_download", "WAN1 download"),
    ("speedtest", "gateway_wan1_speedtest_upload", "WAN1 upload"),
    ("speedtest", "gateway_wan1_speedtest_ping", "WAN1 ping"),
    ("speedtest", "gateway_wan1_speedtest_lastrun", "WAN1 last run"),
    ("speedtest", "gateway_wan2_speedtest_download", "WAN2 download"),
    ("speedtest", "gateway_wan2_speedtest_upload", "WAN2 upload"),
    ("speedtest", "gateway_wan2_speedtest_ping", "WAN2 ping"),
    ("speedtest", "gateway_wan2_speedtest_lastrun", "WAN2 last run"),
    ("alerts", "gateway_last_very_high", "Last very high alert"),
    ("alerts", "gateway_alerts_very_high_24h", "Very high, last 24 h"),
    ("alerts", "gateway_last_high", "Last high alert"),
    ("alerts", "gateway_alerts_high_24h", "High, last 24 h"),
    ("security", "gateway_rogue_proximity_alert", "Rogue AP nearby"),
    ("security", "gateway_rogue_ap_count", "Rogue APs"),
    ("security", "gateway_rogue_new_24h", "New rogue APs, 24 h"),
    ("security", "gateway_strongest_rogue_ssid", "Strongest rogue AP"),
    ("security", "gateway_ips_mode", "Threat management"),
    ("gateway", "gateway_application_version", "Network application"),
    ("gateway", "gateway_update_available", "Update available"),
    ("gateway", "gateway_last_backup", "Last backup"),
    ("gateway", "gateway_storage_used_pct", "Storage used"),
)

SECTIONS: dict[str, str] = {
    "internet": "Internet",
    "usage": "Data usage",
    "speedtest": "Speedtest",
    "alerts": "UniFi alerts",
    "security": "Security",
    "gateway": "Gateway",
}

# Buttons the page may press, by translation key.
BUTTONS: dict[str, str] = {
    "gateway_wan1_speedtest": "Run WAN1 speedtest",
    "gateway_wan2_speedtest": "Run WAN2 speedtest",
}


def is_set_up(hass: HomeAssistant) -> bool:
    return bool(hass.config_entries.async_entries(MONITOR_DOMAIN))


def _monitor_entities(hass: HomeAssistant) -> dict[str, er.RegistryEntry]:
    """The monitor's enabled entities by translation key (first one wins)."""
    entity_reg = er.async_get(hass)
    found: dict[str, er.RegistryEntry] = {}
    for entry in hass.config_entries.async_entries(MONITOR_DOMAIN):
        for entity in er.async_entries_for_config_entry(entity_reg, entry.entry_id):
            key = entity.translation_key
            if key and not entity.disabled and key not in found:
                found[key] = entity
    return found


def button_entity(hass: HomeAssistant, key: str) -> str | None:
    """The entity id of one of the monitor's allowed buttons."""
    if key not in BUTTONS:
        return None
    entity = _monitor_entities(hass).get(key)
    return (
        entity.entity_id if entity is not None and entity.domain == "button" else None
    )


@callback
def build_network(hass: HomeAssistant) -> dict[str, Any]:
    """The Network tab: one list per section, plus the speedtest buttons."""
    if not is_set_up(hass):
        return {"available": False, "sections": [], "buttons": []}
    entities = _monitor_entities(hass)
    sections: dict[str, list[dict[str, Any]]] = {key: [] for key in SECTIONS}
    for section, key, label in FIELDS:
        entity = entities.get(key)
        if entity is None:
            continue
        state = hass.states.get(entity.entity_id)
        if state is None or state.state in ("unknown", "unavailable"):
            continue
        sections[section].append(
            {
                "key": key,
                "label": label,
                "entity_id": entity.entity_id,
                "domain": entity.domain,
                "state": state.state,
                "unit": state.attributes.get("unit_of_measurement"),
                "device_class": state.attributes.get("device_class"),
            }
        )
    buttons = [
        {"key": key, "label": label, "entity_id": entities[key].entity_id}
        for key, label in BUTTONS.items()
        if key in entities and entities[key].domain == "button"
    ]
    return {
        "available": True,
        "sections": [
            {"key": key, "title": SECTIONS[key], "items": items}
            for key, items in sections.items()
            if items
        ],
        "buttons": buttons,
    }

# UniFi Mgmt

<p align="center">
  <img src="images/logo-wide.png" alt="UniFi Mgmt" width="480">
</p>

<p align="center">
  <img src="images/icon.png" alt="UniFi Mgmt icon" width="96">
</p>


[![GitHub release](https://img.shields.io/github/release/bisman-automations/ha-unifi-mgmt.svg)](https://github.com/bisman-automations/ha-unifi-mgmt/releases)
[![Test](https://github.com/bisman-automations/ha-unifi-mgmt/actions/workflows/test.yml/badge.svg)](https://github.com/bisman-automations/ha-unifi-mgmt/actions/workflows/test.yml)
[![Validate](https://github.com/bisman-automations/ha-unifi-mgmt/actions/workflows/validate.yml/badge.svg)](https://github.com/bisman-automations/ha-unifi-mgmt/actions/workflows/validate.yml)
[![HACS](https://img.shields.io/badge/HACS-Custom-orange.svg)](https://github.com/hacs/integration)
[![Home Assistant](https://img.shields.io/badge/Home%20Assistant-2026.9+-blue.svg)](https://www.home-assistant.io/)
[![License](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)

> Sidebar dashboard for UniFi Network devices in Home Assistant.
> See every access point, switch and gateway from the official UniFi
> integration, and restart them with one click.

[![Open your Home Assistant instance and show the Marketplace repository.](https://my.home-assistant.io/badges/homeassistant_repository.svg)](https://my.home-assistant.io/redirect/homeassistant_repository/?owner=bisman-automations&repository=ha-unifi-mgmt&category=integration)
[![Open your Home Assistant instance and open a repository inside the Home Assistant Community Store.](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=bisman-automations&repository=ha-unifi-mgmt&category=integration)
[![Open your Home Assistant instance and start setting up a new integration.](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=unifi_mgmt)

UniFi Mgmt is a lightweight management layer on top of the built-in
[UniFi Network](https://www.home-assistant.io/integrations/unifi/)
integration. It does **not** open a second connection to your console.
It only reads the devices already registered by the UniFi integration
and presses the existing **Restart UniFi device** button entities when
you ask it to.

**Scope:** UniFi **Network** hardware only (gateways, switches, APs). UniFi Protect / Access devices are out of scope for this integration.

## Features

* **Sidebar panel** — admin-only **UniFi Mgmt** entry in the sidebar.
* **UniFi-only devices** — only devices from a UniFi Network config entry.
* **Status** — online/offline, model, firmware, IP, uptime, clients, site.
* **Manual restart** — per-device and ordered **Restart all**.
* **Role restarts** — gateways / switches / access points only.
* **Schedule** — weekly, monthly, or yearly ordered restart.
* **Configurable delays** — between devices and between tiers.
* **History** — last ordered runs on the schedule card.
* **Dry-run** — preview the ordered plan without restarting.
* **Cache** — instant list with server verification on every open.
* **Gateway offline alert** — optional persistent notification.
* **Services** — `unifi_mgmt.restart_device`, `unifi_mgmt.restart_all`.
* **Diagnostics** — downloadable summary for support.
* **Export CSV** — inventory download from the panel.
* **Firmware update** — install when core UniFi exposes an update entity.
* **Cancel ordered restart** — stop after the current device.

## Requirements

* Home Assistant **2026.9** or newer
* Official **UniFi Network** integration set up
* UniFi local account with administrator privileges (for restart buttons)

## Installation

### Marketplace (Home Assistant 2026.11 and newer, recommended)

1. Open the Marketplace and search for **UniFi Mgmt**, or use the button above.
2. Download **UniFi Mgmt** and restart Home Assistant.

### HACS (Home Assistant 2026.10 and older)

1. Open HACS → Integrations → ⋮ → **Custom repositories**.
2. Add `https://github.com/bisman-automations/ha-unifi-mgmt` as an **Integration**.
3. Search for **UniFi Mgmt**, download it, and restart Home Assistant.

### Manual

1. Download the latest release asset from
   [Releases](https://github.com/bisman-automations/ha-unifi-mgmt/releases/latest).
2. Unzip into `config/custom_components/unifi_mgmt/`.
3. Restart Home Assistant.

## Setup

1. Go to **Settings → Devices & services → Add integration**.
2. Search for **UniFi Mgmt** and add it (or use the setup button above).
3. The **UniFi Mgmt** sidebar item appears for administrators.

## Services

| Service | Description |
|---------|-------------|
| `unifi_mgmt.restart_device` | Restart one UniFi network device by Home Assistant `device_id`. |
| `unifi_mgmt.restart_all` | Ordered restart (gateway → switch → AP). Optional `role` and `notify`. |

```yaml
action: unifi_mgmt.restart_all
data:
  role: ap
  notify: true
```

## Diagnostics

**Settings → Devices & services → UniFi Mgmt → ⋮ → Download diagnostics**.

## How restart works

The panel and services only call `button.press` on the core UniFi
**Restart UniFi device** entities. Ordered runs wait between devices and
between role tiers so the network can settle.

## License

MIT


## Automation events

| Event | When | Useful data |
|-------|------|-------------|
| `unifi_mgmt_restart_progress` | Each step of an ordered run | `running`, `phase`, `index`, `total`, `current_name`, `current_role`, `completed`, `failed` |
| `unifi_mgmt_restart_finished` | Ordered run completes | `restarted`, `failed`, `role_filter`, `results` |

Example — notify when finished:

```yaml
automation:
  - alias: UniFi ordered restart finished
    trigger:
      - platform: event
        event_type: unifi_mgmt_restart_finished
    action:
      - service: notify.persistent_notification
        data:
          title: UniFi restart finished
          message: >
            {{ trigger.event.data.restarted }} requested,
            {{ trigger.event.data.failed }} failed
```

Example — call ordered restart from a script:

```yaml
script:
  unifi_weekly_restart:
    sequence:
      - service: unifi_mgmt.restart_all
        data:
          notify: true
```

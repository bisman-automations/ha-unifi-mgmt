# UniFi Mgmt

[![HACS](https://img.shields.io/badge/HACS-Custom-orange.svg)](https://github.com/hacs/integration)
[![Home Assistant](https://img.shields.io/badge/Home%20Assistant-2026.9+-blue.svg)](https://www.home-assistant.io/)
[![License](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)

> Sidebar dashboard for UniFi Network devices in Home Assistant.
> See every access point, switch and gateway from the official UniFi
> integration, and restart them with one click.

UniFi Mgmt is a lightweight management layer on top of the built-in
[UniFi Network](https://www.home-assistant.io/integrations/unifi/)
integration. It does **not** open a second connection to your console.
It only reads the devices already registered by the UniFi integration
and presses the existing **Restart UniFi device** button entities when
you ask it to.

## Features

* **Sidebar panel** — an admin-only **UniFi Mgmt** entry in the Home Assistant
  sidebar (same pattern as TV Mgmt, Rain Bird Extended and other
  bisman-automations integrations).
* **UniFi-only devices** — only devices that belong to a UniFi Network
  config entry are shown. Client devices are filtered out; network
  hardware (gateways, switches, APs, etc.) is preferred.
* **Status at a glance** — online/offline, model, firmware, IP, uptime
  and client count where the UniFi integration exposes them.
* **Manual restart** — one button per device that presses the official
  UniFi “Restart UniFi device” button entity. Requires an administrator
  UniFi account (the same requirement the core integration already has
  for those buttons).
* **Ordered Restart all** — restarts every restartable device in a safe
  order: **gateway → switches → access points**, with short pauses
  between devices and between tiers so the network can recover.
* **Scheduled restart** — optionally run that ordered restart weekly,
  monthly, or yearly at a local time you choose.
* **Role badges** — each device is classified as Gateway, Switch, Access
  Point, or Other from its model and name.
* **Search & sort** — filter by name, model, IP or role; sort by role,
  status, name or model.

## Requirements

* Home Assistant **2026.9** or newer
* The official **UniFi Network** integration set up and tracking network
  devices
* A UniFi local account with administrator privileges (needed for the
  restart buttons to exist)

## Installation

### Marketplace (Home Assistant 2026.11 and newer, recommended)

1. Open the Marketplace and search for **UniFi Mgmt**, or add this
   repository.
2. Download **UniFi Mgmt** and restart Home Assistant.

### HACS (Home Assistant 2026.10 and older)

1. Open HACS → Integrations → ⋮ → **Custom repositories**.
2. Add `https://github.com/bisman-automations/ha-unifi-mgmt` as an
   **Integration**.
3. Search for **UniFi Mgmt**, download it, and restart Home Assistant.

### Manual

1. Download `unifi_mgmt.zip` from the
   [latest release](https://github.com/bisman-automations/ha-unifi-mgmt/releases/latest).
2. Unzip it into `config/custom_components/unifi_mgmt/`.
3. Restart Home Assistant.

## Setup

1. Go to **Settings → Devices & services → Add integration**.
2. Search for **UniFi Mgmt** and add it.
3. The integration is a single instance. Once it is added, the
   **UniFi Mgmt** item appears in the sidebar for administrators.


## Services

| Service | Description |
|---------|-------------|
| `unifi_mgmt.restart_device` | Restart one UniFi network device by Home Assistant `device_id`. |
| `unifi_mgmt.restart_all` | Ordered restart (gateway → switch → AP). Optional `role` filter (`gateway`, `switch`, `ap`, `other`) and `notify` (default `true`). |

Example:

```yaml
action: unifi_mgmt.restart_all
data:
  role: ap
  notify: true
```

## Diagnostics

Download diagnostics from **Settings → Devices & services → UniFi Mgmt → ⋮ → Download diagnostics**. Includes device counts by role, schedule, and a redacted device list (IPs stripped).

## How restart works

For each UniFi Network device the core integration creates a
**Restart UniFi device** button entity (when the UniFi user has admin
rights). UniFi Mgmt finds that button and calls `button.press` on it.
No extra API credentials or second connection are used.

If a device shows **No restart**, the button entity is missing. Check
that:

* The UniFi integration was set up with a local admin account.
* The device is a network device (AP / switch / gateway), not a client.

## Troubleshooting

| Symptom | What to try |
| --- | --- |
| No devices in the panel | Confirm the UniFi Network integration is loaded and that **Track network devices** is enabled in its options. |
| “No restart” on every card | The UniFi account needs administrator privileges so the core integration creates the restart button entities. |
| Panel missing from the sidebar | Only administrators see the panel. Log in as an admin user. |
| Devices from other integrations appear | They should not. Only devices whose config entries include the official `unifi` domain are shown. Open an issue if you see otherwise. |

## Development

```bash
# From the repository root
python -m venv .venv && source .venv/bin/activate
pip install -r requirements_test.txt
pytest -q
```

See [bisman-automations/.github](https://github.com/bisman-automations/.github)
for the shared CI, release and repository standards used by every
integration in the organisation.

## License

MIT. See [LICENSE](LICENSE).

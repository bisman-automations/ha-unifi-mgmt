<p align="center">
  <img src="images/logo-wide.png" alt="UniFi Mgmt" width="480">
</p>

# UniFi Mgmt

[![HACS Custom](https://img.shields.io/badge/HACS-Custom-41BDF5.svg)](https://hacs.xyz/)
[![Home Assistant](https://img.shields.io/badge/Home%20Assistant-2026.9%2B-blue.svg)](https://www.home-assistant.io/)
[![GitHub Release](https://img.shields.io/github/v/release/bisman-automations/ha-unifi-mgmt)](https://github.com/bisman-automations/ha-unifi-mgmt/releases)
[![Test](https://github.com/bisman-automations/ha-unifi-mgmt/actions/workflows/test.yml/badge.svg)](https://github.com/bisman-automations/ha-unifi-mgmt/actions/workflows/test.yml)
[![Validate](https://github.com/bisman-automations/ha-unifi-mgmt/actions/workflows/validate.yml/badge.svg)](https://github.com/bisman-automations/ha-unifi-mgmt/actions/workflows/validate.yml)
[![License](https://img.shields.io/github/license/bisman-automations/ha-unifi-mgmt)](LICENSE)

A sidebar dashboard for your UniFi Network gateways, switches and access
points in Home Assistant: see them, everything connected to them and your
internet connection at a glance, restart one, or restart or update them all
in a safe order, one at a time, waiting for each to come back.

UniFi Mgmt sits on top of the built-in
[UniFi Network](https://www.home-assistant.io/integrations/unifi/)
integration. It doesn't open a second connection to your console: it reads
the devices that integration already added and presses their **Restart**
buttons when you ask it to.

It covers UniFi **Network** hardware only. UniFi Protect cameras and UniFi
Access door hardware aren't part of it.

![The UniFi devices tab](images/panel-devices.png)

## Requirements

- Home Assistant 2026.9 or newer.
- The UniFi Network integration, set up with a UniFi account that has
  administrator rights (without them UniFi adds no Restart buttons).

## Installation

### Marketplace (Home Assistant 2026.11 and newer, recommended)

[![Open your Home Assistant instance and open this repository in the Marketplace.](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=bisman-automations&repository=ha-unifi-mgmt&category=integration)

1. Open the Marketplace and search for **UniFi Mgmt**, or select the button above to open this repository in the Marketplace.
2. Download **UniFi Mgmt** and restart Home Assistant.

New versions show up under **Settings > Updates**.

### HACS (Home Assistant 2026.10 and older)

[![Open your Home Assistant instance and open this repository in HACS.](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=bisman-automations&repository=ha-unifi-mgmt&category=integration)

1. Open HACS and search for **UniFi Mgmt**, or select the button above to open this repository in HACS.
2. Download **UniFi Mgmt** and restart Home Assistant.

### Custom repository

If **UniFi Mgmt** does not appear in search:

1. In HACS open the menu, choose **Custom repositories**, and add `https://github.com/bisman-automations/ha-unifi-mgmt` as an **Integration**.
2. Download **UniFi Mgmt** and restart Home Assistant.

### Manual

1. Download `unifi_mgmt.zip` from the [latest release](https://github.com/bisman-automations/ha-unifi-mgmt/releases/latest).
2. Unzip it into `config/custom_components/unifi_mgmt/` and restart Home Assistant.

## Setup

[![Open your Home Assistant instance and start setting up UniFi Mgmt.](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=unifi_mgmt)

Select the button above, or go to **Settings > Devices & services > Add
integration** and search for **UniFi Mgmt**. There's nothing to fill in.
**UniFi Mgmt** then shows in the sidebar for administrators.

## The UniFi Mgmt page

The page has four tabs. An ordered restart or update that's running shows
at the top of each, with how far it has got, a **Cancel after current**
button, and when it started; once it ends, it says when it finished, was
cancelled or stopped.

### UniFi devices

Every UniFi gateway, switch and access point, with its status, model, IP
address, firmware, uptime and number of clients. Tiles at the top show how
many are online, waiting updates, the next scheduled restart, clients online
and, with UniFi Network Monitor, your internet connection; select one to go
to its tab. Select an access point's client count to see those clients.
Select a device's name to fold its card down to one line, or use **Collapse
all**; the page remembers which cards are folded.

- **Restart** restarts one device. **Excl.** keeps a device out of
  **Restart all** and the schedule while still showing it.
- **Restart all** restarts everything in order: gateways first, then
  switches, then access points. **Gateways**, **Switches** and **Access
  points** restart just that kind. **Dry-run** shows what would be restarted
  without restarting anything.
- **Update all** installs the available firmware updates in the same order,
  one device at a time.
- After each device, an ordered run waits until that device is back online
  before it goes on (up to 5 minutes; change it on the Configuration tab). If
  a device doesn't come back, the run stops there and tells you, so it never
  restarts the access points behind a switch that's still down.
- **PoE ports** on a PoE switch lists its ports with a **Power cycle**
  button, which restarts whatever is plugged into that port (a camera, a
  doorbell, an access point).
- **Extra delay** waits longer after that device in an ordered restart.
- **Install update** appears when UniFi has new firmware for a device.
- Filter by name, model, IP, kind or site; show only offline devices or
  devices with an update; **Compact** fits more on the screen; **Export CSV**
  downloads the list.

![An ordered restart waiting for a switch to come back](images/panel-progress.png)

### Connected

Everything else the UniFi integration tracks: phones, laptops, TVs, smart
plugs and switches. Each shows its IP and MAC address, whether it's online,
the access point it's connected to (or **Wired**) and the Wi-Fi network.
Filter by any of those; **Online only** hides what's away; **Group by
access point** lists clients under the access point they're on. Your gateway,
switches and access points stay on the UniFi devices tab.

The UniFi integration only tracks the clients its options allow (**Settings >
Devices & services > UniFi Network > Configure**).

![The Connected tab](images/panel-connected.png)

### Network

With the [UniFi Network Monitor](https://github.com/PlayFaster/ha-unifi-network-monitor)
integration set up, this tab brings its readings next to your devices:
internet and WAN status, latency and ISP, data usage today, this month and
projected, the last speedtest with a button to run one, UniFi's high and very
high alerts, rogue access points nearby and threat management, and the
gateway's version, last backup and storage. Readings that integration hasn't
got (a second WAN you don't have, a group you turned off, a disabled entity)
are left out. Without it, the tab says where to get it. UniFi Mgmt only reads
its entities; it doesn't need it for anything else.

![The Network tab](images/panel-network.png)

### Configuration

![The Configuration tab](images/panel-config.png)

- **Ordered restart schedule:** weekly, monthly or yearly at a set time,
  the delays between devices and between kinds, whether to skip devices that
  are offline, soft or hard restarts, the gateway offline alert, and hiding
  UniFi's non-hardware entries.
- **Wait until back online:** on by default, with how long to wait before
  the run stops.
- **Skip busy access points:** skip an access point that has more clients
  than this, so a restart doesn't drop a room full of people (0: never skip).
- **Also send results to:** a notify action, such as the Home Assistant app
  on your phone, that also gets the result of each ordered run and the
  gateway offline alert.
- **Restart order:** drag a device, or use the arrows, to change the order
  of **Restart all** and the schedule; **Reset to role default** goes back
  to gateways, switches, access points.
- **Recent ordered runs:** the last restarts and updates, including
  cancelled and stopped ones.

## Entities

UniFi Mgmt adds a **UniFi Mgmt** device with:

| Entity | What it shows or does |
| --- | --- |
| **Restart all** | Starts an ordered restart (it runs on after the press). |
| **Update all** | Starts an ordered firmware update. |
| **Cancel ordered run** | Stops the running restart or update after the device it's on. |
| **Scheduled restart** (setting) | Turns the schedule on or off. Turning it on with no schedule picks weekly. |
| **Restart schedule** (setting) | Off, weekly, monthly or yearly. The day is set on the Configuration tab. |
| **Scheduled restart time** (setting) | The time of day it runs. |
| **Wait until back online** (setting) | Whether ordered runs wait for each device. |
| **Next scheduled restart** | When the schedule runs next (unknown when it's off). |
| **Last ordered run** | How the last ordered restart or update ended: Completed, Cancelled or Stopped. Its attributes say what kind it was, what started it, when, and how many devices were done, failed or skipped. |
| **Ordered run** | On while an ordered restart or update is running, with the device it's on. |

## Repairs

- **Some UniFi devices can't be restarted** shows while a listed device has
  no Restart button (the UniFi account needs administrator rights, or the
  button is disabled). Excluding the device also clears it.
- **The scheduled UniFi restart didn't finish** shows when a scheduled run
  stopped, was cancelled or couldn't restart a device. The next scheduled run
  that finishes cleanly clears it.

Messages (saved, restart sent, something failed) show for a few seconds at
the bottom of the page.

## Actions

| Action | What it does |
| --- | --- |
| `unifi_mgmt.restart_device` | Restarts one UniFi network device. |
| `unifi_mgmt.restart_all` | Ordered restart (gateways, switches, access points). Optional `role` and `notify`. |
| `unifi_mgmt.update_all` | Ordered firmware update, same order, for devices with an update. Optional `role` and `notify`. |
| `unifi_mgmt.cancel_restart` | Stops an ordered restart or update after the device it's on. |

```yaml
action: unifi_mgmt.restart_all
data:
  role: ap
  notify: true
```

## Events

| Event | When | Data |
| --- | --- | --- |
| `unifi_mgmt_restart_progress` | Each step of an ordered restart or update | `running`, `kind` (`restart` or `update`), `phase`, `index`, `total`, `current_name`, `current_role`, `completed`, `failed`, `started_at`, and `finished_at` and `stopped_reason` once it ends |
| `unifi_mgmt_restart_finished` | An ordered restart or update ended | `status` (`completed`, `cancelled` or `stopped`), `kind`, `source` (`manual` or `schedule`), `restarted` (devices sent their restart or update), `failed`, `skipped`, `stopped_reason`, `role_filter`, `results`, `started_at`, `finished_at` |

```yaml
automation:
  - alias: UniFi ordered restart finished
    triggers:
      - trigger: event
        event_type: unifi_mgmt_restart_finished
    actions:
      - action: notify.persistent_notification
        data:
          title: UniFi restart {{ trigger.event.data.status }}
          message: >
            {{ trigger.event.data.restarted }} restarted,
            {{ trigger.event.data.failed }} failed
```

## Troubleshooting

- **No devices:** the UniFi Network integration must be set up, and its
  devices enabled. A device without a **Restart** button shows "No restart":
  give the UniFi account administrator rights.
- **IP shows "—":** UniFi Mgmt reads the IP from the UniFi device tracker of
  that device (also when it's on a separate device entry, matched by MAC
  address). If it still shows "—", download diagnostics: each device lists
  which of its entities offer an IP (`ip_in`) without showing the address,
  which tells us where to read it from.
- **Diagnostics:** on the integration's page, open the menu and choose
  **Download diagnostics**. Attach the file to an issue (check it first for
  anything you'd rather not share).
- **Debug logs:** on the integration's page choose **Enable debug logging**,
  reproduce the problem, then **Disable debug logging** to download the log.
- Report problems at [Issues](https://github.com/bisman-automations/ha-unifi-mgmt/issues).

## Development

```
python3.14 -m venv .venv && . .venv/bin/activate
pip install -r requirements_test.txt
ruff check . && ruff format --check .
pytest
```

`python scripts/panel-preview/shoot.py` opens the page with a made-up
network (`scripts/panel-preview/index.html`) and retakes the screenshots in
`images/`. CI also tests the oldest supported Home Assistant
(`requirements_test_min.txt`) and runs hassfest and the HACS checks.
Releases are drafted automatically from `CHANGELOG.md` on every push to
`main` and published by hand. See [CLAUDE.md](CLAUDE.md) and
[CONTRIBUTING](https://github.com/bisman-automations/.github/blob/main/CONTRIBUTING.md).

## License

[MIT](LICENSE)

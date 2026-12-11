# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [1.2.1] - 2026-12-11

### Fixed

- **Ready for Home Assistant 2027.8.** The **Connected** tab looked up each client's own device in a way Home Assistant 2026.10 and newer warn about and 2027.8 removes. It now uses the supported lookup; the tab shows the same names and links.

### Changed

- **Tidier code and tools.** A duplicate copy of two internal functions is gone, and the linter used in development is updated to ruff 0.17.6.

## [1.2.0] - 2026-12-04

### Added

- **Network tab** with the readings of the
  [UniFi Network Monitor](https://github.com/PlayFaster/ha-unifi-network-monitor)
  integration, when it's set up: internet and WAN status, latency and ISP,
  data usage, speedtests (with a button to run one), UniFi alerts, rogue
  access points and gateway health, all next to your UniFi devices.
- **Controls on the UniFi Mgmt device** for dashboards and automations:
  Restart all, Update all and Cancel ordered run buttons, and settings for
  the scheduled restart (on/off, how often, what time) and waiting until
  devices are back online.
- **Summary tiles** at the top of the UniFi devices tab: devices online,
  updates waiting, the next scheduled restart, clients online and the
  internet connection. Select one to go to its tab.
- **Collapsible device cards:** tap a card's name to fold it down to one
  line (IP, clients, uptime), or use **Collapse all**. The page remembers
  which are folded.
- An access point's client count opens the Connected tab with its clients,
  and the Connected tab can **group clients by access point**.

### Changed

- The title and tabs stay at the top of the page while you scroll.
- The tabs scroll sideways on a phone instead of squeezing their names onto
  two lines.

## [1.1.0] - 2026-12-04

### Added

- **Waits for each device to come back.** An ordered restart or update now
  waits until the device it just restarted is back online before it goes on
  (up to 5 minutes, which you can change). If a device doesn't come back, the
  run stops there and tells you, instead of restarting the access points
  behind a switch that's still down. Turn it off on the Configuration tab to
  go back to fixed pauses only.
- **Update all:** installs the available firmware updates in the same order,
  gateways first, one device at a time. Also as the `unifi_mgmt.update_all`
  action.
- **Connected tab:** everything else on your UniFi network (phones, TVs,
  smart plugs and switches) with its IP, MAC, online state, the access point
  it's on (or Wired) and the Wi-Fi network. The Devices tab is now called
  **UniFi devices**.
- **Entities:** Next scheduled restart, Last ordered run (Completed,
  Cancelled or Stopped, with the details as attributes) and Ordered run (on
  while one is running), for dashboards and automations.
- **Send results to your phone:** pick a notify action on the Configuration
  tab and it also gets each ordered run's result and the gateway offline
  alert.
- **PoE ports:** a PoE switch's card lists its ports with a **Power cycle**
  button that restarts whatever is plugged into that port.
- **Repairs** when a listed device has no Restart button, and when a
  scheduled restart stopped, was cancelled or couldn't restart a device. Both
  clear themselves once it's sorted.
- **Skip busy access points:** an ordered restart can skip an access point
  with more clients than a number you set. Off by default.

### Changed

- **New icon and logo in UniFi blue**, white on blue like the UniFi apps.
- Ordered runs end as Completed, Cancelled or Stopped; the
  `unifi_mgmt_restart_finished` event and history say which, along with
  `kind` (restart or update), `source` (manual or schedule) and `skipped`.

### Fixed

- **Hard restart mode no longer power-cycles a switch's PoE ports.** The
  ports' power-cycle buttons were taken for the switch's own hard restart, so
  a switch in hard mode cut power to one of its ports instead of restarting.
  Switches now always restart with their Restart button.
- A scheduled restart that comes up while another ordered run is going is
  skipped (and logged) instead of running alongside it.

## [1.0.0] - 2026-12-04

The first stable release. The actions, events and the page's two tabs are now
kept stable: anything renamed or removed later comes with a major version.

### Added

- **Devices and Configuration tabs.** The page opens on your devices again: the
  restart schedule, the restart order and the recent ordered restarts moved to
  **Configuration**. The page remembers the tab you were on.
- **Messages at the bottom of the page** for everything you do (saved, restart
  sent, exported, something failed) instead of red text that replaced the device
  list.
- **When an ordered restart started, finished or was cancelled** shows on its
  progress card, which stays on both tabs until you hide it.
- **IP addresses** are found from the UniFi device tracker even when it sits on
  a separate device entry (matched by MAC address).
- **Diagnostics show where an IP could come from:** each device lists its
  entities' attribute names and which of them hold an IP, without the address.
- Screenshots in the README, and the actions' names and descriptions in the
  action editor.
- Dry-run shows RESTART / SKIP offline / EXCLUDED / NO BUTTON per device.
- **Export CSV** button on the panel.
- **Install update** on cards when an update entity is available.
- `unifi_mgmt.cancel_restart` service; cancel still available from progress UI.
- Unit tests for roles, virtual filter, and custom restart plan order.
- Excluded devices greyed out in the restart-order list.
- README: Network-only scope (Protect/Access out of scope).

### Fixed

- **A cancelled ordered restart** is now reported as cancelled (progress, history,
  notification and the `unifi_mgmt_restart_finished` event's `status`), shows how
  far it got, and no longer disappears from the page.
- **Settings on the schedule card are saved.** Changing a delay, Skip offline
  devices, Restart mode, Hide virtual devices or the gateway offline alert and
  selecting **Save schedule & delays** kept the old values; they're saved now, and
  changing the frequency no longer clears what you typed in the other fields.
- **Saving the restart order** no longer says "saved" when the save failed, and
  no longer resets the site filter, Updates filter and Compact view.
- **Network clients no longer show up as UniFi hardware** just because their
  name sounds like it. A smart light switch on your Wi-Fi called "Front Light
  Switch" isn't listed as a UniFi switch any more.
- The page works in private windows and browsers that block storage.
- Fewer state changes reach the gateway offline alert: only a device tracker
  leaving home is looked at.
- Ready for Home Assistant 2026.10 and newer: UniFi devices are read without
  the device registry calls that version deprecates.
- Tests and the repository checks pass again on CI.

## [0.0.9] - 2026-12-03

### Added

- Stronger **cache-first** panel load (localStorage + server cache, never hang on Loading).
- Cancel ordered restart after the current device.
- Marketplace brand icons and README logo assets.

### Fixed

- Schedule / settings / history websocket handlers no longer fail the panel load.
- Device refresh failures keep last good cache and surface a clear message.

## [0.0.8] - 2026-12-03

### Added

- Hide virtual / non-hardware devices (UniFi WLAN, Network Application).
- Skip offline devices during ordered restart (default on).
- Exclude list — keep a device visible but out of Restart all / schedule.
- Soft / hard / auto restart mode when UniFi exposes power-cycle buttons.
- Per-device extra delay after that device in an ordered run.
- Drag-and-drop restart order (↑↓ still work).
- Compact density toggle; Updates filter; multi-site chips.
- Better IP discovery from entity attributes.
- Client count on cards; hard-restart availability badge.
- Automation events documented in README.

### Fixed

- Virtual “Other” entries no longer inflate device counts by default.

## [0.0.7] - 2026-12-03

### Added

- **Configurable restart order** — reorder individual restartable devices
  with ↑ / ↓, then Save. Used by Restart all, scheduled runs, and dry-run.
- Reset to default role order (Gateway → Switch → Access Point).
- New devices not yet in a saved order are appended using the role default.
- Role-only restart buttons still use role tiers (custom order is for full runs).
- Inter-tier delay still applies when consecutive devices change role; otherwise
  the between-device delay is used.

## [0.0.6] - 2026-12-03

### Added

- Live ordered-restart **progress**: current device, role, step index, and
  phase (restarting / waiting between devices / waiting between tiers).
- Progress bar on the panel with completed device names.
- Highlight the device card currently being restarted.
- `unifi_mgmt_restart_progress` and `unifi_mgmt_restart_finished` events.
- Progress survives panel reload (resume watching if a run is in progress).
- Longer client timeout (10 minutes) so large ordered runs are not cut off.

### Fixed

- After Restart all, the UI no longer looks “stuck” with only the gateway
  restarted — you can see the queue move through switches and APs, including
  inter-tier waits.

## [0.0.5] - 2026-12-03

### Added

- Dry-run ordered restart (preview plan without pressing buttons).
- Per-device **last restarted** from ordered-run history.
- **Open in UniFi** link when the device has a configuration URL.
- Optional **gateway offline** persistent notification.
- Device-list debug counts in the websocket response.
- Broader UniFi device matching (identifiers, restart buttons, name tokens).

### Fixed

- Missing history / settings websocket handlers (panel could hang on load).
- Pytest import path for `custom_components` on CI.
- Org validation: badges, My buttons, changelog compare links, ruff isort.

## [0.0.4] - 2026-12-03

### Added

- Role restart buttons: Gateways / Switches / Access points in the toolbar.
- Restart history (last 20 ordered runs) on the schedule card.
- Configurable delays between devices and between tiers.
- Offline-only filter with offline count in the header.
- Site name on cards when UniFi entities expose it; sort by site.
- Device list cache: localStorage instant paint + server cache verified on every open.
- WebSocket timeouts so the panel cannot spin forever on a hung command.

### Fixed

- Panel stuck on “Loading schedule…” / “Loading UniFi devices…” when a
  websocket call failed without surfaceable error.

## [0.0.3] - 2026-12-03

### Added

- Services: `unifi_mgmt.restart_device` and `unifi_mgmt.restart_all` (optional
  role filter, optional persistent notification).
- Diagnostics download (device summary, roles, schedule, redacted device list).
- Persistent notifications when an ordered restart starts and finishes.
- Firmware **update available** badge when UniFi exposes an update entity.
- Better IP discovery (entity state, attributes, configuration URL host).
- Relative uptime formatting for ISO timestamps in the panel.
- Role filter on ordered restart (gateway / switch / ap / other).

## [0.0.2] - 2026-12-03

### Added

- Ordered **Restart all**: gateways → switches → access points, with pauses.
- Device role badges (Gateway / Switch / Access Point).
- Restart schedule: weekly, monthly, or yearly at a local time.
- Schedule card on the sidebar panel (next / last run).
- Org-standard GitHub Actions (test, validate, draft-release, release-check).

## [0.0.1] - 2026-12-03

### Added

- Initial UniFi Mgmt sidebar panel.
- UniFi-only device filtering from the official UniFi Network integration.
- Status, model, firmware, IP, uptime and client count where available.
- Per-device manual restart via core UniFi restart button entities.
- Search and sort controls.

[1.2.1]: https://github.com/bisman-automations/ha-unifi-mgmt/compare/v1.2.0...v1.2.1
[1.2.0]: https://github.com/bisman-automations/ha-unifi-mgmt/compare/v1.1.0...v1.2.0
[1.1.0]: https://github.com/bisman-automations/ha-unifi-mgmt/compare/v1.0.0...v1.1.0
[1.0.0]: https://github.com/bisman-automations/ha-unifi-mgmt/compare/v0.0.9...v1.0.0
[0.0.9]: https://github.com/bisman-automations/ha-unifi-mgmt/compare/v0.0.8...v0.0.9
[0.0.8]: https://github.com/bisman-automations/ha-unifi-mgmt/compare/v0.0.7...v0.0.8
[0.0.7]: https://github.com/bisman-automations/ha-unifi-mgmt/compare/v0.0.6...v0.0.7
[0.0.6]: https://github.com/bisman-automations/ha-unifi-mgmt/compare/v0.0.5...v0.0.6
[0.0.5]: https://github.com/bisman-automations/ha-unifi-mgmt/compare/v0.0.4...v0.0.5
[0.0.4]: https://github.com/bisman-automations/ha-unifi-mgmt/compare/v0.0.3...v0.0.4
[0.0.3]: https://github.com/bisman-automations/ha-unifi-mgmt/compare/v0.0.2...v0.0.3
[0.0.2]: https://github.com/bisman-automations/ha-unifi-mgmt/compare/v0.0.1...v0.0.2
[0.0.1]: https://github.com/bisman-automations/ha-unifi-mgmt/releases/tag/v0.0.1

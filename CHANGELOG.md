# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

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

### Changed

- Versioning continues from **0.0.2** (pre-1.0 development).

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

[0.0.3]: https://github.com/bisman-automations/ha-unifi-mgmt/releases/tag/v0.0.3
[0.0.2]: https://github.com/bisman-automations/ha-unifi-mgmt/releases/tag/v0.0.2
[0.0.1]: https://github.com/bisman-automations/ha-unifi-mgmt/releases/tag/v0.0.1

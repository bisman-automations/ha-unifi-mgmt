# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [1.1.0] - 2026-12-03

### Added

- Ordered **Restart all** action: gateways first, then switches, then access
  points, with short pauses between devices and between tiers.
- Device role badges (Gateway / Switch / Access Point) derived from model and
  name.
- Restart schedule: weekly, monthly, or yearly at a chosen local time.
- Schedule card on the sidebar panel showing next and last ordered run.

## [1.0.0] - 2026-12-03

### Added

- Initial release of UniFi Mgmt.
- Admin-only sidebar panel listing UniFi Network devices from the official
  UniFi integration.
- Filters strictly to devices that belong to a UniFi config entry.
- Status, model, firmware, IP, uptime and client count where available.
- Manual restart via the core UniFi “Restart UniFi device” button entities.
- Search and sort controls on the dashboard.

[1.1.0]: https://github.com/bisman-automations/ha-unifi-mgmt/releases/tag/v1.1.0
[1.0.0]: https://github.com/bisman-automations/ha-unifi-mgmt/releases/tag/v1.0.0

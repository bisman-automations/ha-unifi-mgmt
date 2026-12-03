# UniFi Mgmt — notes for agents

## Purpose

Management-only layer on top of the official Home Assistant UniFi Network
integration (`domain: unifi`). It does not open its own connection to the
controller. It filters the device registry to UniFi config entries and
presses existing restart button entities.

## Domain

`unifi_mgmt`

## Panel

- Sidebar path: `unifi-mgmt`
- Web component: `unifi-mgmt-panel`
- Static assets under `/unifi_mgmt_static/`
- Admin-only (`require_admin=True`)

## Key files

- `panel.py` — websocket commands + panel registration
- `frontend/unifi-mgmt-panel.js` — the dashboard UI
- `config_flow.py` — single-instance flow; aborts if UniFi is not present
- `schedule.py` — weekly/monthly/yearly ordered restart timer
- `history.py` — last ordered runs
- `settings.py` — delays and gateway offline alert
- `monitor.py` — gateway offline notifications
- `cache.py` — in-memory device list cache

## Standards

This repository follows the organisation standards in
[bisman-automations/.github](https://github.com/bisman-automations/.github).
The shared rules block below applies.

---

<!-- Shared rules from bisman-automations/.github/templates/CLAUDE.shared.md -->

- Prefer the existing patterns in sibling repositories (ha-tv-mgmt,
  ha-rainbird-extended, ha-media-mgmt, …).
- Keep the integration lightweight: no second API client, no duplicate
  sensors for data the UniFi integration already provides.
- Admin-only sidebar panels use `panel_custom` + a static JS module.
- Services must be declared in `services.yaml` and registered in
  `async_setup`.
- Diagnostics live in `diagnostics.py` and redact sensitive fields.
- Version in `manifest.json` is the source of truth; bump on every release.
- Changelog follows Keep a Changelog with compare links between tags.
- GitHub Actions call the reusable workflows in
  `bisman-automations/.github`.
- Do not invent new domains or config entry patterns without matching a
  sibling integration first.

---

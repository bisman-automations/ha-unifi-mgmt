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
- Releases follow the organisation draft-release workflow; never move or
  rewrite tags.

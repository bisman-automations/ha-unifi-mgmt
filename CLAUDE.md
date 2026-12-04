# UniFi Mgmt: notes for Claude and other coding agents

Management-only layer on top of the official Home Assistant UniFi Network
integration (`domain: unifi`). It does not open its own connection to the
controller. It reads the devices of UniFi config entries from the device
registry and presses their existing restart button entities. UniFi Network
hardware only; Protect and Access are out of scope. Read this before
changing anything.

## Layout

- `custom_components/unifi_mgmt/`: the integration (domain `unifi_mgmt`).
  - `panel.py`: websocket commands, panel registration, the device list
    (`_build_device_list`), the connected-clients list (`_build_client_list`)
    and ordered runs (`async_ordered_run` for restarts and updates; one at a
    time through `async_run_exclusive`).
  - `frontend/unifi-mgmt-panel.js`: the admin sidebar page (`unifi-mgmt`,
    web component `unifi-mgmt-panel`, static path `/unifi_mgmt_static/`),
    one plain web component, no build step.
  - `config_flow.py`: single instance; aborts when UniFi isn't set up.
  - `schedule.py` (weekly/monthly/yearly timer), `history.py` (last runs),
    `settings.py` (delays, order, exclusions, restart mode), `monitor.py`
    (gateway offline alert), `cache.py` (device list cache), `roles.py`
    (gateway/switch/AP), `diagnostics.py`, `alerts.py` (notification plus the
    optional notify target), `entity.py` and the platforms: `sensor.py` /
    `binary_sensor.py` (next scheduled restart, last ordered run, ordered run
    running), `button.py` (restart all, update all, cancel), `switch.py`
    (scheduled restart, wait until back online), `select.py` (schedule
    frequency), `time.py` (schedule time). They follow the schedule and
    settings through `SIGNAL_SCHEDULE_UPDATED` / `SIGNAL_SETTINGS_UPDATED`.
  - `network_monitor.py`: the Network tab. Reads the UniFi Network Monitor
    integration's (`unifi_network_monitor`) entities by translation key
    (`FIELDS`), never talks to it; only its speedtest buttons (`BUTTONS`)
    may be pressed.
- `scripts/panel-preview/`: `index.html` fakes Home Assistant with a made-up
  network (`?tab=devices|connected|network|config`, `&theme=dark`, `&run=1`,
  `&nonet=1`, `&collapsed=1`); its answers keep
  the shape of the real websocket commands. `shoot.py` retakes the README's
  `images/panel-*.png`; rerun it when a pictured view changes.
- `tests/`: pytest.

## Checks

The shared checks below. No mypy and no Node tests. For panel changes run
`node --check` on the script and `python scripts/panel-preview/shoot.py <dir>`
(fails on page errors or sideways scrolling), and look at the shots at
desktop and phone width.

## Conventions

- Read UniFi devices with `_unifi_devices` (`dr.async_entries_for_config_entry`
  per UniFi entry) and test membership with `_is_unifi_device`
  (`_device_entry_ids`: `config_entry_id` from 2026.8). Never iterate
  `registry.devices.values()` or read `DeviceEntry.config_entries`: both are
  deprecated on 2026.10.
- IP address: an entity's `ip` (or similar) attribute or IP-looking state,
  then any `device_tracker` with the same MAC (`_trackers_by_mac`), then the
  configuration URL's host. The UniFi integration puts its device trackers on
  no device, so the MAC match is also how a device's `tracker_entity_id` (and
  online state) is found.
- Restart buttons come from `_scan_buttons`. PoE port power-cycle buttons sit
  on the switch's device but restart what's on a port: they're listed as
  `poe_ports` and never used as the switch's own (hard) restart.
- Hardware vs clients: `_is_network_device` trusts the manufacturer, a
  `unifi` identifier or a model, never the name. Clients are UniFi device
  trackers whose MAC isn't hardware; `ap_mac` says which access point.
- An ordered run waits for each device to drop off and come back
  (`_async_wait_until_back`, polling the tracker) when `wait_for_online` is
  on, and ends `stopped` with `stopped_reason` when one doesn't. Repairs
  (`no_restart_button`, `scheduled_run_problem`) clear themselves.
- Diagnostics list each entity's attribute names and `ip_in` (which hold an
  IP), never the values.
- An ordered run publishes progress in `hass.data[DOMAIN]["restart_progress"]`
  and `unifi_mgmt_restart_progress`, with `started_at` and, once it ends,
  `finished_at`; a cancelled run ends with `phase` and summary `status`
  `cancelled` and `index` at the step it stopped.
- The page has four tabs (`TABS`; `_tab`, remembered in `localStorage`
  `unifi_mgmt_tab`): **UniFi devices** (`devices`, with summary tiles),
  **Connected** (`connected`), **Network** (`network`) and **Configuration**
  (`config`: schedule, restart order, recent runs). The progress card shows
  on all of them. Action results go
  through `_toast` / `_fail`; `_error` is only for the device list failing
  to load. Wrap every `localStorage` use (`readStore` / `writeStore`).
- The gateway monitor listens to state changes with an `event_filter`
  (`_went_away`): only a device tracker leaving `home` reaches it.

## Stable surface (since 1.0.0)

Don't rename or remove these without a major release and a CHANGELOG entry:

- Actions: `unifi_mgmt.restart_device`, `unifi_mgmt.restart_all`,
  `unifi_mgmt.update_all`, `unifi_mgmt.cancel_restart`.
- Events: `unifi_mgmt_restart_progress`, `unifi_mgmt_restart_finished`, and
  the keys the README documents.
- Websocket commands `unifi_mgmt/panel/*` and the panel's tabs.
- Entity unique IDs `<entry_id>_<key>`: `next_restart`, `last_run`,
  `running`, `restart_all`, `update_all`, `cancel_run`, `scheduled_restart`,
  `wait_for_online`, `schedule_frequency`, `schedule_time`.
- Stored settings keys (`settings.py` `DEFAULT_SETTINGS`), schedule and
  history formats.

## Open decisions

- Protect / Access support would be its own product surface; not started.
- The Connected tab shows the access point a wireless client is on (from
  `ap_mac`). Which switch port a wired client is on isn't exposed by the
  UniFi integration's trackers; not started.

<!-- BEGIN bisman-automations shared rules -->
<!-- This block is the same in every bisman-automations repo. Edit it in
     bisman-automations/.github (templates/CLAUDE.shared.md) and copy it to
     every repo; the Validate workflow's "standards" job checks it matches. -->

## Shared rules (every bisman-automations repo)

### Releases

- The version lives in `custom_components/<domain>/manifest.json`. Anything
  else that repeats it is called out in the repo-specific notes below and is
  bumped in the same commit.
- Versions follow [Semantic Versioning](https://semver.org): patch for fixes,
  translations, docs and CI; minor for new features, options or entities;
  major when something users rely on is removed or renamed (entities,
  services, events, options) or setup has to be redone.
- Check what is released before choosing a version:
  `git ls-remote --tags origin | awk -F/ '{print $3}' | sort -V | tail -1`
  (`sort -V`: plain sorting puts `v1.10.0` before `v1.9.0`). Never add
  changes to a released version. If the manifest version has no tag yet,
  add to its CHANGELOG section instead of bumping again.
- Every push to `main` ships as a release. In that same commit, named
  `Release X.Y.Z`, bump the manifest version and write the notes directly
  under a new `## [X.Y.Z] - YYYY-MM-DD` heading in `CHANGELOG.md` (Keep a
  Changelog: Added, Changed, Deprecated, Removed, Fixed, Security), with
  that version's compare link at the bottom. There is no `## [Unreleased]`
  section and no `[Unreleased]:` compare link. New work is not collected
  under a holding heading and moved later; the release commit is where the
  heading and the entries are written. The standards check fails if a
  `## [Unreleased]` heading is present.
- Ask Donavan before every push. Push fast-forward only: never force-push,
  rebase or amend anything already pushed, or rewrite history in any other
  way. Rewriting history orphans the release tags (it broke drafting in
  ha-button-actions).
- Pushing to `main` runs **Draft release**, which creates or refreshes a
  draft `vX.Y.Z` with that version's CHANGELOG section as the notes, the
  commits since the last release and `<domain>.zip`. **Donavan publishes
  the draft himself**, and publishing creates the tag. Never create or push
  tags, publish releases, or edit published releases.
- Publishing runs **Release check**: the tag must match the manifest version
  and the CHANGELOG, and be on `main`. If it fails, fix it with a new patch
  release, not by moving the tag.

### Commits

- Author commits as `Donavan Becker <donavan.becker@icloud.com>` (set
  `git config user.name` / `user.email` in the clone). HACS's
  default-repository check needs the submitter to have a fair share of the
  commits. Credit an AI assistant with a `Co-Authored-By:` trailer if you
  like, never as the author.
- Subject lines are plain, imperative and say what changed for the user
  ("Show Pico remotes as unavailable when Lutron isn't running"). No
  `fix:`/`feat:` prefixes. Release commits are "Release X.Y.Z".
- Commit and push only when asked.

### CI (shared workflows)

- `.github/workflows/` holds four thin callers of the reusable workflows in
  [bisman-automations/.github](https://github.com/bisman-automations/.github):
  `test.yml` (lint, frontend, pytest on the oldest supported and the newest
  Home Assistant, plus the upcoming one as information only), `validate.yml`
  (hassfest, HACS, standards), `draft-release.yml` and `release-check.yml`.
  Don't add jobs to the callers. Use the shared workflow's inputs, or change
  the shared workflow so every repo gets the improvement.
- `requirements_test.txt` leaves `pytest-homeassistant-custom-component`
  unpinned (newest Home Assistant) and pins ruff (and mypy where used).
  `requirements_test_min.txt` pins the harness release for the minimum in
  `hacs.json`: the newest harness release of that month. CI fails if they
  drift apart.
- Raising the minimum Home Assistant means changing, together: `hacs.json`,
  `requirements_test_min.txt`, `python-min` in `test.yml` (3.13 up to
  2026.2, 3.14 from 2026.3), the README's Home Assistant badge, and a
  CHANGELOG entry.
- Home Assistant 2026.3 and newer need Python 3.14 (3.14.2+).
- The published hassfest rejects `categories` in `manifest.json` and Pillow
  in `requirements`. Leave both out.
- Dependabot (`.github/dependabot.yml`) proposes action and pinned-tool
  updates weekly. It ignores the test harness on purpose.
- Test and Validate also run every Thursday, the day after Home Assistant's
  betas come out. The **next** test job (newest pre-release harness) is
  information only: when it fails, fix the cause before that release ships.

### Before saying work is done

Run from the repo root, in a Python 3.14 venv with `requirements_test.txt`
installed:

```
ruff check .
ruff format --check .
pytest
```

Also run `node --test tests/*.mjs` when the repo has Node tests, mypy when
the repo-specific notes list it, and the tests in a second venv with
`requirements_test_min.txt` when a change could behave differently on the
oldest supported Home Assistant. The standards check (also in CI) is
`python <path to bisman-automations/.github>/scripts/check_repo.py .`.

### Code and docs

- Support every Home Assistant from the `hacs.json` minimum to the newest
  release. Check for deprecations in the newest release and the beta.
- Keep entity IDs, unique IDs, service names and event names stable. When
  one has to change, migrate it and say so under Changed in the CHANGELOG.
- `strings.json` and `translations/en.json` hold the same keys. Home
  Assistant reads only `translations/`, so change both in the same commit.
- Never put personal details in the repo (README, CHANGELOG, code, tests,
  screenshots): no names, addresses, account or device identifiers, or real
  entity IDs. Use placeholders such as `light.living_room`.
- `README.md` is user documentation with the standard header (badges, HACS
  and "add integration" My buttons) and sections Installation, Setup, ...,
  Troubleshooting, Development, License. Use plain language and show names,
  not entity IDs, wherever the UI does.
<!-- END bisman-automations shared rules -->

/**
 * UniFi Mgmt sidebar panel.
 */

// localStorage can be missing or throw (private windows, blocked storage).
function readStore(key) {
  try {
    return window.localStorage.getItem(key);
  } catch (_) {
    return null;
  }
}

function writeStore(key, value) {
  try {
    window.localStorage.setItem(key, value);
  } catch (_) {}
}
class UnifiMgmtPanel extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._devices = [];
    this._loading = true;
    this._refreshing = false;
    this._error = null;
    this._restarting = new Set();
    this._restartAllRunning = false;
    this._filter = "";
    this._sort = "role";
    this._offlineOnly = false;
    this._schedule = null;
    this._scheduleSaving = false;
    this._scheduleMsg = null;
    this._settings = null;
    this._history = [];
    this._cacheInfo = null;
    this._fromCache = false;
    this._debug = null;
    this._dryRun = null;
    this._progress = null;
    this._progressTimer = null;
    this._progressUnsub = null;
    this._orderDraft = null;
    this._orderSaving = false;
    this._siteFilter = null;
    this._updateOnly = false;
    this._compact = readStore("unifi_mgmt_compact") === "1";
    this._dragIndex = null;
    // "devices", "connected" or "config"; remembered on this browser.
    const savedTab = readStore("unifi_mgmt_tab");
    this._tab = ["config", "connected"].includes(savedTab) ? savedTab : "devices";
    // Connected devices tab: everything else on the UniFi network
    this._clients = null;
    this._clientsLoading = false;
    this._clientFilter = "";
    this._clientOnlineOnly = true;
    this._toastMsg = null;
    this._toastTimer = null;
    this._progressHidden = false;
    // notify actions the settings can send results to
    this._notifyServices = [];
  }

  // A short message at the bottom of the page. Errors stay longer.
  _toast(text, kind = "info") {
    this._toastMsg = { text: String(text), kind };
    clearTimeout(this._toastTimer);
    this._toastTimer = setTimeout(() => {
      this._toastMsg = null;
      this._render();
    }, kind === "error" ? 8000 : 3500);
    this._render();
  }

  _fail(err) {
    this._toast((err && err.message) || String(err), "error");
  }

  _setTab(tab) {
    this._tab = ["config", "connected"].includes(tab) ? tab : "devices";
    writeStore("unifi_mgmt_tab", this._tab);
    this._render();
    if (this._tab === "connected") this._loadClients();
  }

  async _loadClients() {
    if (!this._hass || this._clientsLoading) return;
    this._clientsLoading = true;
    this._render();
    try {
      const result = await this._ws("unifi_mgmt/panel/clients", {}, 20000);
      this._clients = result.clients || [];
    } catch (err) {
      this._fail(err);
      this._clients = this._clients || [];
    } finally {
      this._clientsLoading = false;
      this._render();
    }
  }

  _renderConnectedTab() {
    const all = this._clients || [];
    const online = all.filter((c) => c.online).length;
    const f = this._clientFilter.trim().toLowerCase();
    const shown = all.filter((c) => {
      if (this._clientOnlineOnly && !c.online) return false;
      if (!f) return true;
      return [c.name, c.ip, c.mac, c.connected_to, c.essid, c.manufacturer]
        .filter(Boolean)
        .some((v) => String(v).toLowerCase().includes(f));
    });
    const where = (c) =>
      !c.online ? "—" : c.connected_to ? c.connected_to : c.wired ? "Wired" : "—";
    const rows = shown
      .map(
        (c) => `<div class="client-row ${c.online ? "" : "off"}">
          <div class="client-main">
            <div class="client-name">${
              c.device_id
                ? `<a class="device-link plain" href="/config/devices/device/${this._escape(c.device_id)}" target="_top">${this._escape(c.name)}</a>`
                : this._escape(c.name)
            }</div>
            <div class="client-sub">${this._escape(c.manufacturer || "")}${c.manufacturer ? " · " : ""}${this._escape(c.mac)}</div>
          </div>
          <div class="client-cell"><span class="muted">IP</span>${this._escape(c.ip || "—")}</div>
          <div class="client-cell"><span class="muted">On</span>${this._escape(where(c))}${c.essid ? ` · ${this._escape(c.essid)}` : ""}</div>
          <div class="client-cell">${c.online ? `<span class="badge online">Online</span>` : `<span class="badge unknown">Away</span>`}${c.guest ? ` <span class="badge unknown">Guest</span>` : ""}</div>
        </div>`
      )
      .join("");
    return `
      <div class="toolbar">
        <input type="search" placeholder="Filter by name, IP, MAC, access point or network…" value="${this._escape(this._clientFilter)}" id="client-filter" />
        <button class="toggle ${this._clientOnlineOnly ? "active" : ""}" id="client-online">Online only</button>
        <button class="refresh" id="client-refresh">Refresh</button>
      </div>
      <div class="order-hint">${online} online · ${all.length} known to UniFi. Your gateway, switches and access points are on the UniFi devices tab.</div>
      ${
        this._clients === null || (this._clientsLoading && !all.length)
          ? `<div class="loading">Loading connected devices…</div>`
          : shown.length
          ? `<div class="client-list">${rows}</div>`
          : `<div class="empty">${all.length ? "Nothing matches the filter." : "The UniFi integration isn't tracking any clients."}</div>`
      }`;
  }

  set hass(hass) {
    this._hass = hass;
    if (!this._loaded) {
      this._loaded = true;
      this._hydrateFromLocalCache();
      this._render();
      this._bootstrap();
    }
  }

  connectedCallback() {
    if (this._hass && this._loaded) {
      this._bootstrap();
    }
  }

  _localCacheKey() {
    return "unifi_mgmt_device_cache_v1";
  }

  _hydrateFromLocalCache() {
    try {
      const raw = localStorage.getItem(this._localCacheKey());
      if (!raw) return;
      const parsed = JSON.parse(raw);
      if (Array.isArray(parsed.devices) && parsed.devices.length) {
        this._devices = parsed.devices;
        this._fromCache = true;
        this._loading = false;
        this._cacheInfo = { age: parsed.saved_at ? (Date.now() - parsed.saved_at) / 1000 : null };
      }
    } catch (_) {}
  }

  _persistLocalCache(devices) {
    try {
      localStorage.setItem(
        this._localCacheKey(),
        JSON.stringify({ devices, saved_at: Date.now() })
      );
    } catch (_) {}
  }

  async _ws(type, payload = {}, timeoutMs = 15000) {
    if (!this._hass) throw new Error("Home Assistant not ready");
    const promise = this._hass.connection.sendMessagePromise({ type, ...payload });
    let timer;
    const timeout = new Promise((_, reject) => {
      timer = setTimeout(() => reject(new Error(`Timeout waiting for ${type}`)), timeoutMs);
    });
    try {
      return await Promise.race([promise, timeout]);
    } finally {
      clearTimeout(timer);
    }
  }

  
  async _pollProgress() {
    try {
      const result = await this._ws("unifi_mgmt/panel/restart_progress", {}, 5000);
      this._progress = result.progress || null;
      if (this._progress && this._progress.running) {
        this._restartAllRunning = true;
      }
      this._render();
      if (this._progress && this._progress.running) {
        this._progressTimer = setTimeout(() => this._pollProgress(), 1000);
      } else {
        this._progressTimer = null;
      }
    } catch (_) {
      if (this._restartAllRunning) {
        this._progressTimer = setTimeout(() => this._pollProgress(), 2000);
      }
    }
  }

  _startProgressWatch() {
    if (this._progressTimer) clearTimeout(this._progressTimer);
    this._pollProgress();
    if (this._hass && !this._progressUnsub) {
      try {
        this._progressUnsub = this._hass.connection.subscribeEvents(
          (event) => {
            this._progress = event.data || null;
            if (this._progress && this._progress.running) {
              this._restartAllRunning = true;
            }
            if (this._progress && !this._progress.running) {
              this._restartAllRunning = false;
              this._progressHidden = false;
              this._loadHistory();
            }
            this._render();
          },
          "unifi_mgmt_restart_progress"
        );
      } catch (_) {}
    }
  }

  _stopProgressWatch() {
    if (this._progressTimer) {
      clearTimeout(this._progressTimer);
      this._progressTimer = null;
    }
  }

  _progressLabel() {
    const p = this._progress;
    if (!p || !p.running) return null;
    const idx = p.index || 0;
    const total = p.total || 0;
    const name = p.current_name || "";
    const role = p.current_role || "";
    const updating = p.kind === "update";
    const noun = updating ? "update" : "restart";
    if (p.phase === "waiting_tier") {
      return `Waiting ${p.wait_seconds || "…"}s before next tier… (${idx}/${total})`;
    }
    if (p.phase === "waiting_device") {
      return `Waiting ${p.wait_seconds || "…"}s before next device… (${idx}/${total})`;
    }
    if (p.phase === "waiting_online" && name) {
      return `Waiting for ${name} to come back online (up to ${p.wait_seconds || "…"}s) — ${idx}/${total}`;
    }
    if ((p.phase === "restarting" || p.phase === "updating") && name) {
      return `${updating ? "Updating" : "Restarting"} ${name}${role ? ` (${role})` : ""} — ${idx}/${total}`;
    }
    if (p.phase === "starting") {
      return `Starting ordered ${noun}… 0/${total}`;
    }
    return `Ordered ${noun} in progress… ${idx}/${total}`;
  }

  _siteList() {
    const sites = new Set();
    for (const d of this._devices) {
      if (d.site) sites.add(d.site);
    }
    return [...sites].sort();
  }

  _toggleExclude(deviceId) {
    const cur = new Set(
      (this._settings && this._settings.excluded_device_ids) || []
    );
    if (cur.has(deviceId)) cur.delete(deviceId);
    else cur.add(deviceId);
    this._saveSettings({ excluded_device_ids: [...cur] });
  }

  _setDeviceDelay(deviceId, seconds) {
    const delays = {
      ...((this._settings && this._settings.device_delays) || {}),
    };
    const n = Math.max(0, Math.min(600, Number(seconds) || 0));
    if (n <= 0) delete delays[deviceId];
    else delays[deviceId] = n;
    this._saveSettings({ device_delays: delays });
  }

  _onDragStart(index) {
    this._dragIndex = index;
  }

  _onDrop(index) {
    if (this._dragIndex == null || this._dragIndex === index) return;
    const list = this._restartableOrdered().map((d) => d.device_id);
    const [item] = list.splice(this._dragIndex, 1);
    list.splice(index, 0, item);
    this._orderDraft = list;
    this._dragIndex = null;
    this._render();
  }

  _restartableOrdered() {
    const restartable = this._devices.filter((d) => d.can_restart);
    const saved = (this._settings && this._settings.restart_order) || [];
    if (this._orderDraft) {
      const byId = Object.fromEntries(restartable.map((d) => [d.device_id, d]));
      const list = [];
      const seen = new Set();
      for (const id of this._orderDraft) {
        if (byId[id] && !seen.has(id)) {
          list.push(byId[id]);
          seen.add(id);
        }
      }
      for (const d of restartable) {
        if (!seen.has(d.device_id)) list.push(d);
      }
      return list;
    }
    if (saved.length) {
      const byId = Object.fromEntries(restartable.map((d) => [d.device_id, d]));
      const list = [];
      const seen = new Set();
      for (const id of saved) {
        if (byId[id] && !seen.has(id)) {
          list.push(byId[id]);
          seen.add(id);
        }
      }
      // append missing in default visual order (current devices order is role-sorted)
      for (const d of restartable) {
        if (!seen.has(d.device_id)) list.push(d);
      }
      return list;
    }
    return restartable;
  }

  _moveOrder(index, delta) {
    const list = this._restartableOrdered().map((d) => d.device_id);
    const j = index + delta;
    if (j < 0 || j >= list.length) return;
    const tmp = list[index];
    list[index] = list[j];
    list[j] = tmp;
    this._orderDraft = list;
    this._render();
  }

  async _saveOrder() {
    const list = this._restartableOrdered().map((d) => d.device_id);
    this._orderSaving = true;
    this._render();
    try {
      if (await this._saveSettings({ restart_order: list }, "Restart order saved")) {
        this._orderDraft = null;
      }
    } finally {
      this._orderSaving = false;
      this._render();
    }
  }

  async _resetOrder() {
    this._orderDraft = [];
    this._orderSaving = true;
    this._render();
    try {
      if (await this._saveSettings({ restart_order: [] }, "Restart order reset to role default")) {
        this._orderDraft = null;
      }
    } finally {
      this._orderSaving = false;
      this._render();
    }
  }

  _renderOrderEditor() {
    const list = this._restartableOrdered();
    if (!list.length) {
      return `<div class="order-card"><div class="loading">No restartable devices yet.</div></div>`;
    }
    const usingCustom =
      (this._orderDraft && this._orderDraft.length) ||
      (this._settings &&
        this._settings.restart_order &&
        this._settings.restart_order.length);
    const rows = list
      .map(
        (d, i) => `
        <div class="order-row ${(this._settings && (this._settings.excluded_device_ids || []).includes(d.device_id)) ? "excluded" : ""}" draggable="true" data-drag-idx="${i}">
          <span class="order-idx">${i + 1}</span>
          <span class="order-name">${this._escape(d.name)}
            <span class="order-role">${this._escape(d.role_label || d.role || "")}${(this._settings && (this._settings.excluded_device_ids || []).includes(d.device_id)) ? " · excluded" : ""}</span>
          </span>
          <span class="order-btns">
            <button type="button" class="order-move" data-idx="${i}" data-delta="-1" ${i === 0 ? "disabled" : ""} title="Move up">↑</button>
            <button type="button" class="order-move" data-idx="${i}" data-delta="1" ${i === list.length - 1 ? "disabled" : ""} title="Move down">↓</button>
          </span>
        </div>`
      )
      .join("");
    return `
      <div class="order-card">
        <div class="schedule-header">
          <div>
            <div class="schedule-title">Restart order</div>
            <div class="schedule-sub">
              ${
                usingCustom
                  ? "Custom order is active for Restart all / schedule / dry-run."
                  : "Using default role order (Gateway → Switch → Access Point). Move devices to customize."
              }
            </div>
          </div>
        </div>
        <div class="order-list">${rows}</div>
        <div class="schedule-actions">
          <button class="primary" id="order-save" ${this._orderSaving ? "disabled" : ""}>
            ${this._orderSaving ? "Saving…" : "Save order"}
          </button>
          <button class="role-btn" id="order-reset" ${this._orderSaving ? "disabled" : ""}>Reset to role default</button>
        </div>
      </div>`;
  }

  async _bootstrap() {
    // Cache-first paint
    this._hydrateFromLocalCache();
    if (!this._schedule) {
      this._schedule = {
        enabled: false,
        frequency: "off",
        weekday: 6,
        day_of_month: 1,
        month: 1,
        hour: 3,
        minute: 0,
        last_run: null,
        next_run: null,
      };
    }
    this._loading = !this._devices.length;
    this._render();
    // Parallel loads — each has its own timeout; never block the panel
    await Promise.allSettled([
      this._loadDevices(),
      this._loadSchedule(),
      this._loadSettings(),
      this._loadHistory(),
      this._tab === "connected" ? this._loadClients() : null,
    ]);
    this._loading = false;
    this._render();
    try {
      const result = await this._ws("unifi_mgmt/panel/restart_progress", {}, 5000);
      this._progress = result.progress || null;
      if (this._progress && this._progress.running) {
        this._restartAllRunning = true;
        this._startProgressWatch();
      }
      this._render();
    } catch (_) {}
  }

  async _loadDevices(force = false) {
    if (!this._hass) return;
    // Show local cache immediately so UI is never blank/hanging
    if (!this._devices.length) {
      this._hydrateFromLocalCache();
    }
    if (!this._devices.length) this._loading = true;
    else this._refreshing = true;
    this._error = null;
    this._render();
    try {
      const result = await this._ws(
        "unifi_mgmt/panel/devices",
        { force: !!force },
        20000
      );
      this._devices = result.devices || [];
      this._fromCache = !!result.cached;
      this._cacheInfo = {
        age: result.cache_age,
        fingerprint: result.fingerprint,
        stale: result.stale,
      };
      this._debug = result.debug || null;
      if (this._devices.length) {
        this._persistLocalCache(this._devices);
      }
      this._loading = false;
      this._refreshing = false;
      this._render();
    } catch (err) {
      this._loading = false;
      this._refreshing = false;
      if (!this._devices.length) {
        this._hydrateFromLocalCache();
      }
      if (!this._devices.length) {
        this._error =
          (err && err.message) ||
          String(err) ||
          "Could not load UniFi devices (websocket timeout or integration not ready).";
      } else {
        this._fromCache = true;
        this._toast(`Showing saved devices: refresh failed (${(err && err.message) || err})`, "error");
      }
      this._render();
    }
  }

  async _loadSchedule() {
    const fallback = {
      enabled: false,
      frequency: "off",
      weekday: 6,
      day_of_month: 1,
      month: 1,
      hour: 3,
      minute: 0,
      last_run: null,
      next_run: null,
    };
    try {
      const result = await this._ws("unifi_mgmt/panel/schedule", {}, 8000);
      this._schedule = result.schedule || fallback;
    } catch (err) {
      this._schedule = this._schedule || fallback;
    }
    this._render();
  }

  async _loadSettings() {
    try {
      const result = await this._ws("unifi_mgmt/panel/settings");
      this._notifyServices = result.notify_services || [];
      this._settings = result.settings || {
        delay_between_devices: 5,
        delay_between_roles: 30,
      };
      this._render();
    } catch (_) {
      this._settings = this._settings || {
        delay_between_devices: 5,
        delay_between_roles: 30,
      };
    }
  }

  async _loadHistory() {
    try {
      const result = await this._ws("unifi_mgmt/panel/history");
      this._history = result.history || [];
      this._render();
    } catch (_) {
      this._history = this._history || [];
    }
  }

  async _restart(deviceId) {
    if (!this._hass || this._restarting.has(deviceId)) return;
    this._restarting.add(deviceId);
    this._render();
    try {
      await this._ws("unifi_mgmt/panel/restart", { device_id: deviceId });
      const dev = this._devices.find((d) => d.device_id === deviceId);
      this._toast(`Restart sent to ${dev ? dev.name : "the device"}`);
      setTimeout(() => this._loadDevices(true), 1500);
    } catch (err) {
      this._fail(err);
    } finally {
      this._restarting.delete(deviceId);
      this._render();
    }
  }

  _restartAll(role = null) {
    return this._runAll("restart", role);
  }

  // An ordered restart or firmware update, optionally one role only.
  async _runAll(kind, role = null) {
    if (!this._hass || this._restartAllRunning) return;
    const updating = kind === "update";
    const label = role
      ? role === "ap"
        ? "access points"
        : role === "switch"
        ? "switches"
        : role === "gateway"
        ? "gateways"
        : role
      : updating
      ? "every device with an update (gateway → switch → AP)"
      : "all UniFi devices (gateway → switch → AP)";
    const question = updating
      ? `Install firmware updates on ${label}?\n\nOne device at a time. Each restarts when its update is done.`
      : `Restart ${label}?\n\nNetwork connectivity may drop briefly.`;
    if (!window.confirm(question)) {
      return;
    }
    this._restartAllRunning = true;
    this._progressHidden = false;
    this._progress = { running: true, kind, phase: "starting", index: 0, total: 0, started_at: new Date().toISOString() };
    this._render();
    this._startProgressWatch();
    const noun = updating ? "update" : "restart";
    try {
      const payload = { notify: true };
      if (role) payload.role = role;
      // Long timeout: many devices, waiting for each to come back, tier delays
      const result = await this._ws(`unifi_mgmt/panel/${noun}_all`, payload, 3600000);
      const ended = result.status === "cancelled" ? "cancelled" : result.status === "stopped" ? "stopped" : "finished";
      this._toast(
        result.status === "stopped"
          ? `Ordered ${noun} stopped: ${result.stopped_reason || "a device didn't come back"}`
          : `Ordered ${noun} ${ended}: ${result.restarted || 0} requested` +
              (result.failed ? `, ${result.failed} failed` : "") +
              (result.skipped ? `, ${result.skipped} skipped` : ""),
        result.status === "stopped" || result.failed ? "error" : "info"
      );
      // The server's own final progress (with its times) wins when it came first.
      if (!this._progress || this._progress.running) {
        const requested = ["restart_requested", "update_requested"];
        this._progress = {
          running: false,
          kind,
          phase: result.status === "completed" ? "done" : result.status,
          index: result.restarted || 0,
          total: (result.restarted || 0) + (result.failed || 0),
          started_at: result.started_at,
          finished_at: result.finished_at,
          stopped_reason: result.stopped_reason,
          completed: (result.results || []).filter((r) => requested.includes(r.status)),
          failed: (result.results || []).filter((r) => r.status === "failed"),
        };
      }
      await this._loadHistory();
      setTimeout(() => this._loadDevices(true), 2000);
      this._loadSchedule();
    } catch (err) {
      // Timeout does not mean backend stopped — keep watching progress
      if (String(err.message || err).toLowerCase().includes("timeout")) {
        this._toast("Still running on the server… watching progress.");
        this._startProgressWatch();
        return;
      }
      this._fail(err);
    } finally {
      // Only clear running if progress says done or error without timeout
      if (!this._progress || !this._progress.running) {
        this._restartAllRunning = false;
        this._stopProgressWatch();
      }
      this._render();
    }
  }

  async _powerCycle(deviceId, entityId, portName) {
    if (!window.confirm(`Power-cycle ${portName}?\n\nWhatever is plugged into it loses power for a few seconds.`)) {
      return;
    }
    try {
      await this._ws("unifi_mgmt/panel/power_cycle_port", { device_id: deviceId, entity_id: entityId });
      this._toast(`${portName} power-cycled`);
    } catch (err) {
      this._fail(err);
    }
  }

  async _saveSchedule(partial) {
    if (!this._hass || this._scheduleSaving) return;
    this._scheduleSaving = true;
    this._render();
    try {
      const result = await this._ws("unifi_mgmt/panel/schedule/set", partial);
      this._schedule = result.schedule || this._schedule;
      this._toast("Schedule saved");
    } catch (err) {
      this._fail(err);
    } finally {
      this._scheduleSaving = false;
      this._render();
    }
  }

    async _exportCsv() {
    try {
      const result = await this._ws("unifi_mgmt/panel/export", {}, 15000);
      const csv = result.csv || "";
      const blob = new Blob([csv], { type: "text/csv;charset=utf-8" });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = "unifi-mgmt-devices.csv";
      a.click();
      URL.revokeObjectURL(url);
      this._toast(`Exported ${result.count || 0} devices`);
    } catch (err) {
      this._fail(err);
    }
  }

  async _installUpdate(deviceId) {
    try {
      await this._ws("unifi_mgmt/panel/install_update", { device_id: deviceId });
      this._toast("Firmware update requested");
    } catch (err) {
      this._fail(err);
    }
  }

  async _dryRunPlan(role = null) {
    try {
      const payload = role ? { role } : {};
      const result = await this._ws("unifi_mgmt/panel/dry_run", payload);
      this._dryRun = result;
      const lines = (result.plan || [])
        .map((p, i) => {
          const tag =
            p.status === "will_restart"
              ? "RESTART"
              : p.status === "skipped_offline"
              ? "SKIP offline"
              : p.status === "skipped_busy"
              ? `SKIP busy (${p.note || "clients"})`
              : p.status === "excluded"
              ? "EXCLUDED"
              : p.status === "no_button"
              ? "NO BUTTON"
              : p.status || "?";
          return `${i + 1}. [${tag}] [${p.role || "?"}] ${p.name}`;
        })
        .join("\n");
      window.alert(
        `Dry-run (${result.will_restart ?? "?"} will restart / ${result.count || 0} in plan)\n` +
          `Mode: ${result.restart_mode || "auto"} · Skip offline: ${result.skip_offline}` +
          (result.skip_busy_clients ? ` · Skip APs over ${result.skip_busy_clients} clients` : "") +
          `\nWait until back online: ${result.wait_for_online ? `on (up to ${result.online_timeout}s)` : "off"}\n` +
          `Delays: ${result.delay_between_devices}s / ${result.delay_between_roles}s\n\n` +
          (lines || "(none)")
      );
    } catch (err) {
      this._fail(err);
    }
  }


  // Returns whether it was saved, so callers only move on after a save.
  async _saveSettings(partial, done = "Settings saved") {
    if (!this._hass) return false;
    try {
      const result = await this._ws("unifi_mgmt/panel/settings/set", partial);
      this._settings = result.settings || this._settings;
      if (result.notify_services) this._notifyServices = result.notify_services;
      this._settingsDraft = null;
      this._toast(done);
      return true;
    } catch (err) {
      this._fail(err);
      return false;
    }
  }

  _filteredDevices() {
    let list = [...this._devices];
    const excluded = new Set(
      (this._settings && this._settings.excluded_device_ids) || []
    );
    if (this._offlineOnly) {
      list = list.filter((d) => d.online === false);
    }
    if (this._updateOnly) {
      list = list.filter((d) => d.update_available);
    }
    if (this._siteFilter) {
      list = list.filter((d) => (d.site || "") === this._siteFilter);
    }
    const q = this._filter.trim().toLowerCase();
    if (q) {
      list = list.filter(
        (d) =>
          (d.name || "").toLowerCase().includes(q) ||
          (d.model || "").toLowerCase().includes(q) ||
          (d.ip || "").toLowerCase().includes(q) ||
          (d.role_label || "").toLowerCase().includes(q) ||
          (d.site || "").toLowerCase().includes(q)
      );
    }
    // Keep excluded visible but we mark them in the card
    this._excludedSet = excluded;
    const rank = { gateway: 0, switch: 1, ap: 2, other: 3 };
    if (this._sort === "name") {
      list.sort((a, b) => (a.name || "").localeCompare(b.name || ""));
    } else if (this._sort === "model") {
      list.sort((a, b) => (a.model || "").localeCompare(b.model || ""));
    } else if (this._sort === "status") {
      list.sort((a, b) => {
        const ao = a.online === true ? 0 : a.online === false ? 1 : 2;
        const bo = b.online === true ? 0 : b.online === false ? 1 : 2;
        if (ao !== bo) return ao - bo;
        return (a.name || "").localeCompare(b.name || "");
      });
    } else if (this._sort === "site") {
      list.sort((a, b) => (a.site || "").localeCompare(b.site || "") || (a.name || "").localeCompare(b.name || ""));
    } else {
      list.sort((a, b) => {
        const ra = rank[a.role] ?? 9;
        const rb = rank[b.role] ?? 9;
        if (ra !== rb) return ra - rb;
        const ao = a.online === true ? 0 : a.online === false ? 1 : 2;
        const bo = b.online === true ? 0 : b.online === false ? 1 : 2;
        if (ao !== bo) return ao - bo;
        return (a.name || "").localeCompare(b.name || "");
      });
    }
    return list;
  }

  _statusBadge(device) {
    if (device.online === true) return `<span class="badge online">Online</span>`;
    if (device.online === false) return `<span class="badge offline">Offline</span>`;
    return `<span class="badge unknown">Unknown</span>`;
  }

  _roleBadge(device) {
    const role = device.role || "other";
    return `<span class="badge role ${role}">${this._escape(device.role_label || role)}</span>`;
  }

  _formatUptime(val) {
    if (val == null || val === "" || val === "unknown" || val === "unavailable") return "—";
    const num = Number(val);
    if (!Number.isNaN(num) && num > 1e9) {
      const seconds = Math.floor(Date.now() / 1000 - num);
      if (seconds < 0) return "—";
      const d = Math.floor(seconds / 86400);
      const h = Math.floor((seconds % 86400) / 3600);
      const m = Math.floor((seconds % 3600) / 60);
      if (d > 0) return `${d}d ${h}h`;
      if (h > 0) return `${h}h ${m}m`;
      return `${m}m`;
    }
    if (typeof val === "string" && val.includes("T")) {
      try {
        const t = Date.parse(val);
        if (!Number.isNaN(t)) {
          const seconds = Math.floor((Date.now() - t) / 1000);
          if (seconds >= 0) {
            const d = Math.floor(seconds / 86400);
            const h = Math.floor((seconds % 86400) / 3600);
            const m = Math.floor((seconds % 3600) / 60);
            if (d > 0) return `${d}d ${h}h`;
            if (h > 0) return `${h}h ${m}m`;
            return `${m}m`;
          }
        }
      } catch (_) {}
    }
    return String(val);
  }

  _formatWhen(iso) {
    if (!iso) return "—";
    try {
      const d = new Date(iso);
      if (Number.isNaN(d.getTime())) return iso;
      return d.toLocaleString(undefined, {
        weekday: "short",
        year: "numeric",
        month: "short",
        day: "numeric",
        hour: "2-digit",
        minute: "2-digit",
      });
    } catch (_) {
      return iso;
    }
  }

  _weekdayName(n) {
    return ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"][n] || String(n);
  }

  _monthName(n) {
    return ["", "January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"][n] || String(n);
  }

  _countByRole(role) {
    return this._devices.filter((d) => d.role === role && d.can_restart).length;
  }

  _updatable() {
    return this._devices.filter((d) => d.update_available && d.update_entity_id).length;
  }

  _offlineCount() {
    return this._devices.filter((d) => d.online === false).length;
  }

  _renderSchedule() {
    const s = this._schedule;
    if (!s) {
      return `<div class="schedule-card"><div class="loading">Loading schedule…</div></div>`;
    }
    const freq = s.frequency || "off";
    const enabled = !!s.enabled && freq !== "off";
    const settings = {
      ...(this._settings || { delay_between_devices: 5, delay_between_roles: 30 }),
      ...(this._settingsDraft || {}),
    };

    return `
      <div class="schedule-card">
        <div class="schedule-header">
          <div>
            <div class="schedule-title">Ordered restart schedule</div>
            <div class="schedule-sub">Gateways first, then switches, then access points.</div>
          </div>
        </div>
        <div class="schedule-row">
          <label>Frequency</label>
          <select id="sched-freq">
            <option value="off" ${freq === "off" ? "selected" : ""}>Off</option>
            <option value="weekly" ${freq === "weekly" ? "selected" : ""}>Weekly</option>
            <option value="monthly" ${freq === "monthly" ? "selected" : ""}>Monthly</option>
            <option value="yearly" ${freq === "yearly" ? "selected" : ""}>Yearly</option>
          </select>
        </div>
        ${
          freq === "weekly"
            ? `<div class="schedule-row"><label>Weekday</label><select id="sched-weekday">${[0, 1, 2, 3, 4, 5, 6]
                .map((d) => `<option value="${d}" ${Number(s.weekday) === d ? "selected" : ""}>${this._weekdayName(d)}</option>`)
                .join("")}</select></div>`
            : ""
        }
        ${
          freq === "monthly" || freq === "yearly"
            ? `<div class="schedule-row"><label>Day of month</label><select id="sched-dom">${Array.from({ length: 28 }, (_, i) => i + 1)
                .map((d) => `<option value="${d}" ${Number(s.day_of_month) === d ? "selected" : ""}>${d}</option>`)
                .join("")}</select></div>`
            : ""
        }
        ${
          freq === "yearly"
            ? `<div class="schedule-row"><label>Month</label><select id="sched-month">${Array.from({ length: 12 }, (_, i) => i + 1)
                .map((m) => `<option value="${m}" ${Number(s.month) === m ? "selected" : ""}>${this._monthName(m)}</option>`)
                .join("")}</select></div>`
            : ""
        }
        ${
          freq !== "off"
            ? `<div class="schedule-row"><label>Time (local)</label><div class="time-pair"><select id="sched-hour">${Array.from({ length: 24 }, (_, i) => i)
                .map((h) => `<option value="${h}" ${Number(s.hour) === h ? "selected" : ""}>${String(h).padStart(2, "0")}</option>`)
                .join("")}</select><span>:</span><select id="sched-minute">${[0, 15, 30, 45]
                .concat(Number(s.minute) % 15 !== 0 ? [Number(s.minute)] : [])
                .sort((a, b) => a - b)
                .map((m) => `<option value="${m}" ${Number(s.minute) === m ? "selected" : ""}>${String(m).padStart(2, "0")}</option>`)
                .join("")}</select></div></div>`
            : ""
        }
        <div class="schedule-row">
          <label>Delay between devices</label>
          <input type="number" id="set-delay-dev" min="0" max="120" value="${settings.delay_between_devices}" style="width:5rem" />
          <span class="muted">seconds</span>
        </div>
        <div class="schedule-row">
          <label>Delay between tiers</label>
          <input type="number" id="set-delay-role" min="0" max="600" value="${settings.delay_between_roles}" style="width:5rem" />
          <span class="muted">seconds</span>
        </div>
        <div class="schedule-row">
          <label>Wait until back online</label>
          <select id="set-wait-online">
            <option value="true" ${settings.wait_for_online !== false ? "selected" : ""}>On</option>
            <option value="false" ${settings.wait_for_online === false ? "selected" : ""}>Off</option>
          </select>
          <span class="muted">give up after</span>
          <input type="number" id="set-online-timeout" min="30" max="1800" value="${settings.online_timeout || 300}" style="width:5rem" />
          <span class="muted">seconds, and stop the run</span>
        </div>
        <div class="schedule-row">
          <label>Skip busy access points</label>
          <input type="number" id="set-busy" min="0" max="1000" value="${settings.skip_busy_clients || 0}" style="width:5rem" />
          <span class="muted">skip an access point with more clients than this (0: never)</span>
        </div>
        <div class="schedule-row">
          <label>Also send results to</label>
          <select id="set-notify-target">
            <option value="" ${!settings.notify_target ? "selected" : ""}>Home Assistant only</option>
            ${[...new Set([...(this._notifyServices || []), ...(settings.notify_target ? [settings.notify_target] : [])])]
              .map((n) => `<option value="${this._escape(n)}" ${settings.notify_target === n ? "selected" : ""}>notify.${this._escape(n)}</option>`)
              .join("")}
          </select>
        </div>
        <div class="schedule-row">
          <label>Gateway offline alert</label>
          <select id="set-gw-notify">
            <option value="true" ${settings.gateway_offline_notify !== false ? "selected" : ""}>On</option>
            <option value="false" ${settings.gateway_offline_notify === false ? "selected" : ""}>Off</option>
          </select>
        </div>
        <div class="schedule-row">
          <label>Skip offline devices</label>
          <select id="set-skip-offline">
            <option value="true" ${settings.skip_offline !== false ? "selected" : ""}>On</option>
            <option value="false" ${settings.skip_offline === false ? "selected" : ""}>Off</option>
          </select>
        </div>
        <div class="schedule-row">
          <label>Restart mode</label>
          <select id="set-restart-mode">
            <option value="auto" ${ (settings.restart_mode || "auto") === "auto" ? "selected" : ""}>Auto</option>
            <option value="soft" ${settings.restart_mode === "soft" ? "selected" : ""}>Soft</option>
            <option value="hard" ${settings.restart_mode === "hard" ? "selected" : ""}>Hard</option>
          </select>
        </div>
        <div class="schedule-row">
          <label>Hide virtual devices</label>
          <select id="set-hide-virtual">
            <option value="true" ${settings.hide_virtual !== false ? "selected" : ""}>On</option>
            <option value="false" ${settings.hide_virtual === false ? "selected" : ""}>Off</option>
          </select>
        </div>
        <div class="schedule-meta">
          <div><span class="muted">Status</span> ${enabled ? `<span class="badge online">Scheduled</span>` : `<span class="badge unknown">Off</span>`}</div>
          <div><span class="muted">Next</span> ${this._escape(this._formatWhen(s.next_run))}</div>
          <div><span class="muted">Last run</span> ${this._escape(this._formatWhen(s.last_run))}</div>
        </div>
        <div class="schedule-actions">
          <button class="primary" id="sched-save" ${this._scheduleSaving ? "disabled" : ""}>${this._scheduleSaving ? "Saving…" : "Save schedule & delays"}</button>
        </div>
      </div>
    `;
  }

  _render() {
    const devices = this._filteredDevices();
    const onlineCount = this._devices.filter((d) => d.online === true).length;
    const total = this._devices.length;
    const offline = this._offlineCount();
    const restartable = this._devices.filter((d) => d.can_restart).length;
    const g = this._countByRole("gateway");
    const s = this._countByRole("switch");
    const a = this._countByRole("ap");
    const delayDev = (this._settings && this._settings.delay_between_devices) || 5;
    const delayRole = (this._settings && this._settings.delay_between_roles) || 30;

    this.shadowRoot.innerHTML = `
      <style>
        :host { display:block; padding:16px; font-family: var(--paper-font-body1_-_font-family, Roboto, Noto, sans-serif); color: var(--primary-text-color); background: var(--primary-background-color); min-height:100%; box-sizing:border-box; }
        .header { display:flex; flex-wrap:wrap; align-items:center; gap:12px; margin-bottom:16px; }
        h1 { margin:0; font-size:1.5rem; font-weight:500; }
        .stats { color: var(--secondary-text-color); font-size:0.9rem; }
        .cache-pill { font-size:0.75rem; padding:2px 8px; border-radius:999px; background: rgba(142,142,147,0.2); color: var(--secondary-text-color); }
        .cache-pill.live { background: rgba(48,209,88,0.2); color:#30d158; }
        .toolbar { display:flex; flex-wrap:wrap; gap:8px; margin-bottom:12px; align-items:center; }
        input[type="search"] { flex:1; min-width:180px; padding:8px 12px; border:1px solid var(--divider-color); border-radius:8px; background: var(--card-background-color); color: var(--primary-text-color); font-size:0.95rem; }
        select, input[type="number"] { padding:8px 12px; border:1px solid var(--divider-color); border-radius:8px; background: var(--card-background-color); color: var(--primary-text-color); }
        button.refresh, button.primary { padding:8px 14px; border:none; border-radius:8px; background: var(--primary-color); color: var(--text-primary-color, #fff); cursor:pointer; font-weight:500; }
        button.refresh:hover, button.primary:hover { filter:brightness(1.1); }
        button.restart-all, button.role-btn, button.toggle { padding:8px 12px; border:1px solid var(--primary-color); border-radius:8px; background:transparent; color: var(--primary-color); cursor:pointer; font-weight:500; }
        button.restart-all:hover:not(:disabled), button.role-btn:hover:not(:disabled) { background: var(--primary-color); color: var(--text-primary-color, #fff); }
        button.toggle.active { background: var(--primary-color); color: var(--text-primary-color, #fff); }
        button:disabled { opacity:0.5; cursor:not-allowed; }
        .role-bar { display:flex; flex-wrap:wrap; gap:8px; margin-bottom:12px; }
        .order-hint { font-size:0.8rem; color: var(--secondary-text-color); margin-bottom:12px; }
        .progress-card { background: var(--card-background-color); border:1px solid var(--divider-color); border-radius:12px; padding:14px 16px; margin-bottom:12px; }
        .progress-title { font-weight:600; margin-bottom:8px; }
        .progress-bar { height:8px; border-radius:999px; background: rgba(142,142,147,0.25); overflow:hidden; }
        .progress-fill { height:100%; background: var(--primary-color); transition: width 0.3s ease; }
        .progress-meta { margin-top:8px; font-size:0.8rem; color: var(--secondary-text-color); }
        .order-card { background: var(--card-background-color); border-radius:12px; padding:16px; border:1px solid var(--divider-color); margin-bottom:16px; display:flex; flex-direction:column; gap:12px; }
        .order-list { display:flex; flex-direction:column; gap:6px; }
        .order-row { display:flex; align-items:center; gap:10px; padding:8px 10px; border-radius:8px; background: rgba(142,142,147,0.08); }
        .order-idx { width:1.5rem; text-align:right; color: var(--secondary-text-color); font-variant-numeric: tabular-nums; }
        .order-name { flex:1; font-weight:500; }
        .order-role { margin-left:8px; font-weight:400; font-size:0.8rem; color: var(--secondary-text-color); }
        .order-btns { display:flex; gap:4px; }
        .order-move { width:2rem; height:2rem; border:1px solid var(--divider-color); border-radius:6px; background:transparent; color: var(--primary-text-color); cursor:pointer; }
        .order-move:hover:not(:disabled) { background: var(--primary-color); color: var(--text-primary-color, #fff); border-color: var(--primary-color); }
        .order-move:disabled { opacity:0.35; cursor:not-allowed; }
        .order-row[draggable="true"] { cursor: grab; }
        .order-row.excluded { opacity: 0.45; }
        .site-chips { display:flex; flex-wrap:wrap; gap:6px; margin-bottom:12px; }
        .chip { padding:4px 10px; border-radius:999px; border:1px solid var(--divider-color); background:transparent; color: var(--primary-text-color); cursor:pointer; font-size:0.8rem; }
        .chip.active { background: var(--primary-color); color: var(--text-primary-color, #fff); border-color: var(--primary-color); }
        .grid.compact { grid-template-columns: repeat(auto-fill, minmax(220px, 1fr)); gap:8px; }
        .grid.compact .card { padding:10px; gap:6px; }
        .card-extra { display:flex; flex-wrap:wrap; gap:8px 12px; align-items:center; font-size:0.8rem; }
        .delay-label { display:flex; align-items:center; gap:4px; color: var(--secondary-text-color); }
        .delay-input { width:3.5rem; padding:2px 6px; border:1px solid var(--divider-color); border-radius:6px; background: var(--card-background-color); color: var(--primary-text-color); }

        .card.restarting { outline: 2px solid var(--primary-color); }
        .grid { display:grid; grid-template-columns: repeat(auto-fill, minmax(300px, 1fr)); gap:12px; }
        .card { background: var(--card-background-color); border-radius:12px; padding:16px; border:1px solid var(--divider-color); display:flex; flex-direction:column; gap:10px; }
        .card-header { display:flex; justify-content:space-between; align-items:flex-start; gap:8px; }
        .name { font-weight:600; font-size:1.05rem; word-break:break-word; }
        .model { color: var(--secondary-text-color); font-size:0.85rem; }
        .badges { display:flex; flex-direction:column; align-items:flex-end; gap:4px; }
        .badge { font-size:0.75rem; padding:2px 8px; border-radius:999px; font-weight:500; white-space:nowrap; }
        .badge.online { background: rgba(48,209,88,0.2); color:#30d158; }
        .badge.offline { background: rgba(255,69,58,0.2); color:#ff453a; }
        .badge.unknown { background: rgba(142,142,147,0.2); color: var(--secondary-text-color); }
        .badge.role { background: rgba(10,132,255,0.15); color: var(--primary-color, #0a84ff); }
        .badge.role.gateway { background: rgba(255,159,10,0.2); color:#ff9f0a; }
        .badge.role.switch { background: rgba(94,92,230,0.2); color:#5e5ce6; }
        .badge.role.ap { background: rgba(10,132,255,0.2); color:#0a84ff; }
        .badge.update { background: rgba(255,159,10,0.25); color:#ff9f0a; }
        .meta { display:grid; grid-template-columns: auto 1fr; gap:4px 12px; font-size:0.85rem; }
        .meta dt { color: var(--secondary-text-color); } .meta dd { margin:0; }
        .actions { margin-top:auto; display:flex; gap:8px; }
        button.restart { flex:1; padding:8px 12px; border:1px solid var(--divider-color); border-radius:8px; background:transparent; color: var(--primary-text-color); cursor:pointer; font-weight:500; }
        button.restart:hover:not(:disabled) { background: var(--primary-color); color: var(--text-primary-color, #fff); border-color: var(--primary-color); }
        .empty, .error, .loading { text-align:center; padding:48px 16px; color: var(--secondary-text-color); }
        .error { color: var(--error-color, #ff453a); }
        a.device-link { color: var(--primary-color); text-decoration:none; font-size:0.85rem; }
        .schedule-card { background: var(--card-background-color); border-radius:12px; padding:16px; border:1px solid var(--divider-color); margin-bottom:16px; display:flex; flex-direction:column; gap:12px; }
        .schedule-title { font-weight:600; font-size:1.05rem; }
        .schedule-sub { color: var(--secondary-text-color); font-size:0.85rem; margin-top:2px; }
        .schedule-row { display:flex; flex-wrap:wrap; align-items:center; gap:8px 16px; }
        .schedule-row label { min-width:140px; color: var(--secondary-text-color); font-size:0.9rem; }
        .time-pair { display:flex; align-items:center; gap:4px; }
        .schedule-meta { display:flex; flex-wrap:wrap; gap:12px 20px; font-size:0.85rem; }
        .schedule-meta .muted, .muted { color: var(--secondary-text-color); margin-right:6px; }
        .schedule-actions { display:flex; flex-wrap:wrap; align-items:center; gap:12px; }
        .schedule-msg { font-size:0.85rem; color: var(--secondary-text-color); }
        .hist { padding-top:4px; }
        .tabs { display:flex; gap:4px; border-bottom:1px solid var(--divider-color); margin-bottom:16px; }
        .tab { padding:10px 16px; border:none; border-bottom:2px solid transparent; background:transparent; color: var(--secondary-text-color); cursor:pointer; font-size:0.95rem; font-weight:500; margin-bottom:-1px; }
        .tab.active { color: var(--primary-color); border-bottom-color: var(--primary-color); }
        .progress-head { display:flex; align-items:center; justify-content:space-between; gap:8px; }
        .progress-card.cancelled .progress-fill { background: var(--warning-color, #ff9f0a); }
        .progress-actions { margin:8px 0; }
        button.link { border:none; background:transparent; color: var(--primary-color); cursor:pointer; font-size:0.85rem; padding:4px; }
        .toast { position:fixed; left:50%; bottom:24px; transform:translateX(-50%); max-width:min(560px, calc(100vw - 32px)); padding:12px 16px; border-radius:10px; background: var(--primary-text-color); color: var(--primary-background-color); box-shadow:0 4px 16px rgba(0,0,0,0.25); font-size:0.9rem; z-index:10; }
        .toast.bad { background: var(--error-color, #db4437); color:#fff; }
        @media (max-width: 600px) { .schedule-row label { min-width:100%; } .grid { grid-template-columns: 1fr; } }
        .client-list { display:flex; flex-direction:column; background: var(--card-background-color); border:1px solid var(--divider-color); border-radius:12px; overflow:hidden; }
        .client-row { display:grid; grid-template-columns: minmax(0,2fr) minmax(0,1fr) minmax(0,1.6fr) 9.5rem; gap:8px 16px; align-items:center; padding:10px 16px; border-top:1px solid var(--divider-color); font-size:0.9rem; }
        .client-row:first-child { border-top:none; }
        .client-row.off { opacity:0.6; }
        .client-name { font-weight:500; word-break:break-word; }
        .client-sub { color: var(--secondary-text-color); font-size:0.8rem; word-break:break-all; }
        .client-cell { min-width:0; overflow-wrap:anywhere; }
        .client-cell .muted { display:none; }
        .client-cell:last-child { text-align:right; }
        a.device-link.plain { color: inherit; font-size:inherit; }
        @media (max-width: 700px) {
          .client-row { grid-template-columns: 1fr auto; }
          .client-main { grid-column: 1 / 2; }
          .client-cell { grid-column: 1 / 2; font-size:0.85rem; }
          .client-cell .muted { display:inline; }
          .client-cell:last-child { grid-column: 2 / 3; grid-row: 1 / 2; }
        }
        details.poe { font-size:0.85rem; }
        details.poe summary { cursor:pointer; color: var(--secondary-text-color); }
        .poe-list { display:flex; flex-direction:column; gap:4px; margin-top:6px; }
        .poe-row { display:flex; align-items:center; justify-content:space-between; gap:8px; }
        button.role-btn.small { padding:4px 10px; font-size:0.8rem; }
        .progress-card.stopped .progress-fill { background: var(--error-color, #ff453a); }
        .hist-title { font-weight:500; margin-bottom:6px; font-size:0.9rem; }
        .hist-row { display:grid; grid-template-columns: 1.4fr 0.6fr 0.8fr; gap:8px; font-size:0.8rem; color: var(--secondary-text-color); padding:2px 0; }
      </style>

      <div class="header">
        <h1>UniFi Mgmt</h1>
        <span class="stats">${onlineCount} online · ${total} devices${offline ? ` · ${offline} offline` : ""}</span>
        ${
          this._refreshing
            ? `<span class="cache-pill">Verifying…</span>`
            : this._fromCache
            ? `<span class="cache-pill">Cached</span>`
            : total
            ? `<span class="cache-pill live">Live</span>`
            : ""
        }
      </div>

      <div class="tabs" role="tablist">
        <button class="tab ${this._tab === "devices" ? "active" : ""}" role="tab" aria-selected="${this._tab === "devices"}" data-tab="devices">UniFi devices</button>
        <button class="tab ${this._tab === "connected" ? "active" : ""}" role="tab" aria-selected="${this._tab === "connected"}" data-tab="connected">Connected${
          this._clients ? ` (${this._clients.filter((c) => c.online).length})` : ""
        }</button>
        <button class="tab ${this._tab === "config" ? "active" : ""}" role="tab" aria-selected="${this._tab === "config"}" data-tab="config">Configuration</button>
      </div>

      ${this._renderProgress()}

      ${
        this._tab === "config"
          ? `${this._renderSchedule()}${this._renderOrderEditor()}${this._renderHistory()}`
          : this._tab === "connected"
          ? this._renderConnectedTab()
          : this._renderDevicesTab(devices, { onlineCount, total, offline, restartable, g, s, a, delayDev, delayRole })
      }
      ${this._toastMsg ? `<div class="toast ${this._toastMsg.kind === "error" ? "bad" : ""}" role="status">${this._escape(this._toastMsg.text)}</div>` : ""}


    `;

    const filterEl = this.shadowRoot.getElementById("filter");
    if (filterEl) {
      filterEl.addEventListener("input", (e) => {
        this._filter = e.target.value;
        this._render();
        const again = this.shadowRoot.getElementById("filter");
        if (again) {
          again.focus();
          again.setSelectionRange(this._filter.length, this._filter.length);
        }
      });
    }
    const clientFilterEl = this.shadowRoot.getElementById("client-filter");
    if (clientFilterEl) {
      clientFilterEl.addEventListener("input", (e) => {
        this._clientFilter = e.target.value;
        this._render();
        const again = this.shadowRoot.getElementById("client-filter");
        if (again) {
          again.focus();
          again.setSelectionRange(this._clientFilter.length, this._clientFilter.length);
        }
      });
    }
    const clientOnlineEl = this.shadowRoot.getElementById("client-online");
    if (clientOnlineEl) clientOnlineEl.addEventListener("click", () => { this._clientOnlineOnly = !this._clientOnlineOnly; this._render(); });
    const clientRefreshEl = this.shadowRoot.getElementById("client-refresh");
    if (clientRefreshEl) clientRefreshEl.addEventListener("click", () => this._loadClients());
    const sortEl = this.shadowRoot.getElementById("sort");
    if (sortEl) sortEl.addEventListener("change", (e) => { this._sort = e.target.value; this._render(); });
    const offlineEl = this.shadowRoot.getElementById("offline-only");
    if (offlineEl) offlineEl.addEventListener("click", () => { this._offlineOnly = !this._offlineOnly; this._render(); });
    const updateEl = this.shadowRoot.getElementById("update-only");
    if (updateEl) updateEl.addEventListener("click", () => { this._updateOnly = !this._updateOnly; this._render(); });
    const compactEl = this.shadowRoot.getElementById("compact");
    if (compactEl) compactEl.addEventListener("click", () => {
      this._compact = !this._compact;
      writeStore("unifi_mgmt_compact", this._compact ? "1" : "0");
      this._render();
    });
    this.shadowRoot.querySelectorAll("button.chip[data-site]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const site = btn.getAttribute("data-site") || null;
        this._siteFilter = site || null;
        this._render();
      });
    });
    this.shadowRoot.querySelectorAll("button[data-exclude]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const id = btn.getAttribute("data-exclude");
        if (id) this._toggleExclude(id);
      });
    });
    this.shadowRoot.querySelectorAll("input.delay-input").forEach((inp) => {
      inp.addEventListener("change", () => {
        const id = inp.getAttribute("data-delay-id");
        if (id) this._setDeviceDelay(id, inp.value);
      });
    });
    this.shadowRoot.querySelectorAll(".order-row[draggable]").forEach((row) => {
      row.addEventListener("dragstart", () => this._onDragStart(Number(row.getAttribute("data-drag-idx"))));
      row.addEventListener("dragover", (e) => e.preventDefault());
      row.addEventListener("drop", () => this._onDrop(Number(row.getAttribute("data-drag-idx"))));
    });
    this.shadowRoot.querySelectorAll("button.tab[data-tab]").forEach((btn) => {
      btn.addEventListener("click", () => this._setTab(btn.getAttribute("data-tab")));
    });
    const hideEl = this.shadowRoot.getElementById("progress-hide");
    if (hideEl) hideEl.addEventListener("click", () => { this._progressHidden = true; this._render(); });
    const refreshEl = this.shadowRoot.getElementById("refresh");
    if (refreshEl) refreshEl.addEventListener("click", () => this._loadDevices(true));
    const restartAllEl = this.shadowRoot.getElementById("restart-all");
    if (restartAllEl) restartAllEl.addEventListener("click", () => this._restartAll(null));
    const cancelEl = this.shadowRoot.getElementById("cancel-restart");
    if (cancelEl) cancelEl.addEventListener("click", async () => {
      try {
        await this._ws("unifi_mgmt/panel/cancel_restart", {}, 5000);
        this._toast("Cancel requested: it stops after the current device.");
      } catch (err) {
        this._fail(err);
      }
    });
    const orderSave = this.shadowRoot.getElementById("order-save");
    if (orderSave) orderSave.addEventListener("click", () => this._saveOrder());
    const orderReset = this.shadowRoot.getElementById("order-reset");
    if (orderReset) orderReset.addEventListener("click", () => this._resetOrder());
    this.shadowRoot.querySelectorAll("button.order-move").forEach((btn) => {
      btn.addEventListener("click", () => {
        const idx = Number(btn.getAttribute("data-idx"));
        const delta = Number(btn.getAttribute("data-delta"));
        this._moveOrder(idx, delta);
      });
    });
    const updateAllEl = this.shadowRoot.getElementById("update-all");
    if (updateAllEl) updateAllEl.addEventListener("click", () => this._runAll("update", null));
    this.shadowRoot.querySelectorAll("button[data-poe-entity]").forEach((btn) => {
      btn.addEventListener("click", () =>
        this._powerCycle(btn.getAttribute("data-poe-device"), btn.getAttribute("data-poe-entity"), btn.getAttribute("data-poe-name"))
      );
    });
    const dryRunEl = this.shadowRoot.getElementById("dry-run");
    if (dryRunEl) dryRunEl.addEventListener("click", () => this._dryRunPlan(null));
    const exportEl = this.shadowRoot.getElementById("export-csv");
    if (exportEl) exportEl.addEventListener("click", () => this._exportCsv());
    this.shadowRoot.querySelectorAll("button[data-update]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const id = btn.getAttribute("data-update");
        if (id && window.confirm("Install firmware update for this device?")) {
          this._installUpdate(id);
        }
      });
    });
    this.shadowRoot.querySelectorAll("button.role-btn[data-role]").forEach((btn) => {
      btn.addEventListener("click", () => this._restartAll(btn.getAttribute("data-role")));
    });
    this.shadowRoot.querySelectorAll("button.restart[data-id]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const id = btn.getAttribute("data-id");
        if (id) this._restart(id);
      });
    });

    const saveBtn = this.shadowRoot.getElementById("sched-save");
    if (saveBtn) {
      saveBtn.addEventListener("click", () => {
        // Read every field before saving: a save redraws the page, and the
        // redrawn fields would show the old values again.
        const { schedule, settings } = this._readScheduleForm();
        this._saveSchedule(schedule);
        if (Object.keys(settings).length) this._saveSettings(settings);
      });
    }
    const freqEl = this.shadowRoot.getElementById("sched-freq");
    if (freqEl && this._schedule) {
      freqEl.addEventListener("change", () => {
        // Keep what was typed in the other fields through the redraw.
        const { schedule, settings } = this._readScheduleForm();
        this._schedule = { ...this._schedule, ...schedule };
        this._settingsDraft = settings;
        this._render();
      });
    }
  }

  // The ordered run: while it runs, and once it ended (until hidden).
  _renderProgress() {
    const p = this._progress;
    if (!p) return "";
    const ended = !p.running && ["done", "cancelled", "stopped"].includes(p.phase);
    if (!p.running && !ended) return "";
    if (ended && this._progressHidden) return "";
    const done = (p.completed || []).length;
    const failed = (p.failed || []).length;
    const noun = p.kind === "update" ? "update" : "restart";
    const endWord = p.phase === "cancelled" ? "Cancelled" : p.phase === "stopped" ? "Stopped" : "Finished";
    const title = p.running
      ? this._progressLabel() || `Ordered ${noun} in progress…`
      : p.phase === "stopped"
      ? `Stopped: ${p.stopped_reason || "a device didn't come back online"}`
      : `${endWord}: ${done} requested` + (failed ? `, ${failed} failed` : "");
    const when = p.running
      ? p.started_at ? `Started ${this._formatWhen(p.started_at)}` : ""
      : p.finished_at ? `${endWord} ${this._formatWhen(p.finished_at)}` : "";
    const pct = p.total ? Math.min(100, Math.round((100 * (p.index || 0)) / (p.total || 1))) : p.running ? 5 : 100;
    return `<div class="progress-card ${p.phase === "cancelled" || p.phase === "stopped" ? p.phase : ""}">
        <div class="progress-head">
          <div class="progress-title">${this._escape(title)}</div>
          ${ended ? `<button class="link" id="progress-hide">Hide</button>` : ""}
        </div>
        <div class="progress-bar"><div class="progress-fill" style="width:${pct}%"></div></div>
        ${p.running ? `<div class="progress-actions"><button class="role-btn" id="cancel-restart">Cancel after current</button></div>` : ""}
        <div class="progress-meta">
          ${p.total ? `${p.index || 0} / ${p.total}` : ""}${when ? ` · ${this._escape(when)}` : ""}
          ${done ? ` · done: ${(p.completed || []).map((c) => this._escape(c.name || c)).join(", ")}` : ""}
          ${failed ? ` · failed: ${(p.failed || []).map((c) => this._escape(c.name || c)).join(", ")}` : ""}
        </div>
      </div>`;
  }

  _renderHistory() {
    const rows = (this._history || []).slice(0, 8).map(
      (h) => `<div class="hist-row"><span>${this._escape(this._formatWhen(h.at))}</span><span>${
        (h.kind === "update" ? "update · " : "") + (h.role_filter ? this._escape(h.role_filter) : "all")
      }</span><span>${h.restarted || 0} ok${h.failed ? ` / ${h.failed} fail` : ""}${h.skipped ? ` / ${h.skipped} skipped` : ""}${
        h.status === "cancelled" ? " · cancelled" : h.status === "stopped" ? " · stopped" : ""
      }</span></div>`
    ).join("");
    return `<div class="schedule-card"><div class="schedule-title">Recent ordered runs</div>${
      rows ? `<div class="hist">${rows}</div>` : `<div class="muted">No ordered runs yet.</div>`
    }</div>`;
  }

  _renderDevicesTab(devices, { onlineCount, total, offline, restartable, g, s, a, delayDev, delayRole }) {
    return `
      <div class="toolbar">
        <input type="search" placeholder="Filter by name, model, IP, role or site…" value="${this._escape(this._filter)}" id="filter" />
        <select id="sort">
          <option value="role" ${this._sort === "role" ? "selected" : ""}>Sort by role</option>
          <option value="status" ${this._sort === "status" ? "selected" : ""}>Sort by status</option>
          <option value="name" ${this._sort === "name" ? "selected" : ""}>Sort by name</option>
          <option value="model" ${this._sort === "model" ? "selected" : ""}>Sort by model</option>
          <option value="site" ${this._sort === "site" ? "selected" : ""}>Sort by site</option>
        </select>
        <button class="toggle ${this._offlineOnly ? "active" : ""}" id="offline-only">Offline only${offline ? ` (${offline})` : ""}</button>
        <button class="toggle ${this._updateOnly ? "active" : ""}" id="update-only">Updates</button>
        <button class="toggle ${this._compact ? "active" : ""}" id="compact">Compact</button>
        <button class="refresh" id="refresh">Refresh</button>
        <button class="role-btn" id="export-csv">Export CSV</button>
      </div>
      ${
        this._siteList().length
          ? `<div class="site-chips">
              <button class="chip ${!this._siteFilter ? "active" : ""}" data-site="">All sites</button>
              ${this._siteList()
                .map(
                  (s) =>
                    `<button class="chip ${this._siteFilter === s ? "active" : ""}" data-site="${this._escape(s)}">${this._escape(s)}</button>`
                )
                .join("")}
            </div>`
          : ""
      }

      <div class="role-bar">
        <button class="restart-all" id="restart-all" ${this._restartAllRunning || restartable === 0 ? "disabled" : ""}>
          ${this._restartAllRunning ? "Running…" : `Restart all (${restartable})`}
        </button>
        <button class="role-btn" data-role="gateway" ${this._restartAllRunning || g === 0 ? "disabled" : ""}>Gateways (${g})</button>
        <button class="role-btn" data-role="switch" ${this._restartAllRunning || s === 0 ? "disabled" : ""}>Switches (${s})</button>
        <button class="role-btn" data-role="ap" ${this._restartAllRunning || a === 0 ? "disabled" : ""}>Access points (${a})</button>
        <button class="role-btn" id="update-all" ${this._restartAllRunning || this._updatable() === 0 ? "disabled" : ""}>Update all (${this._updatable()})</button>
        <button class="role-btn" id="dry-run">Dry-run</button>
      </div>

      
      <div class="order-hint">${(this._settings && this._settings.restart_order && this._settings.restart_order.length) ? "Custom restart order active." : "Default sequence: Gateway → Switch → Access Point."} ${delayDev}s between devices, ${delayRole}s when role changes.</div>

      ${
        this._loading
          ? `<div class="loading">Loading UniFi devices…</div>`
          : this._error
          ? `<div class="error">${this._escape(this._error)}</div>`
          : devices.length === 0
          ? `<div class="empty">${
              total === 0
                ? `No UniFi Network devices found.<br>Make sure the official UniFi Network integration is set up.${
                    this._debug
                      ? `<br><br><span class="muted">Debug: UniFi entries=${this._debug.unifi_entry_count}, linked devices=${this._debug.unifi_linked_devices}, shown=${this._debug.shown}</span>`
                      : ""
                  }`
                : this._offlineOnly
                ? "No offline devices."
                : "No devices match the current filter."
            }</div>`
          : `<div class="grid ${this._compact ? "compact" : ""}">${devices
              .map(
                (d) => `
            <div class="card ${this._progress && this._progress.running && this._progress.current_device_id === d.device_id ? "restarting" : ""}">
              <div class="card-header">
                <div>
                  <div class="name">${this._escape(d.name)}</div>
                  <div class="model">${this._escape(d.model || "—")}${d.site ? ` · ${this._escape(d.site)}` : ""}</div>
                </div>
                <div class="badges">
                  ${this._statusBadge(d)}
                  ${this._roleBadge(d)}
                  ${d.update_available ? '<span class="badge update">Update</span>' : ""}
                </div>
              </div>
              <dl class="meta">
                <dt>IP</dt><dd>${this._escape(d.ip || "—")}</dd>
                <dt>Firmware</dt><dd>${this._escape(d.sw_version || "—")}</dd>
                <dt>Uptime</dt><dd>${this._escape(this._formatUptime(d.uptime))}</dd>
                ${d.clients != null ? `<dt>Clients</dt><dd>${d.clients}</dd>` : ""}
                ${d.last_restarted ? `<dt>Last restart</dt><dd>${this._escape(this._formatWhen(d.last_restarted))}</dd>` : ""}
              </dl>
              <div class="actions">
                <button class="restart" data-id="${this._escape(d.device_id)}" ${
                  !d.can_restart || this._restarting.has(d.device_id) || (this._excludedSet && this._excludedSet.has(d.device_id)) ? "disabled" : ""
                }>${
                  this._restarting.has(d.device_id)
                    ? "Restarting…"
                    : this._excludedSet && this._excludedSet.has(d.device_id)
                    ? "Excluded"
                    : d.can_restart
                    ? "Restart"
                    : "No restart"
                }</button>
                <button class="toggle ${this._excludedSet && this._excludedSet.has(d.device_id) ? "active" : ""}" data-exclude="${this._escape(d.device_id)}" title="Exclude from Restart all">Excl.</button>
                <a class="device-link" href="/config/devices/device/${d.device_id}" target="_top">Device →</a>
                ${d.configuration_url ? `<a class="device-link" href="${this._escape(d.configuration_url)}" target="_blank" rel="noopener">UniFi →</a>` : ""}
              </div>
              <div class="card-extra">
                <label class="delay-label">Extra delay
                  <input type="number" min="0" max="600" class="delay-input" data-delay-id="${this._escape(d.device_id)}" value="${
                    (this._settings && this._settings.device_delays && this._settings.device_delays[d.device_id]) || 0
                  }" />s
                </label>
                ${d.can_hard_restart ? `<span class="badge update">Hard available</span>` : ""}
                ${d.update_available && d.update_entity_id ? `<button class="role-btn" data-update="${this._escape(d.device_id)}">Install update</button>` : ""}
              </div>
              ${
                (d.poe_ports || []).length
                  ? `<details class="poe">
                      <summary>PoE ports (${d.poe_ports.length})</summary>
                      <div class="poe-list">${d.poe_ports
                        .map(
                          (port) => `<div class="poe-row"><span>${this._escape(port.name)}</span><button class="role-btn small" data-poe-device="${this._escape(d.device_id)}" data-poe-entity="${this._escape(port.entity_id)}" data-poe-name="${this._escape(port.name)}">Power cycle</button></div>`
                        )
                        .join("")}</div>
                    </details>`
                  : ""
              }
            </div>`
              )
              .join("")}</div>`
      }
    `;
  }

  // The schedule card's fields as the schedule and settings to save.
  _readScheduleForm() {
    const el = (id) => this.shadowRoot.getElementById(id);
    const schedule = {};
    if (el("sched-freq")) schedule.frequency = el("sched-freq").value;
    if (el("sched-weekday")) schedule.weekday = Number(el("sched-weekday").value);
    if (el("sched-dom")) schedule.day_of_month = Number(el("sched-dom").value);
    if (el("sched-month")) schedule.month = Number(el("sched-month").value);
    if (el("sched-hour")) schedule.hour = Number(el("sched-hour").value);
    if (el("sched-minute")) schedule.minute = Number(el("sched-minute").value);
    schedule.enabled = schedule.frequency !== "off";
    const settings = {};
    if (el("set-delay-dev")) settings.delay_between_devices = Number(el("set-delay-dev").value);
    if (el("set-delay-role")) settings.delay_between_roles = Number(el("set-delay-role").value);
    if (el("set-gw-notify")) settings.gateway_offline_notify = el("set-gw-notify").value === "true";
    if (el("set-skip-offline")) settings.skip_offline = el("set-skip-offline").value === "true";
    if (el("set-restart-mode")) settings.restart_mode = el("set-restart-mode").value;
    if (el("set-hide-virtual")) settings.hide_virtual = el("set-hide-virtual").value === "true";
    if (el("set-wait-online")) settings.wait_for_online = el("set-wait-online").value === "true";
    if (el("set-online-timeout")) {
      settings.online_timeout = Math.min(1800, Math.max(30, Number(el("set-online-timeout").value) || 300));
    }
    if (el("set-busy")) settings.skip_busy_clients = Math.min(1000, Math.max(0, Number(el("set-busy").value) || 0));
    if (el("set-notify-target")) settings.notify_target = el("set-notify-target").value;
    return { schedule, settings };
  }

  _escape(str) {
    if (str == null) return "";
    return String(str).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
  }
}

customElements.define("unifi-mgmt-panel", UnifiMgmtPanel);

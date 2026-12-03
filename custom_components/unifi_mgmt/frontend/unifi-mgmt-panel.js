/**
 * UniFi Mgmt sidebar panel.
 * Lists UniFi Network devices, ordered restart (gateway → switch → AP),
 * and weekly / monthly / yearly schedule.
 */
class UnifiMgmtPanel extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._devices = [];
    this._loading = true;
    this._error = null;
    this._restarting = new Set();
    this._restartAllRunning = false;
    this._filter = "";
    this._sort = "role"; // role | status | name | model
    this._schedule = null;
    this._scheduleSaving = false;
    this._scheduleMsg = null;
  }

  set hass(hass) {
    this._hass = hass;
    if (!this._loaded) {
      this._loaded = true;
      this._render();
      this._loadDevices();
      this._loadSchedule();
    }
  }

  connectedCallback() {
    if (this._hass && this._loaded) {
      this._loadDevices();
      this._loadSchedule();
    }
  }

  async _loadDevices() {
    if (!this._hass) return;
    this._loading = true;
    this._error = null;
    this._render();
    try {
      const result = await this._hass.connection.sendMessagePromise({
        type: "unifi_mgmt/panel/devices",
      });
      this._devices = result.devices || [];
      this._loading = false;
      this._render();
    } catch (err) {
      this._loading = false;
      this._error = err.message || String(err);
      this._render();
    }
  }

  async _loadSchedule() {
    if (!this._hass) return;
    try {
      const result = await this._hass.connection.sendMessagePromise({
        type: "unifi_mgmt/panel/schedule",
      });
      this._schedule = result.schedule || null;
      this._render();
    } catch (err) {
      // Schedule is optional; don't block the panel
      console.warn("UniFi Mgmt schedule load failed", err);
    }
  }

  async _restart(deviceId) {
    if (!this._hass || this._restarting.has(deviceId)) return;
    this._restarting.add(deviceId);
    this._render();
    try {
      await this._hass.connection.sendMessagePromise({
        type: "unifi_mgmt/panel/restart",
        device_id: deviceId,
      });
      setTimeout(() => this._loadDevices(), 1500);
    } catch (err) {
      this._error = err.message || String(err);
    } finally {
      this._restarting.delete(deviceId);
      this._render();
    }
  }

  async _restartAll() {
    if (!this._hass || this._restartAllRunning) return;
    const ok = window.confirm(
      "Restart all UniFi devices in order?\n\n" +
        "1. Gateways\n2. Switches\n3. Access points\n\n" +
        "There is a short pause between devices and between tiers. " +
        "Network connectivity will be interrupted briefly."
    );
    if (!ok) return;

    this._restartAllRunning = true;
    this._error = null;
    this._scheduleMsg = null;
    this._render();
    try {
      const result = await this._hass.connection.sendMessagePromise({
        type: "unifi_mgmt/panel/restart_all",
      });
      this._scheduleMsg =
        `Ordered restart finished: ${result.restarted || 0} requested` +
        (result.failed ? `, ${result.failed} failed` : "");
      setTimeout(() => this._loadDevices(), 2000);
      this._loadSchedule();
    } catch (err) {
      this._error = err.message || String(err);
    } finally {
      this._restartAllRunning = false;
      this._render();
    }
  }

  async _saveSchedule(partial) {
    if (!this._hass || this._scheduleSaving) return;
    this._scheduleSaving = true;
    this._scheduleMsg = null;
    this._render();
    try {
      const result = await this._hass.connection.sendMessagePromise({
        type: "unifi_mgmt/panel/schedule/set",
        ...partial,
      });
      this._schedule = result.schedule || this._schedule;
      this._scheduleMsg = "Schedule saved";
    } catch (err) {
      this._error = err.message || String(err);
    } finally {
      this._scheduleSaving = false;
      this._render();
    }
  }

  _filteredDevices() {
    let list = [...this._devices];
    const q = this._filter.trim().toLowerCase();
    if (q) {
      list = list.filter(
        (d) =>
          (d.name || "").toLowerCase().includes(q) ||
          (d.model || "").toLowerCase().includes(q) ||
          (d.ip || "").toLowerCase().includes(q) ||
          (d.role_label || "").toLowerCase().includes(q)
      );
    }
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
    } else {
      // role (server already sorts by role; keep online then name within)
      const rank = { gateway: 0, switch: 1, ap: 2, other: 3 };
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
    if (device.online === true) {
      return `<span class="badge online">Online</span>`;
    }
    if (device.online === false) {
      return `<span class="badge offline">Offline</span>`;
    }
    return `<span class="badge unknown">Unknown</span>`;
  }

  _roleBadge(device) {
    const role = device.role || "other";
    const label = device.role_label || role;
    return `<span class="badge role ${role}">${this._escape(label)}</span>`;
  }

  _formatUptime(val) {
    if (val == null || val === "" || val === "unknown" || val === "unavailable") {
      return "—";
    }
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
    // ISO timestamp from UniFi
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
    return (
      [
        "",
        "January",
        "February",
        "March",
        "April",
        "May",
        "June",
        "July",
        "August",
        "September",
        "October",
        "November",
        "December",
      ][n] || String(n)
    );
  }

  _restartableCount() {
    return this._devices.filter((d) => d.can_restart).length;
  }

  _renderSchedule() {
    const s = this._schedule;
    if (!s) {
      return `<div class="schedule-card"><div class="loading">Loading schedule…</div></div>`;
    }
    const freq = s.frequency || "off";
    const enabled = !!s.enabled && freq !== "off";

    return `
      <div class="schedule-card">
        <div class="schedule-header">
          <div>
            <div class="schedule-title">Ordered restart schedule</div>
            <div class="schedule-sub">
              Gateways first, then switches, then access points.
              Short pauses between devices and between tiers.
            </div>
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
            ? `<div class="schedule-row">
                 <label>Weekday</label>
                 <select id="sched-weekday">
                   ${[0, 1, 2, 3, 4, 5, 6]
                     .map(
                       (d) =>
                         `<option value="${d}" ${
                           Number(s.weekday) === d ? "selected" : ""
                         }>${this._weekdayName(d)}</option>`
                     )
                     .join("")}
                 </select>
               </div>`
            : ""
        }

        ${
          freq === "monthly" || freq === "yearly"
            ? `<div class="schedule-row">
                 <label>Day of month</label>
                 <select id="sched-dom">
                   ${Array.from({ length: 28 }, (_, i) => i + 1)
                     .map(
                       (d) =>
                         `<option value="${d}" ${
                           Number(s.day_of_month) === d ? "selected" : ""
                         }>${d}</option>`
                     )
                     .join("")}
                 </select>
               </div>`
            : ""
        }

        ${
          freq === "yearly"
            ? `<div class="schedule-row">
                 <label>Month</label>
                 <select id="sched-month">
                   ${Array.from({ length: 12 }, (_, i) => i + 1)
                     .map(
                       (m) =>
                         `<option value="${m}" ${
                           Number(s.month) === m ? "selected" : ""
                         }>${this._monthName(m)}</option>`
                     )
                     .join("")}
                 </select>
               </div>`
            : ""
        }

        ${
          freq !== "off"
            ? `<div class="schedule-row">
                 <label>Time (local)</label>
                 <div class="time-pair">
                   <select id="sched-hour">
                     ${Array.from({ length: 24 }, (_, i) => i)
                       .map(
                         (h) =>
                           `<option value="${h}" ${
                             Number(s.hour) === h ? "selected" : ""
                           }>${String(h).padStart(2, "0")}</option>`
                       )
                       .join("")}
                   </select>
                   <span>:</span>
                   <select id="sched-minute">
                     ${[0, 15, 30, 45]
                       .concat(
                         Number(s.minute) % 15 !== 0 ? [Number(s.minute)] : []
                       )
                       .sort((a, b) => a - b)
                       .map(
                         (m) =>
                           `<option value="${m}" ${
                             Number(s.minute) === m ? "selected" : ""
                           }>${String(m).padStart(2, "0")}</option>`
                       )
                       .join("")}
                   </select>
                 </div>
               </div>`
            : ""
        }

        <div class="schedule-meta">
          <div><span class="muted">Status</span> ${
            enabled ? `<span class="badge online">Scheduled</span>` : `<span class="badge unknown">Off</span>`
          }</div>
          <div><span class="muted">Next</span> ${this._escape(
            this._formatWhen(s.next_run)
          )}</div>
          <div><span class="muted">Last run</span> ${this._escape(
            this._formatWhen(s.last_run)
          )}</div>
        </div>

        <div class="schedule-actions">
          <button class="primary" id="sched-save" ${
            this._scheduleSaving ? "disabled" : ""
          }>
            ${this._scheduleSaving ? "Saving…" : "Save schedule"}
          </button>
          ${
            this._scheduleMsg
              ? `<span class="schedule-msg">${this._escape(this._scheduleMsg)}</span>`
              : ""
          }
        </div>
      </div>
    `;
  }

  _render() {
    const devices = this._filteredDevices();
    const onlineCount = this._devices.filter((d) => d.online === true).length;
    const total = this._devices.length;
    const restartable = this._restartableCount();

    this.shadowRoot.innerHTML = `
      <style>
        :host {
          display: block;
          padding: 16px;
          font-family: var(--paper-font-body1_-_font-family, Roboto, Noto, sans-serif);
          color: var(--primary-text-color);
          background: var(--primary-background-color);
          min-height: 100%;
          box-sizing: border-box;
        }
        .header {
          display: flex;
          flex-wrap: wrap;
          align-items: center;
          gap: 12px;
          margin-bottom: 16px;
        }
        h1 {
          margin: 0;
          font-size: 1.5rem;
          font-weight: 500;
        }
        .stats {
          color: var(--secondary-text-color);
          font-size: 0.9rem;
        }
        .toolbar {
          display: flex;
          flex-wrap: wrap;
          gap: 8px;
          margin-bottom: 16px;
          align-items: center;
        }
        input[type="search"] {
          flex: 1;
          min-width: 180px;
          padding: 8px 12px;
          border: 1px solid var(--divider-color);
          border-radius: 8px;
          background: var(--card-background-color);
          color: var(--primary-text-color);
          font-size: 0.95rem;
        }
        select {
          padding: 8px 12px;
          border: 1px solid var(--divider-color);
          border-radius: 8px;
          background: var(--card-background-color);
          color: var(--primary-text-color);
        }
        button.refresh, button.primary {
          padding: 8px 14px;
          border: none;
          border-radius: 8px;
          background: var(--primary-color);
          color: var(--text-primary-color, #fff);
          cursor: pointer;
          font-weight: 500;
        }
        button.refresh:hover, button.primary:hover { filter: brightness(1.1); }
        button.restart-all {
          padding: 8px 14px;
          border: 1px solid var(--primary-color);
          border-radius: 8px;
          background: transparent;
          color: var(--primary-color);
          cursor: pointer;
          font-weight: 500;
        }
        button.restart-all:hover:not(:disabled) {
          background: var(--primary-color);
          color: var(--text-primary-color, #fff);
        }
        button.restart-all:disabled {
          opacity: 0.5;
          cursor: not-allowed;
        }
        .grid {
          display: grid;
          grid-template-columns: repeat(auto-fill, minmax(300px, 1fr));
          gap: 12px;
        }
        .card {
          background: var(--card-background-color);
          border-radius: 12px;
          padding: 16px;
          box-shadow: var(--ha-card-box-shadow, 0 2px 4px rgba(0,0,0,0.1));
          border: 1px solid var(--divider-color);
          display: flex;
          flex-direction: column;
          gap: 10px;
        }
        .card-header {
          display: flex;
          justify-content: space-between;
          align-items: flex-start;
          gap: 8px;
        }
        .name {
          font-weight: 600;
          font-size: 1.05rem;
          word-break: break-word;
        }
        .model {
          color: var(--secondary-text-color);
          font-size: 0.85rem;
        }
        .badges {
          display: flex;
          flex-direction: column;
          align-items: flex-end;
          gap: 4px;
        }
        .badge {
          font-size: 0.75rem;
          padding: 2px 8px;
          border-radius: 999px;
          font-weight: 500;
          white-space: nowrap;
        }
        .badge.online {
          background: rgba(48, 209, 88, 0.2);
          color: #30d158;
        }
        .badge.offline {
          background: rgba(255, 69, 58, 0.2);
          color: #ff453a;
        }
        .badge.unknown {
          background: rgba(142, 142, 147, 0.2);
          color: var(--secondary-text-color);
        }
        .badge.role {
          background: rgba(10, 132, 255, 0.15);
          color: var(--primary-color, #0a84ff);
        }
        .badge.role.gateway {
          background: rgba(255, 159, 10, 0.2);
          color: #ff9f0a;
        }
        .badge.role.switch {
          background: rgba(94, 92, 230, 0.2);
          color: #5e5ce6;
        }
        .badge.role.ap {
          background: rgba(10, 132, 255, 0.2);
          color: #0a84ff;
        }
        .badge.update {
          background: rgba(255, 159, 10, 0.25);
          color: #ff9f0a;
        }
        .meta {
          display: grid;
          grid-template-columns: auto 1fr;
          gap: 4px 12px;
          font-size: 0.85rem;
        }
        .meta dt { color: var(--secondary-text-color); }
        .meta dd { margin: 0; }
        .actions {
          margin-top: auto;
          display: flex;
          gap: 8px;
        }
        button.restart {
          flex: 1;
          padding: 8px 12px;
          border: 1px solid var(--divider-color);
          border-radius: 8px;
          background: transparent;
          color: var(--primary-text-color);
          cursor: pointer;
          font-weight: 500;
        }
        button.restart:hover:not(:disabled) {
          background: var(--primary-color);
          color: var(--text-primary-color, #fff);
          border-color: var(--primary-color);
        }
        button.restart:disabled {
          opacity: 0.5;
          cursor: not-allowed;
        }
        .empty, .error, .loading {
          text-align: center;
          padding: 48px 16px;
          color: var(--secondary-text-color);
        }
        .error { color: var(--error-color, #ff453a); }
        a.device-link {
          color: var(--primary-color);
          text-decoration: none;
          font-size: 0.85rem;
        }
        a.device-link:hover { text-decoration: underline; }

        .schedule-card {
          background: var(--card-background-color);
          border-radius: 12px;
          padding: 16px;
          border: 1px solid var(--divider-color);
          margin-bottom: 16px;
          display: flex;
          flex-direction: column;
          gap: 12px;
        }
        .schedule-title {
          font-weight: 600;
          font-size: 1.05rem;
        }
        .schedule-sub {
          color: var(--secondary-text-color);
          font-size: 0.85rem;
          margin-top: 2px;
        }
        .schedule-row {
          display: flex;
          flex-wrap: wrap;
          align-items: center;
          gap: 8px 16px;
        }
        .schedule-row label {
          min-width: 110px;
          color: var(--secondary-text-color);
          font-size: 0.9rem;
        }
        .time-pair {
          display: flex;
          align-items: center;
          gap: 4px;
        }
        .schedule-meta {
          display: flex;
          flex-wrap: wrap;
          gap: 12px 20px;
          font-size: 0.85rem;
        }
        .schedule-meta .muted {
          color: var(--secondary-text-color);
          margin-right: 6px;
        }
        .schedule-actions {
          display: flex;
          flex-wrap: wrap;
          align-items: center;
          gap: 12px;
        }
        .schedule-msg {
          font-size: 0.85rem;
          color: var(--secondary-text-color);
        }
        .order-hint {
          font-size: 0.8rem;
          color: var(--secondary-text-color);
          margin-bottom: 12px;
        }
      </style>

      <div class="header">
        <h1>UniFi Mgmt</h1>
        <span class="stats">${onlineCount} online · ${total} devices</span>
      </div>

      ${this._renderSchedule()}

      <div class="toolbar">
        <input type="search" placeholder="Filter by name, model, IP or role…" value="${this._escape(
          this._filter
        )}" id="filter" />
        <select id="sort">
          <option value="role" ${this._sort === "role" ? "selected" : ""}>Sort by role</option>
          <option value="status" ${this._sort === "status" ? "selected" : ""}>Sort by status</option>
          <option value="name" ${this._sort === "name" ? "selected" : ""}>Sort by name</option>
          <option value="model" ${this._sort === "model" ? "selected" : ""}>Sort by model</option>
        </select>
        <button class="refresh" id="refresh">Refresh</button>
        <button class="restart-all" id="restart-all"
          ${this._restartAllRunning || restartable === 0 ? "disabled" : ""}>
          ${
            this._restartAllRunning
              ? "Restarting all…"
              : `Restart all (${restartable})`
          }
        </button>
      </div>

      <div class="order-hint">
        Ordered restart sequence: Gateway → Switch → Access Point.
        ~${5}s between devices, ~${30}s between tiers.
      </div>

      ${
        this._loading
          ? `<div class="loading">Loading UniFi devices…</div>`
          : this._error
          ? `<div class="error">${this._escape(this._error)}</div>`
          : devices.length === 0
          ? `<div class="empty">
               ${
                 total === 0
                   ? "No UniFi Network devices found.<br>Make sure the official UniFi Network integration is set up and tracking network devices."
                   : "No devices match the current filter."
               }
             </div>`
          : `<div class="grid">
               ${devices
                 .map(
                   (d) => `
                 <div class="card">
                   <div class="card-header">
                     <div>
                       <div class="name">${this._escape(d.name)}</div>
                       <div class="model">${this._escape(d.model || "—")}</div>
                     </div>
                     <div class="badges">
                       ${this._statusBadge(d)}
                       ${this._roleBadge(d)}
                       ${d.update_available ? '<span class="badge update">Update</span>' : ''}
                     </div>
                   </div>
                   <dl class="meta">
                     <dt>IP</dt><dd>${this._escape(d.ip || "—")}</dd>
                     <dt>Firmware</dt><dd>${this._escape(d.sw_version || "—")}</dd>
                     <dt>Uptime</dt><dd>${this._escape(
                       this._formatUptime(d.uptime)
                     )}</dd>
                     ${
                       d.clients != null
                         ? `<dt>Clients</dt><dd>${d.clients}</dd>`
                         : ""
                     }
                   </dl>
                   <div class="actions">
                     <button class="restart"
                       data-id="${this._escape(d.device_id)}"
                       ${
                         !d.can_restart || this._restarting.has(d.device_id)
                           ? "disabled"
                           : ""
                       }>
                       ${
                         this._restarting.has(d.device_id)
                           ? "Restarting…"
                           : d.can_restart
                           ? "Restart"
                           : "No restart"
                       }
                     </button>
                     <a class="device-link" href="/config/devices/device/${
                       d.device_id
                     }" target="_top">
                       Device →
                     </a>
                   </div>
                 </div>`
                 )
                 .join("")}
             </div>`
      }
    `;

    // Wire events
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
    const sortEl = this.shadowRoot.getElementById("sort");
    if (sortEl) {
      sortEl.addEventListener("change", (e) => {
        this._sort = e.target.value;
        this._render();
      });
    }
    const refreshEl = this.shadowRoot.getElementById("refresh");
    if (refreshEl) {
      refreshEl.addEventListener("click", () => this._loadDevices());
    }
    const restartAllEl = this.shadowRoot.getElementById("restart-all");
    if (restartAllEl) {
      restartAllEl.addEventListener("click", () => this._restartAll());
    }
    this.shadowRoot.querySelectorAll("button.restart[data-id]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const id = btn.getAttribute("data-id");
        if (id) this._restart(id);
      });
    });

    // Schedule controls
    const saveBtn = this.shadowRoot.getElementById("sched-save");
    if (saveBtn) {
      saveBtn.addEventListener("click", () => {
        const payload = {};
        const freqEl = this.shadowRoot.getElementById("sched-freq");
        if (freqEl) payload.frequency = freqEl.value;
        const wd = this.shadowRoot.getElementById("sched-weekday");
        if (wd) payload.weekday = Number(wd.value);
        const dom = this.shadowRoot.getElementById("sched-dom");
        if (dom) payload.day_of_month = Number(dom.value);
        const mon = this.shadowRoot.getElementById("sched-month");
        if (mon) payload.month = Number(mon.value);
        const hour = this.shadowRoot.getElementById("sched-hour");
        if (hour) payload.hour = Number(hour.value);
        const minute = this.shadowRoot.getElementById("sched-minute");
        if (minute) payload.minute = Number(minute.value);
        if (payload.frequency === "off") {
          payload.enabled = false;
        } else {
          payload.enabled = true;
        }
        this._saveSchedule(payload);
      });
    }
    // Live frequency change just re-renders local form state
    const freqEl = this.shadowRoot.getElementById("sched-freq");
    if (freqEl && this._schedule) {
      freqEl.addEventListener("change", (e) => {
        this._schedule = { ...this._schedule, frequency: e.target.value };
        this._render();
      });
    }
  }

  _escape(str) {
    if (str == null) return "";
    return String(str)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }
}

customElements.define("unifi-mgmt-panel", UnifiMgmtPanel);

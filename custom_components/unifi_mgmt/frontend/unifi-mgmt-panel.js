/**
 * UniFi Mgmt sidebar panel.
 * Lists UniFi Network devices and allows manual restart.
 */
class UnifiMgmtPanel extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._devices = [];
    this._loading = true;
    this._error = null;
    this._restarting = new Set();
    this._filter = "";
    this._sort = "status"; // status | name | model
  }

  set hass(hass) {
    this._hass = hass;
    if (!this._loaded) {
      this._loaded = true;
      this._render();
      this._loadDevices();
    }
  }

  connectedCallback() {
    // Refresh when the panel becomes visible again
    if (this._hass && this._loaded) {
      this._loadDevices();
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

  async _restart(deviceId) {
    if (!this._hass || this._restarting.has(deviceId)) return;
    this._restarting.add(deviceId);
    this._render();
    try {
      await this._hass.connection.sendMessagePromise({
        type: "unifi_mgmt/panel/restart",
        device_id: deviceId,
      });
      // Brief success flash then refresh
      setTimeout(() => this._loadDevices(), 1500);
    } catch (err) {
      this._error = err.message || String(err);
    } finally {
      this._restarting.delete(deviceId);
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
          (d.ip || "").toLowerCase().includes(q)
      );
    }
    if (this._sort === "name") {
      list.sort((a, b) => (a.name || "").localeCompare(b.name || ""));
    } else if (this._sort === "model") {
      list.sort((a, b) => (a.model || "").localeCompare(b.model || ""));
    } else {
      // status: online first
      list.sort((a, b) => {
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

  _formatUptime(val) {
    if (val == null || val === "" || val === "unknown" || val === "unavailable") {
      return "—";
    }
    // If it looks like a timestamp, show relative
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
    return String(val);
  }

  _render() {
    const devices = this._filteredDevices();
    const onlineCount = this._devices.filter((d) => d.online === true).length;
    const total = this._devices.length;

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
          margin-bottom: 20px;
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
        button.refresh {
          padding: 8px 14px;
          border: none;
          border-radius: 8px;
          background: var(--primary-color);
          color: var(--text-primary-color, #fff);
          cursor: pointer;
          font-weight: 500;
        }
        button.refresh:hover { filter: brightness(1.1); }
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
      </style>

      <div class="header">
        <h1>UniFi Mgmt</h1>
        <span class="stats">${onlineCount} online · ${total} devices</span>
      </div>

      <div class="toolbar">
        <input type="search" placeholder="Filter by name, model or IP…" value="${this._escape(this._filter)}" id="filter" />
        <select id="sort">
          <option value="status" ${this._sort === "status" ? "selected" : ""}>Sort by status</option>
          <option value="name" ${this._sort === "name" ? "selected" : ""}>Sort by name</option>
          <option value="model" ${this._sort === "model" ? "selected" : ""}>Sort by model</option>
        </select>
        <button class="refresh" id="refresh">Refresh</button>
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
                     ${this._statusBadge(d)}
                   </div>
                   <dl class="meta">
                     <dt>IP</dt><dd>${this._escape(d.ip || "—")}</dd>
                     <dt>Firmware</dt><dd>${this._escape(d.sw_version || "—")}</dd>
                     <dt>Uptime</dt><dd>${this._escape(this._formatUptime(d.uptime))}</dd>
                     ${
                       d.clients != null
                         ? `<dt>Clients</dt><dd>${d.clients}</dd>`
                         : ""
                     }
                   </dl>
                   <div class="actions">
                     <button class="restart"
                       data-id="${this._escape(d.device_id)}"
                       ${!d.can_restart || this._restarting.has(d.device_id) ? "disabled" : ""}>
                       ${
                         this._restarting.has(d.device_id)
                           ? "Restarting…"
                           : d.can_restart
                           ? "Restart"
                           : "No restart"
                       }
                     </button>
                     <a class="device-link" href="/config/devices/device/${d.device_id}" target="_top">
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
        // Keep focus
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
    this.shadowRoot.querySelectorAll("button.restart[data-id]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const id = btn.getAttribute("data-id");
        if (id) this._restart(id);
      });
    });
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

/* Dashboard card for the Plex Wake-on-LAN integration. No build step, no dependencies. */

const DOMAIN = "plex_wol";
const CONFIRM_MS = 5000;
const SIGN_SECONDS = 3600;
const FALLBACK_ICON = {
  movie: "mdi:movie-open",
  episode: "mdi:television-classic",
  track: "mdi:music",
};

const STATUS = {
  off: { label: "Off", tone: "idle" },
  waking: { label: "Waking up…", tone: "busy" },
  on: { label: "On", tone: "on" },
  plex_unavailable: { label: "On, Plex not responding", tone: "warn" },
  shutting_down: { label: "Shutting down…", tone: "busy" },
  updating: { label: "Updating Plex…", tone: "busy" },
};
const UNKNOWN = { label: "Unavailable", tone: "warn" };

const TEMPLATE = `
  <style>
    ha-card { padding: 16px; box-sizing: border-box; height: 100%; }
    .row { display: flex; align-items: center; gap: 12px; }
    .badge {
      flex: none; position: relative; display: grid; place-items: center;
      width: 48px; height: 48px; border-radius: 12px; background: #1f1f1f;
      box-shadow: inset 0 0 0 1px rgba(255, 255, 255, 0.08);
    }
    .badge ha-icon {
      --mdc-icon-size: 34px; color: #e5a00d; transition: filter 0.3s, opacity 0.3s;
    }
    ha-card[data-tone="idle"] .badge ha-icon { filter: grayscale(1); opacity: 0.45; }
    .badge::after {
      content: ""; position: absolute; right: -3px; bottom: -3px; width: 14px;
      height: 14px; border-radius: 50%; background: var(--tone);
      box-shadow: 0 0 0 3px var(--ha-card-background, var(--card-background-color, #fff));
    }
    ha-card { --tone: var(--state-inactive-color, #7a7a7a); }
    ha-card[data-tone="on"] { --tone: var(--success-color, #2e8b57); }
    ha-card[data-tone="busy"] { --tone: var(--info-color, #0b78c2); }
    ha-card[data-tone="warn"] { --tone: var(--warning-color, #b86e00); }
    ha-card[data-tone="busy"] .badge::after { animation: pulse 1.4s ease-in-out infinite; }
    @keyframes pulse { 50% { opacity: 0.35; } }
    @media (prefers-reduced-motion: reduce) { .badge::after { animation: none !important; } }
    .info {
      flex: 1; min-width: 0; text-align: start; cursor: pointer; padding: 0;
      background: none; border: 0; color: inherit; font: inherit; border-radius: 6px;
    }
    .name, .status { display: block; }
    .name {
      overflow: hidden; text-overflow: ellipsis; white-space: nowrap; font-size: 16px; font-weight: 500; color: var(--primary-text-color); }
    .status, .facts { font-size: 14px; color: var(--secondary-text-color); }
    .facts { margin-top: 12px; overflow-wrap: anywhere; }
    .playing { display: grid; gap: 12px; margin-top: 12px; }
    .session { display: flex; align-items: center; gap: 12px; min-width: 0; }
    .art {
      flex: none; position: relative; width: 48px; height: 72px; border-radius: 6px;
      overflow: hidden; display: grid; place-items: center;
      background: var(--secondary-background-color, rgba(127, 127, 127, 0.18));
      color: var(--secondary-text-color);
    }
    .art.square { height: 48px; }
    .art img {
      position: absolute; inset: 0; width: 100%; height: 100%; object-fit: cover;
      opacity: 0; transition: opacity 0.2s;
    }
    .art img.loaded { opacity: 1; }
    .art .state {
      position: absolute; left: 3px; bottom: 3px; width: 20px; height: 20px;
      border-radius: 50%; display: grid; place-items: center;
      background: rgba(0, 0, 0, 0.66); color: #fff; --mdc-icon-size: 14px;
    }
    .art .fallback { --mdc-icon-size: 24px; }
    .session .text { flex: 1; min-width: 0; }
    .session .title, .session .where {
      display: block; overflow: hidden; text-overflow: ellipsis; white-space: nowrap;
    }
    .session .title { font-size: 14px; color: var(--primary-text-color); }
    .session .where { font-size: 13px; color: var(--secondary-text-color); }
    .session .bar {
      height: 3px; margin-top: 4px; border-radius: 2px; overflow: hidden;
      background: var(--divider-color, #999);
    }
    .session .bar span { display: block; height: 100%; background: var(--tone); }
    .action {
      flex: none; display: inline-flex; align-items: center; gap: 6px; min-height: 44px;
      padding: 0 16px; border-radius: 22px; cursor: pointer; font: inherit; font-size: 14px;
      font-weight: 500; color: var(--primary-text-color); background: transparent;
      border: 1px solid var(--divider-color, #999);
    }
    .action:hover { background: rgba(127, 127, 127, 0.14); }
    .action:disabled { opacity: 0.5; cursor: default; background: transparent; }
    .action.confirm { color: var(--error-color, #c62828); border-color: currentColor; }
    button:focus-visible { outline: 2px solid var(--primary-color, #0b78c2); outline-offset: 2px; }
    .update {
      margin-top: 12px; padding-top: 12px; justify-content: space-between;
      border-top: 1px solid var(--divider-color, #999); font-size: 14px;
      color: var(--primary-text-color);
    }
    .update span { min-width: 0; overflow-wrap: anywhere; }
    [hidden] { display: none !important; }
  </style>
  <ha-card>
    <div class="row">
      <div class="badge"><ha-icon icon="mdi:plex"></ha-icon></div>
      <button class="info" type="button">
        <span class="name"></span><span class="status" role="status"></span>
      </button>
      <button class="action power" type="button"></button>
    </div>
    <div class="facts"></div>
    <div class="playing"></div>
    <div class="row update">
      <span></span><button class="action install" type="button">Update</button>
    </div>
  </ha-card>`;

/* "1.43.2.10687-563d026ea" -> "1.43.2.10687" */
const shortVersion = (version) => String(version).split("-")[0];
const known = (state) => state && !["unknown", "unavailable"].includes(state.state);

class PlexWolCard extends HTMLElement {
  static getStubConfig(hass) {
    const found = Object.values(hass.entities).find((item) => item.platform === DOMAIN);
    return { device: found?.device_id ?? "" };
  }

  static getConfigForm() {
    return {
      schema: [
        {
          name: "device",
          required: true,
          selector: { device: { integration: DOMAIN } },
        },
        { name: "name", selector: { text: {} } },
        { name: "confirm_shutdown", default: true, selector: { boolean: {} } },
        { name: "show_playing", default: true, selector: { boolean: {} } },
      ],
      computeLabel: (field) =>
        ({
          device: "Plex server",
          name: "Name (optional)",
          confirm_shutdown: "Ask before shutting down",
          show_playing: "Show what is playing",
        })[field.name],
    };
  }

  setConfig(config) {
    if (config.device !== undefined && typeof config.device !== "string") {
      throw new Error("device must be the ID of a Plex Wake-on-LAN device");
    }
    this._config = { confirm_shutdown: true, show_playing: true, ...config };
    this._sessionsKey = undefined;
    this._disarm();
    if (this._hass) this._render();
  }

  set hass(hass) {
    this._hass = hass;
    this._render();
  }

  getCardSize() {
    return 2;
  }

  getGridOptions() {
    return { columns: 12, min_columns: 6, rows: "auto" };
  }

  disconnectedCallback() {
    this._disarm();
  }

  _build() {
    this.attachShadow({ mode: "open" }).innerHTML = TEMPLATE;
    const find = (selector) => this.shadowRoot.querySelector(selector);
    this._el = {
      card: find("ha-card"),
      info: find(".info"),
      name: find(".name"),
      status: find(".status"),
      power: find(".power"),
      facts: find(".facts"),
      playing: find(".playing"),
      update: find(".update"),
      updateText: find(".update span"),
      install: find(".install"),
    };
    this._el.power.addEventListener("click", () => this._togglePower());
    this._el.install.addEventListener("click", () =>
      this._call("update", "install", "plex_media_server"),
    );
    this._el.info.addEventListener("click", () => this._moreInfo("status"));
  }

  /* Looked up by role, so renaming entities does not break the card. */
  _entity(key) {
    const entry = Object.values(this._hass.entities).find(
      (item) =>
        item.platform === DOMAIN &&
        item.device_id === this._config.device &&
        item.translation_key === key,
    );
    return entry && this._hass.states[entry.entity_id];
  }

  _render() {
    if (!this._config) return;
    if (!this._el) this._build();
    const el = this._el;
    const device = this._hass.devices?.[this._config.device];
    const status = this._entity("status");
    const power = this._entity("power");
    const version = this._entity("version");
    const streams = this._entity("streams");
    const update = this._entity("plex_media_server");

    const view = STATUS[status?.state] ?? UNKNOWN;
    el.card.dataset.tone = view.tone;
    el.name.textContent =
      this._config.name || device?.name_by_user || device?.name || "Plex server";
    this._text(
      el.status,
      this._config.device ? view.label : "Choose a server in the card settings",
    );

    const isOn = power?.state === "on";
    if (!isOn) this._disarm();
    el.power.disabled =
      !known(power) || ["waking", "shutting_down", "updating"].includes(status?.state);
    el.power.classList.toggle("confirm", Boolean(this._armed));
    const canShutDown = isOn && status?.state !== "waking";
    const label = this._armed ? "Confirm" : canShutDown ? "Shut down" : "Wake";
    this._text(el.power, label);

    const facts = [];
    if (known(version)) facts.push(`Plex ${shortVersion(version.state)}`);
    if (known(streams)) {
      const count = Number(streams.state);
      facts.push(
        count === 0 ? "Nothing playing" : `${count} ${count === 1 ? "stream" : "streams"}`,
      );
    }
    el.facts.hidden = !facts.length;
    this._text(el.facts, facts.join(" · "));
    this._renderSessions(
      this._config.show_playing && known(streams) ? streams.attributes.sessions : [],
    );

    el.update.hidden = update?.state !== "on" || status?.state === "updating";
    if (!el.update.hidden) {
      this._text(
        el.updateText,
        `${shortVersion(update.attributes.latest_version)} is available`,
      );
      el.install.disabled = !["on", "off"].includes(status?.state);
    }
  }

  _renderSessions(sessions) {
    const list = Array.isArray(sessions) ? sessions : [];
    const key = JSON.stringify(list);
    if (key === this._sessionsKey) return;
    this._sessionsKey = key;
    const el = this._el.playing;
    el.hidden = !list.length;
    el.replaceChildren(
      ...list.map((session) => {
        const row = document.createElement("div");
        row.className = "session";
        const art = document.createElement("div");
        art.className = session.media_type === "track" ? "art square" : "art";
        const fallback = document.createElement("ha-icon");
        fallback.className = "fallback";
        fallback.setAttribute("icon", FALLBACK_ICON[session.media_type] ?? "mdi:play-box");
        art.append(fallback);
        if (session.image) {
          const img = document.createElement("img");
          img.alt = "";
          img.addEventListener("load", () => img.classList.add("loaded"));
          img.addEventListener("error", () => img.remove());
          art.append(img);
          this._signed(session.image).then((url) => {
            if (url) img.src = url;
            else img.remove();
          });
        }
        const icon = document.createElement("ha-icon");
        icon.className = "state";
        icon.setAttribute("icon", session.state === "paused" ? "mdi:pause" : "mdi:play");
        icon.setAttribute("aria-label", session.state === "paused" ? "Paused" : "Playing");
        art.append(icon);
        const text = document.createElement("div");
        text.className = "text";
        const title = document.createElement("span");
        title.className = "title";
        title.textContent = [session.title, session.detail].filter(Boolean).join(" · ");
        const where = document.createElement("span");
        where.className = "where";
        where.textContent = [session.device, session.user].filter(Boolean).join(" · ");
        text.append(title, where);
        if (typeof session.progress === "number") {
          const bar = document.createElement("div");
          bar.className = "bar";
          bar.setAttribute("role", "progressbar");
          bar.setAttribute("aria-valuenow", session.progress);
          bar.setAttribute("aria-valuemin", 0);
          bar.setAttribute("aria-valuemax", 100);
          const fill = document.createElement("span");
          fill.style.width = `${session.progress}%`;
          bar.append(fill);
          text.append(bar);
        }
        row.append(art, text);
        return row;
      }),
    );
  }

  /* Images need the user's sign-in, which an <img> cannot send, so sign the address. */
  _signed(path) {
    this._signatures ??= new Map();
    const cached = this._signatures.get(path);
    if (cached && cached.expires > Date.now()) return cached.url;
    const url = this._hass
      .callWS({ type: "auth/sign_path", path, expires: SIGN_SECONDS })
      .then((result) => result.path)
      .catch(() => null);
    this._signatures.set(path, { url, expires: Date.now() + (SIGN_SECONDS - 60) * 1000 });
    return url;
  }

  /* Only touch the page when something changed, or screen readers repeat it. */
  _text(element, text) {
    if (element.textContent !== text) element.textContent = text;
  }

  _togglePower() {
    if (this._entity("power")?.state !== "on") {
      this._call("switch", "turn_on", "power");
      return;
    }
    if (this._config.confirm_shutdown && !this._armed) {
      this._armed = setTimeout(() => {
        this._armed = undefined;
        this._render();
      }, CONFIRM_MS);
      this._render();
      return;
    }
    this._disarm();
    this._call("switch", "turn_off", "power");
    this._render();
  }

  _disarm() {
    clearTimeout(this._armed);
    this._armed = undefined;
  }

  /* Home Assistant itself shows a message when an action fails. */
  _call(domain, service, key) {
    const entity = this._entity(key);
    if (!entity) return;
    this._hass
      .callService(domain, service, {}, { entity_id: entity.entity_id })
      .catch(() => {});
  }

  _moreInfo(key) {
    const entity = this._entity(key);
    if (!entity) return;
    this.dispatchEvent(
      new CustomEvent("hass-more-info", {
        bubbles: true,
        composed: true,
        detail: { entityId: entity.entity_id },
      }),
    );
  }
}

if (!customElements.get("plex-wol-card")) {
  customElements.define("plex-wol-card", PlexWolCard);
  window.customCards = window.customCards || [];
  window.customCards.push({
    type: "plex-wol-card",
    name: "Plex Wake-on-LAN",
    description: "Wake, shut down and update your Plex server.",
    preview: true,
  });
}

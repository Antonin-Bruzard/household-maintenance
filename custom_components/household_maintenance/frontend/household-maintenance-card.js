// Household Maintenance — Lovelace summary card.
// Shows the first `limit` tasks of the computed order that need attention
// (overdue, due today, upcoming) with a "Fait" button and an optional actual
// duration. Management (create, edit, delete, filters, sort) stays in the panel.
// Plain Web Component, no build step and no network dependency.

const PANEL_PATH = "/household-maintenance";
const REFRESH_INTERVAL_MS = 5 * 60 * 1000;
const DEFAULT_LIMIT = 3;
const MAX_LIMIT = 20;
const ACTUAL_MINUTES = [1, 1440];
const ATTENTION = new Set(["overdue", "due_today", "upcoming"]);
const STATUS_LABELS = {
  overdue: "En retard",
  due_today: "Aujourd'hui",
  upcoming: "Bientôt",
};

function h(tag, props = {}, ...children) {
  const el = document.createElement(tag);
  for (const [key, value] of Object.entries(props)) {
    if (value === undefined || value === null || value === false) continue;
    if (key.startsWith("on") && typeof value === "function") el.addEventListener(key.slice(2), value);
    else if (key === "class") el.className = value;
    else if (key === "text") el.textContent = value;
    else if (key.includes("-") || !(key in el)) el.setAttribute(key, value === true ? "" : value);
    else el[key] = value;
  }
  for (const child of children.flat(Infinity)) {
    if (child !== null && child !== undefined && child !== false) el.append(child);
  }
  return el;
}

function errorText(err) {
  const detail = err && err.message ? ` (${err.message})` : "";
  switch (err && err.code) {
    case "invalid_task":
      return `Données refusées${detail}.`;
    case "unauthorized":
      return "Action non autorisée pour cet utilisateur.";
    case "not_found":
      return "Tâche introuvable : elle a peut-être été supprimée entre-temps.";
    case "not_loaded":
      return "L'intégration Household Maintenance n'est pas configurée.";
    default:
      return `Impossible de joindre Home Assistant${detail}.`;
  }
}

function parseMinutes(raw) {
  const text = String(raw === undefined || raw === null ? "" : raw).trim();
  if (!text) return { value: null };
  if (!/^\d+$/.test(text)) return { error: true };
  const value = Number(text);
  if (value < ACTUAL_MINUTES[0] || value > ACTUAL_MINUTES[1]) return { error: true };
  return { value };
}

const STYLE = `
  :host { display: block; }
  * { box-sizing: border-box; }
  ha-card { display: block; overflow: hidden; color: var(--primary-text-color, #212121); }
  .header { display: flex; align-items: baseline; justify-content: space-between; gap: 8px; padding: 16px 16px 4px; }
  .header h2 { margin: 0; font-size: 20px; font-weight: 400; }
  .count { font-size: 13px; color: var(--secondary-text-color, #616161); }
  ul { list-style: none; margin: 0; padding: 4px 16px; }
  li.task {
    display: flex; flex-wrap: wrap; align-items: center; gap: 8px 12px;
    padding: 10px 0 10px 10px; border-left: 4px solid var(--status-color);
    margin: 6px 0;
  }
  .info { flex: 1 1 180px; min-width: 0; }
  .title { font-weight: 500; overflow-wrap: anywhere; }
  .meta { display: flex; flex-wrap: wrap; gap: 2px 10px; font-size: 13px; color: var(--secondary-text-color, #616161); }
  .badge { display: inline-flex; align-items: center; gap: 5px; color: var(--primary-text-color, #212121); }
  .badge::before { content: ""; width: 8px; height: 8px; border-radius: 50%; background: var(--status-color); }
  .done { display: inline-flex; gap: 6px; align-items: center; }
  input {
    width: 76px; min-height: 36px; padding: 4px 8px; font: inherit; font-size: 14px;
    color: var(--primary-text-color, #212121); background: var(--card-background-color, #fff);
    border: 1px solid var(--secondary-text-color, #616161); border-radius: 8px;
  }
  button {
    min-height: 36px; padding: 4px 14px; font: inherit; font-size: 14px; font-weight: 500; cursor: pointer;
    border-radius: 8px; border: 2px solid var(--primary-color, #03a9f4); font-weight: 600;
    /* Theme text color on a light tint: white on the default blue is below WCAG AA. */
    color: var(--primary-text-color, #212121);
    background: rgba(3, 169, 244, 0.16);
    background: color-mix(in srgb, var(--primary-color, #03a9f4) 18%, transparent);
  }
  button[disabled] { opacity: 0.55; cursor: progress; }
  :focus-visible { outline: 3px solid var(--primary-color, #03a9f4); outline-offset: 2px; }
  .empty, .error { margin: 8px 16px; }
  .error { padding: 8px 10px; border-radius: 8px; border: 1px solid var(--error-color, #db4437); background: rgba(219, 68, 55, 0.12); }
  .notice { margin: 0 16px; font-size: 14px; }
  .notice:empty { display: none; }
  .footer { padding: 8px 16px 14px; border-top: 1px solid var(--divider-color, rgba(0, 0, 0, 0.12)); margin-top: 6px; }
  a {
    color: var(--primary-text-color, #212121); font-weight: 500; display: inline-block; min-height: 32px; line-height: 32px;
    text-decoration: underline; text-decoration-color: var(--primary-color, #03a9f4); text-decoration-thickness: 2px; text-underline-offset: 4px;
  }
  [data-status="overdue"] { --status-color: var(--error-color, #db4437); }
  [data-status="due_today"] { --status-color: var(--warning-color, #ffa600); }
  [data-status="upcoming"] { --status-color: var(--info-color, #039be5); }
`;

class HouseholdMaintenanceCard extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._config = { limit: DEFAULT_LIMIT };
    this._tasks = [];
    this._loaded = false;
    this._error = "";
    this._minutes = new Map();
    this._seq = 0;
    this._started = false;
  }

  static getStubConfig() {
    return { limit: DEFAULT_LIMIT };
  }

  setConfig(config) {
    if (!config || typeof config !== "object") throw new Error("Configuration de carte invalide.");
    const limit = config.limit === undefined ? DEFAULT_LIMIT : config.limit;
    if (!Number.isInteger(limit) || limit < 1 || limit > MAX_LIMIT) {
      throw new Error(`household-maintenance-card : « limit » doit être un entier entre 1 et ${MAX_LIMIT}.`);
    }
    this._config = { ...config, limit };
    this._render();
  }

  getCardSize() {
    return 2 + this._config.limit;
  }

  set hass(hass) {
    // `hass` changes on every state change: only (re)render on our own data.
    const first = !this._hass;
    this._hass = hass;
    if (first) this._render();
    if (this.isConnected) this._start();
  }

  get hass() {
    return this._hass;
  }

  connectedCallback() {
    if (this._hass) this._start();
  }

  disconnectedCallback() {
    this._stop();
  }

  _start() {
    if (this._started) return;
    this._started = true;
    this._subscribe();
    this._refresh();
    this._timer = setInterval(() => this._refresh(), REFRESH_INTERVAL_MS);
  }

  _stop() {
    this._started = false;
    clearInterval(this._timer);
    clearTimeout(this._debounce);
    const pending = this._unsubscribe;
    this._unsubscribe = null;
    if (pending) {
      pending.then((unsub) => Promise.resolve(unsub()).catch(() => {})).catch(() => {});
    }
  }

  _subscribe() {
    if (this._unsubscribe || !this._hass || !this._hass.connection) return;
    try {
      // Not `subscribeEvents`: Home Assistant reserves custom events to
      // administrators, so every user goes through the integration command.
      const pending = this._hass.connection.subscribeMessage(() => this._scheduleRefresh(), {
        type: "household_maintenance/subscribe",
      });
      this._unsubscribe = pending;
      pending.catch(() => {
        if (this._unsubscribe === pending) this._unsubscribe = null;
      });
    } catch (_) {
      this._unsubscribe = null;
    }
  }

  _scheduleRefresh(delay = 250) {
    clearTimeout(this._debounce);
    this._debounce = setTimeout(() => this._refresh(), delay);
  }

  async _refresh() {
    if (!this._hass) return;
    const seq = ++this._seq;
    try {
      const result = await this._hass.callWS({ type: "household_maintenance/list", status: "all", sort: "computed" });
      if (seq !== this._seq) return;
      this._tasks = ((result && result.tasks) || []).filter((task) => ATTENTION.has(task.status));
      this._error = "";
    } catch (err) {
      if (seq !== this._seq) return;
      this._error = errorText(err);
    }
    this._loaded = true;
    this._render();
  }

  async _complete(task, input, button) {
    const parsed = parseMinutes(input.value);
    if (parsed.error) {
      this._setNotice(`Durée réelle : un entier entre ${ACTUAL_MINUTES[0]} et ${ACTUAL_MINUTES[1]} minutes, ou laisser vide.`, true);
      input.focus();
      return;
    }
    const message = { type: "household_maintenance/complete", task_id: task.id };
    if (parsed.value !== null) message.actual_minutes = parsed.value;
    button.disabled = true;
    try {
      await this._hass.callWS(message);
      this._minutes.delete(task.id);
      this._setNotice(`« ${task.title} » : fait${parsed.value !== null ? ` en ${parsed.value} min` : ""}.`, false);
      this._scheduleRefresh(0);
    } catch (err) {
      this._setNotice(errorText(err), true);
    } finally {
      button.disabled = false;
    }
  }

  _setNotice(text, isError) {
    clearTimeout(this._noticeTimer);
    this._noticeText = text;
    this._noticeError = isError;
    this._renderNotice();
    if (!isError) {
      this._noticeTimer = setTimeout(() => {
        this._noticeText = "";
        this._renderNotice();
      }, 6000);
    }
  }

  _renderNotice() {
    if (!this._notice) return;
    this._notice.textContent = this._noticeText || "";
    this._notice.className = this._noticeError && this._noticeText ? "notice error" : "notice";
  }

  _navigate(ev) {
    if (ev.defaultPrevented || ev.button !== 0 || ev.metaKey || ev.ctrlKey || ev.shiftKey || ev.altKey) return;
    ev.preventDefault();
    window.history.pushState(null, "", PANEL_PATH);
    window.dispatchEvent(new CustomEvent("location-changed", { detail: { replace: false } }));
  }

  _area(task) {
    const area = task.area_id && this._hass && this._hass.areas && this._hass.areas[task.area_id];
    return area ? area.name || task.area_id : "";
  }

  _row(task) {
    const input = h("input", {
      type: "number",
      inputMode: "numeric",
      min: String(ACTUAL_MINUTES[0]),
      max: String(ACTUAL_MINUTES[1]),
      step: "1",
      placeholder: "min",
      value: this._minutes.get(task.id) || "",
      "data-key": `minutes:${task.id}`,
      "aria-label": `Durée réelle en minutes pour « ${task.title} » (facultatif)`,
      oninput: (ev) => this._minutes.set(task.id, ev.target.value),
      onkeydown: (ev) => {
        if (ev.key === "Enter") {
          ev.preventDefault();
          button.click();
        }
      },
    });
    const button = h("button", {
      type: "button",
      text: "Fait",
      "data-key": `done:${task.id}`,
      "aria-label": `Marquer « ${task.title} » comme faite`,
      onclick: () => this._complete(task, input, button),
    });
    const area = this._area(task);
    return h(
      "li",
      { class: "task", "data-status": task.status },
      h(
        "div",
        { class: "info" },
        h("div", { class: "title", text: task.title }),
        h(
          "div",
          { class: "meta" },
          h("span", { class: "badge", text: STATUS_LABELS[task.status] || task.status }),
          area ? h("span", { text: area }) : null,
          task.estimated_minutes ? h("span", { text: `≈ ${task.estimated_minutes} min` }) : null,
        ),
      ),
      h("span", { class: "done" }, input, button),
    );
  }

  _render() {
    const active = this.shadowRoot.activeElement;
    const focusKey = active && active.dataset ? active.dataset.key : null;
    const shown = this._tasks.slice(0, this._config.limit);
    const more = this._tasks.length - shown.length;

    let body;
    if (!this._hass || !this._loaded) body = h("p", { class: "empty", text: "Chargement…" });
    else if (this._error) body = h("p", { class: "error", role: "alert", text: this._error });
    else if (!shown.length) body = h("p", { class: "empty", text: "Rien à faire pour le moment." });
    else body = h("ul", { "aria-label": "Tâches à faire" }, shown.map((task) => this._row(task)));

    this._notice = h("p", { class: "notice", role: "status", "aria-live": "polite" });
    this._renderNotice();

    const count = this._loaded && !this._error && this._tasks.length
      ? h("span", { class: "count", text: `${this._tasks.length} à surveiller` })
      : null;
    this.shadowRoot.replaceChildren(
      h("style", { text: STYLE }),
      h(
        "ha-card",
        {},
        h("div", { class: "header" }, h("h2", { text: "Maintenance" }), count),
        body,
        this._notice,
        h(
          "div",
          { class: "footer" },
          h("a", {
            href: PANEL_PATH,
            text: more > 0 ? `Ouvrir le panel Maintenance (+${more} autre${more > 1 ? "s" : ""})` : "Ouvrir le panel Maintenance",
            onclick: (ev) => this._navigate(ev),
          }),
        ),
      ),
    );
    if (focusKey) {
      const target = this.shadowRoot.querySelector(`[data-key="${CSS.escape(focusKey)}"]`);
      if (target) target.focus();
    }
  }
}

if (!customElements.get("household-maintenance-card")) {
  customElements.define("household-maintenance-card", HouseholdMaintenanceCard);
  window.customCards = window.customCards || [];
  window.customCards.push({
    type: "household-maintenance-card",
    name: "Household Maintenance",
    description: "Tâches à faire bientôt, avec un bouton « Fait » et un lien vers le panel.",
  });
}

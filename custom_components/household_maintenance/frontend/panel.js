// Household Maintenance — Home Assistant sidebar panel.
// Plain Web Component, no build step and no network dependency besides the
// authenticated Home Assistant WebSocket connection (`hass`).
//
// Every user: task list (computed order or by due date), search, status and
// area filters, details with history, "Fait" with an optional actual duration.
// Administrators only (`hass.user.is_admin`): create, edit, trigger, delete.
// The admin controls are not rendered at all for other users.

const REFRESH_INTERVAL_MS = 5 * 60 * 1000;
const ALL_AREAS = "__all__";
const NO_AREA = "__none__";
const ACTUAL_MINUTES = [1, 1440];
const ESTIMATED_MINUTES = [1, 600];

const STATUS_FILTERS = [
  ["all", "Toutes sauf terminées"],
  ["overdue", "En retard"],
  ["due_today", "Aujourd'hui"],
  ["upcoming", "Bientôt"],
  ["scheduled", "Planifiées"],
  ["unscheduled", "Sans échéance"],
  ["dormant", "En attente de déclenchement"],
  ["done", "Terminées"],
];
const STATUS_LABELS = {
  overdue: "En retard",
  due_today: "Aujourd'hui",
  upcoming: "Bientôt",
  scheduled: "Planifiée",
  unscheduled: "Sans échéance",
  dormant: "En attente",
  done: "Terminée",
};
const SORTS = [
  ["computed", "Ordre recommandé"],
  ["due", "Par échéance"],
];
const RECURRENCES = [
  ["interval", "Périodique (tous les N jours)"],
  ["once", "Une seule fois"],
  ["triggered", "Sur déclenchement"],
];
const EFFORTS = [
  ["low", "Faible"],
  ["medium", "Moyen"],
  ["high", "Élevé"],
];
const EFFORT_LABELS = Object.fromEntries(EFFORTS);

// --------------------------------------------------------------------------
// Helpers
// --------------------------------------------------------------------------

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

// A field with its own <label for> so the accessible name is the label only;
// the hint is announced as a description.
function labelled(id, text, control, hint, className = "field") {
  control.id = id;
  let hintEl = null;
  if (hint) {
    hintEl = typeof hint === "string" ? h("span", { class: "hint", text: hint }) : hint;
    hintEl.id = `${id}-hint`;
    control.setAttribute("aria-describedby", hintEl.id);
  }
  return h("div", { class: className }, h("label", { htmlFor: id, text }), control, hintEl);
}

function errorText(err) {
  const detail = err && err.message ? ` (${err.message})` : "";
  switch (err && err.code) {
    case "invalid_task":
      return `Données refusées${detail}.`;
    case "unauthorized":
      return "Action réservée aux administrateurs de Home Assistant.";
    case "not_found":
      return "Tâche introuvable : elle a peut-être été supprimée entre-temps.";
    case "not_loaded":
      return "L'intégration Household Maintenance n'est pas configurée.";
    case "invalid_format":
      return `Requête refusée par Home Assistant${detail}.`;
    default:
      return `Impossible de joindre Home Assistant${detail}.`;
  }
}

function language(hass) {
  return (hass && hass.locale && hass.locale.language) || (hass && hass.language) || "fr";
}

function timeZone(hass) {
  // "server" follows the Home Assistant time zone; otherwise the browser's.
  const pref = hass && hass.locale && hass.locale.time_zone;
  return pref === "server" && hass.config && hass.config.time_zone ? hass.config.time_zone : undefined;
}

function formatDate(hass, value, withTime = true) {
  if (!value) return "";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return String(value);
  const options = { dateStyle: "medium", timeZone: timeZone(hass) };
  if (withTime) options.timeStyle = "short";
  try {
    return new Intl.DateTimeFormat(language(hass), options).format(date);
  } catch (_) {
    return date.toLocaleString();
  }
}

function toLocalInput(value) {
  if (!value) return "";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "";
  const pad = (n) => String(n).padStart(2, "0");
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}T${pad(date.getHours())}:${pad(date.getMinutes())}`;
}

function fromLocalInput(value) {
  if (!value) return null;
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? undefined : date.toISOString();
}

// Returns {value} (null when empty) or {error: true}.
function parseInteger(raw, min, max) {
  const text = String(raw === undefined || raw === null ? "" : raw).trim();
  if (!text) return { value: null };
  if (!/^\d+$/.test(text)) return { error: true };
  const value = Number(text);
  if (value < min || (max !== undefined && value > max)) return { error: true };
  return { value };
}

function fold(text) {
  return String(text || "").normalize("NFD").replace(/[̀-ͯ]/g, "").toLocaleLowerCase();
}

function plural(count, one, many) {
  return `${count} ${count > 1 ? many : one}`;
}

function recurrenceText(recurrence) {
  if (!recurrence) return "";
  if (recurrence.type === "interval") {
    return recurrence.days === 1 ? "Tous les jours" : `Tous les ${recurrence.days} jours`;
  }
  if (recurrence.type === "once") return "Une seule fois";
  if (recurrence.type === "triggered") return "Sur déclenchement";
  return recurrence.type;
}

const STYLE = `
  :host {
    display: block;
    min-height: 100vh;
    background: var(--primary-background-color, #fafafa);
    color: var(--primary-text-color, #212121);
    font-family: var(--paper-font-body1_-_font-family, var(--ha-font-family-body, Roboto, system-ui, sans-serif));
    font-size: 15px;
    line-height: 1.45;
  }
  * { box-sizing: border-box; }
  [hidden] { display: none !important; }
  .topbar {
    display: flex; align-items: center; gap: 8px;
    min-height: 56px; padding: 0 12px;
    background: var(--app-header-background-color, var(--primary-color, #03a9f4));
    color: var(--app-header-text-color, var(--text-primary-color, #fff));
    position: sticky; top: 0; z-index: 2;
  }
  .topbar h1 { flex: 1; margin: 0; font-size: 20px; font-weight: 400; }
  .topbar button {
    background: transparent; color: inherit; border: 1px solid currentColor;
  }
  main { max-width: 960px; margin: 0 auto; padding: 16px; }
  .filters {
    display: grid; gap: 12px;
    grid-template-columns: minmax(160px, 1.2fr) repeat(3, minmax(160px, 1fr));
    padding: 12px; border-radius: 12px;
    background: var(--card-background-color, #fff);
    border: 1px solid var(--divider-color, rgba(0, 0, 0, 0.12));
  }
  .field { display: flex; flex-direction: column; gap: 4px; font-size: 13px; color: var(--secondary-text-color, #616161); }
  input, select, textarea {
    font: inherit; font-size: 15px; color: var(--primary-text-color, #212121);
    background: var(--card-background-color, #fff);
    border: 1px solid var(--secondary-text-color, #616161);
    border-radius: 8px; padding: 8px 10px; min-height: 40px; width: 100%;
  }
  textarea { min-height: 72px; resize: vertical; }
  input[type="checkbox"] { width: 20px; height: 20px; min-height: 0; accent-color: var(--primary-color, #03a9f4); }
  button {
    font: inherit; font-size: 14px; font-weight: 500; cursor: pointer;
    min-height: 40px; padding: 6px 14px; border-radius: 8px;
    color: var(--primary-text-color, #212121); background: transparent;
    border: 1px solid var(--secondary-text-color, #616161);
  }
  /* Text stays in the theme's text color: white on the default HA blue or
     red text on white would fall below WCAG AA contrast. */
  button.primary {
    border: 2px solid var(--primary-color, #03a9f4);
    background: rgba(3, 169, 244, 0.16);
    background: color-mix(in srgb, var(--primary-color, #03a9f4) 18%, transparent);
    font-weight: 600;
  }
  button.danger { border: 2px solid var(--error-color, #db4437); }
  button[disabled] { opacity: 0.55; cursor: progress; }
  :focus-visible { outline: 3px solid var(--primary-color, #03a9f4); outline-offset: 2px; }
  .notice { margin: 12px 0 0; padding: 10px 12px; border-radius: 8px; display: flex; gap: 8px; align-items: center; }
  .notice:empty { display: none; }
  .notice.success { background: rgba(67, 160, 71, 0.14); border: 1px solid var(--success-color, #43a047); }
  .notice.error { background: rgba(219, 68, 55, 0.12); border: 1px solid var(--error-color, #db4437); }
  .notice span { flex: 1; }
  .notice button { min-height: 32px; padding: 2px 10px; }
  .summary { margin: 16px 2px 8px; color: var(--secondary-text-color, #616161); font-size: 14px; }
  ul.tasks { list-style: none; margin: 0; padding: 0; display: grid; gap: 10px; }
  li.task {
    padding: 12px 14px; border-radius: 12px;
    background: var(--card-background-color, #fff);
    border: 1px solid var(--divider-color, rgba(0, 0, 0, 0.12));
    border-left: 6px solid var(--status-color);
  }
  .task-head { display: flex; flex-wrap: wrap; gap: 6px 10px; align-items: center; }
  .task-head h2 { margin: 0; font-size: 17px; font-weight: 500; }
  .badge {
    display: inline-flex; align-items: center; gap: 6px;
    font-size: 12px; font-weight: 500; padding: 2px 9px; border-radius: 999px;
    border: 1px solid var(--status-color); color: var(--primary-text-color, #212121);
  }
  .badge::before { content: ""; width: 8px; height: 8px; border-radius: 50%; background: var(--status-color); }
  .badge.risk { --status-color: var(--error-color, #db4437); }
  .meta { margin: 6px 0 0; padding: 0; list-style: none; display: flex; flex-wrap: wrap; gap: 2px 14px; color: var(--secondary-text-color, #616161); font-size: 14px; }
  .actions { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; margin-top: 10px; }
  .done-group { display: inline-flex; gap: 6px; align-items: center; }
  .done-group input { width: 92px; }
  .admin-actions { display: inline-flex; flex-wrap: wrap; gap: 8px; margin-left: auto; }
  .detail { margin-top: 12px; padding-top: 10px; border-top: 1px solid var(--divider-color, rgba(0, 0, 0, 0.12)); }
  .detail dl { display: grid; grid-template-columns: max-content 1fr; gap: 4px 14px; margin: 0; }
  .detail dt { color: var(--secondary-text-color, #616161); }
  .detail dd { margin: 0; white-space: pre-wrap; }
  .id-group { display: inline-flex; flex-wrap: wrap; gap: 6px; align-items: center; }
  .id-group input { width: auto; min-width: 0; flex: 1 1 18ch; font-family: var(--code-font-family, monospace); font-size: 13px; }
  .detail h3 { font-size: 15px; margin: 14px 0 6px; font-weight: 500; }
  .detail ol { margin: 0; padding-left: 20px; }
  .empty, .error-box { padding: 24px; text-align: center; border-radius: 12px; background: var(--card-background-color, #fff); }
  .error-box { border: 1px solid var(--error-color, #db4437); }
  [data-status="overdue"] { --status-color: var(--error-color, #db4437); }
  [data-status="due_today"] { --status-color: var(--warning-color, #ffa600); }
  [data-status="upcoming"] { --status-color: var(--info-color, #039be5); }
  [data-status="scheduled"] { --status-color: var(--success-color, #43a047); }
  [data-status="unscheduled"], [data-status="dormant"], [data-status="done"] { --status-color: var(--disabled-text-color, #9e9e9e); }
  dialog {
    width: min(640px, calc(100vw - 24px)); max-height: calc(100vh - 24px);
    padding: 0; border: none; border-radius: 16px;
    background: var(--card-background-color, #fff); color: var(--primary-text-color, #212121);
    box-shadow: 0 8px 32px rgba(0, 0, 0, 0.35);
  }
  dialog::backdrop { background: rgba(0, 0, 0, 0.45); }
  form.task-form { display: grid; gap: 14px; padding: 20px; }
  form.task-form h2 { margin: 0; font-size: 20px; font-weight: 500; }
  .row { display: grid; gap: 12px; grid-template-columns: 1fr 1fr; }
  fieldset { border: 1px solid var(--divider-color, rgba(0, 0, 0, 0.12)); border-radius: 8px; margin: 0; padding: 10px 12px; }
  legend { padding: 0 4px; font-size: 13px; color: var(--secondary-text-color, #616161); }
  .check { display: flex; gap: 10px; align-items: center; min-height: 36px; }
  .hint { margin: 0; font-size: 13px; color: var(--secondary-text-color, #616161); }
  .form-error { margin: 0; padding: 10px 12px; border-radius: 8px; border: 1px solid var(--error-color, #db4437); background: rgba(219, 68, 55, 0.12); }
  .form-error:empty { display: none; }
  .form-buttons { display: flex; justify-content: flex-end; gap: 8px; }
  .visually-hidden { position: absolute; width: 1px; height: 1px; overflow: hidden; clip: rect(0 0 0 0); white-space: nowrap; }
  @media (max-width: 720px) {
    main { padding: 12px; }
    .filters { grid-template-columns: 1fr 1fr; }
    .filters .search { grid-column: 1 / -1; }
    .row { grid-template-columns: 1fr; }
    .admin-actions { margin-left: 0; }
  }
`;

// --------------------------------------------------------------------------
// Panel
// --------------------------------------------------------------------------

class HouseholdMaintenancePanel extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._tasks = [];
    this._loaded = false;
    this._loadError = "";
    this._status = "all";
    this._sort = "computed";
    this._area = ALL_AREAS;
    this._query = "";
    this._expanded = new Set();
    this._minutes = new Map();
    this._users = null;
    this._seq = 0;
    this._started = false;
  }

  set hass(hass) {
    const previous = this._hass;
    this._hass = hass;
    if (!this._list) this._renderShell();
    if (!previous || previous.areas !== hass.areas) this._renderAreaFilter();
    if (!previous || Boolean(previous.user && previous.user.is_admin) !== this._isAdmin()) {
      this._renderToolbar();
      this._loadUsers();
      this._renderList();
    }
    if (this._menuButton) this._menuButton.hass = hass;
    if (this.isConnected) this._start();
  }

  get hass() {
    return this._hass;
  }

  set narrow(value) {
    this._narrow = value;
    if (this._menuButton) this._menuButton.narrow = value;
  }

  set panel(value) {
    this._panel = value;
  }

  connectedCallback() {
    if (this._hass) this._start();
  }

  disconnectedCallback() {
    this._stop();
  }

  _isAdmin() {
    return Boolean(this._hass && this._hass.user && this._hass.user.is_admin);
  }

  // ---- data -------------------------------------------------------------

  _start() {
    if (this._started) return;
    this._started = true;
    this._subscribe();
    this._refresh();
    // Statuses depend on the clock (upcoming → due today → overdue).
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
      const pending = this._hass.connection.subscribeMessage(() => this._scheduleRefresh(), {
        type: "household_maintenance/subscribe",
      });
      this._unsubscribe = pending;
      pending.catch(() => {
        // The periodic refresh still keeps the list current.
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
      const result = await this._hass.callWS({ type: "household_maintenance/list", status: this._status, sort: this._sort });
      if (seq !== this._seq) return;
      this._tasks = (result && result.tasks) || [];
      this._loadError = "";
    } catch (err) {
      if (seq !== this._seq) return;
      this._loadError = errorText(err);
    }
    this._loaded = true;
    this._renderList();
  }

  async _loadUsers() {
    // `config/auth/list` is admin-only: never requested for other users.
    if (!this._isAdmin() || this._users || this._usersLoading) return;
    this._usersLoading = true;
    try {
      const users = await this._hass.callWS({ type: "config/auth/list" });
      this._users = (users || [])
        .filter((user) => user.is_active !== false && !user.system_generated)
        .sort((a, b) => String(a.name).localeCompare(String(b.name), "fr"));
      this._renderList();
    } catch (_) {
      this._users = null;
    } finally {
      this._usersLoading = false;
    }
  }

  async _call(message, successText) {
    try {
      const result = await this._hass.callWS(message);
      if (successText) this._showNotice(successText, "success");
      this._scheduleRefresh(0);
      return { ok: true, result };
    } catch (err) {
      return { ok: false, error: errorText(err) };
    }
  }

  // ---- lookups -----------------------------------------------------------

  _areas() {
    const areas = (this._hass && this._hass.areas) || {};
    return Object.values(areas)
      .map((area) => ({ id: area.area_id, name: area.name || area.area_id }))
      .sort((a, b) => a.name.localeCompare(b.name, "fr"));
  }

  _areaName(areaId) {
    if (!areaId) return "";
    const area = this._hass && this._hass.areas && this._hass.areas[areaId];
    return area ? area.name || areaId : "";
  }

  _userNames() {
    const names = new Map();
    const states = (this._hass && this._hass.states) || {};
    for (const [entityId, state] of Object.entries(states)) {
      const attrs = state && state.attributes;
      if (entityId.startsWith("person.") && attrs && attrs.user_id) {
        names.set(attrs.user_id, attrs.friendly_name || entityId);
      }
    }
    for (const user of this._users || []) if (user.name) names.set(user.id, user.name);
    const me = this._hass && this._hass.user;
    if (me && me.id && me.name) names.set(me.id, me.name);
    return names;
  }

  _visibleTasks() {
    const query = fold(this._query.trim());
    return this._tasks.filter((task) => {
      if (this._area === NO_AREA && task.area_id) return false;
      if (this._area !== ALL_AREAS && this._area !== NO_AREA && task.area_id !== this._area) return false;
      return !query || fold(task.title).includes(query);
    });
  }

  // ---- rendering -----------------------------------------------------------

  _renderShell() {
    this._menuButton = document.createElement("ha-menu-button");
    this._menuButton.narrow = this._narrow;
    this._toolbarActions = h("div", { class: "toolbar-actions" });
    this._search = h("input", {
      type: "search",
      placeholder: "Titre de la tâche",
      oninput: (ev) => {
        this._query = ev.target.value;
        this._renderList();
      },
    });
    this._statusSelect = h(
      "select",
      {
        onchange: (ev) => {
          this._status = ev.target.value;
          this._refresh();
        },
      },
      STATUS_FILTERS.map(([value, label]) => h("option", { value, text: label, selected: value === this._status })),
    );
    this._areaSelect = h("select", {
      onchange: (ev) => {
        this._area = ev.target.value;
        this._renderList();
      },
    });
    this._sortSelect = h(
      "select",
      {
        onchange: (ev) => {
          this._sort = ev.target.value;
          this._refresh();
        },
      },
      SORTS.map(([value, label]) => h("option", { value, text: label, selected: value === this._sort })),
    );
    this._notice = h("div", { class: "notice", role: "status", "aria-live": "polite" });
    this._summary = h("p", { class: "summary", "aria-live": "polite" });
    this._list = h("ul", { class: "tasks", "aria-label": "Tâches" });
    this._dialog = h("dialog", { "aria-labelledby": "hm-form-title" });
    this._dialog.addEventListener("close", () => this._dialog.replaceChildren());

    this.shadowRoot.replaceChildren(
      h("style", { text: STYLE }),
      h("header", { class: "topbar" }, this._menuButton, h("h1", { text: "Maintenance" }), this._toolbarActions),
      h(
        "main",
        {},
        h(
          "section",
          { class: "filters", "aria-label": "Recherche et filtres" },
          labelled("hm-search", "Rechercher", this._search, null, "field search"),
          labelled("hm-status", "Statut", this._statusSelect),
          labelled("hm-area", "Zone", this._areaSelect),
          labelled("hm-sort", "Tri", this._sortSelect),
        ),
        this._notice,
        this._summary,
        this._list,
      ),
      this._dialog,
    );
  }

  _renderToolbar() {
    this._toolbarActions.replaceChildren();
    if (this._isAdmin()) {
      this._toolbarActions.append(
        h("button", { type: "button", text: "Nouvelle tâche", onclick: () => this._openForm(null) }),
      );
    }
  }

  _renderAreaFilter() {
    const areas = this._areas();
    if (this._area !== ALL_AREAS && this._area !== NO_AREA && !areas.some((a) => a.id === this._area)) {
      this._area = ALL_AREAS;
    }
    this._areaSelect.replaceChildren(
      h("option", { value: ALL_AREAS, text: "Toutes les zones", selected: this._area === ALL_AREAS }),
      h("option", { value: NO_AREA, text: "Sans zone", selected: this._area === NO_AREA }),
      ...areas.map((area) => h("option", { value: area.id, text: area.name, selected: this._area === area.id })),
    );
    this._renderList();
  }

  _showNotice(text, kind) {
    clearTimeout(this._noticeTimer);
    this._notice.className = `notice ${kind}`;
    this._notice.replaceChildren(
      h("span", { text }),
      h("button", { type: "button", text: "Fermer", "aria-label": "Fermer le message", onclick: () => this._notice.replaceChildren() }),
    );
    if (kind === "success") this._noticeTimer = setTimeout(() => this._notice.replaceChildren(), 6000);
  }

  _renderList() {
    if (!this._list || !this._hass) return;
    const active = this.shadowRoot.activeElement;
    const focusKey = active && active.dataset ? active.dataset.key : null;
    const names = this._userNames();
    const visible = this._visibleTasks();

    if (!this._loaded) {
      this._summary.textContent = "Chargement…";
      this._list.replaceChildren();
      return;
    }
    if (this._loadError) {
      this._summary.textContent = "";
      this._list.replaceChildren(h("li", { class: "error-box", role: "alert", text: this._loadError }));
      return;
    }
    const filtered = visible.length !== this._tasks.length;
    this._summary.textContent = filtered
      ? `${plural(visible.length, "tâche affichée", "tâches affichées")} sur ${this._tasks.length}`
      : plural(visible.length, "tâche", "tâches");
    if (!visible.length) {
      this._list.replaceChildren(
        h("li", { class: "empty", text: this._tasks.length ? "Aucune tâche ne correspond à la recherche." : "Aucune tâche pour ce statut." }),
      );
      return;
    }
    this._list.replaceChildren(...visible.map((task) => this._taskItem(task, names)));
    if (focusKey) {
      const target = this.shadowRoot.querySelector(`[data-key="${CSS.escape(focusKey)}"]`);
      if (target) target.focus();
    }
  }

  _dueText(task) {
    switch (task.status) {
      case "dormant":
        return "Pas encore déclenchée";
      case "unscheduled":
        return "Sans échéance";
      case "done":
        return task.done_at ? `Terminée le ${formatDate(this._hass, task.done_at)}` : "Terminée";
      default:
        return task.due_at ? `Échéance : ${formatDate(this._hass, task.due_at)}` : "Sans échéance";
    }
  }

  _assigneeNames(task, names) {
    return (task.assignees || []).map((id) => names.get(id)).filter(Boolean);
  }

  _taskItem(task, names) {
    const id = task.id;
    const detailId = `hm-detail-${id}`;
    const expanded = this._expanded.has(id);
    const area = this._areaName(task.area_id);
    const assignees = this._assigneeNames(task, names);

    const meta = h(
      "ul",
      { class: "meta" },
      h("li", { text: area || "Sans zone" }),
      h("li", { text: this._dueText(task) }),
      h("li", { text: recurrenceText(task.recurrence) }),
      task.estimated_minutes ? h("li", { text: `≈ ${task.estimated_minutes} min` }) : null,
      assignees.length ? h("li", { text: `Responsables : ${assignees.join(", ")}` }) : null,
    );

    const actions = h("div", { class: "actions" });
    if (task.status !== "done") actions.append(this._doneGroup(task));
    actions.append(
      h("button", {
        type: "button",
        text: expanded ? "Masquer le détail" : "Détails",
        "aria-expanded": String(expanded),
        "aria-controls": detailId,
        "data-key": `detail:${id}`,
        onclick: () => {
          if (this._expanded.has(id)) this._expanded.delete(id);
          else this._expanded.add(id);
          this._renderList();
        },
      }),
    );
    if (this._isAdmin()) actions.append(this._adminActions(task));

    return h(
      "li",
      { class: "task", "data-status": task.status },
      h(
        "div",
        { class: "task-head" },
        h("h2", { text: task.title }),
        h("span", { class: "badge", "data-status": task.status, text: STATUS_LABELS[task.status] || task.status }),
        task.concrete_risk ? h("span", { class: "badge risk", text: "Risque concret" }) : null,
      ),
      meta,
      actions,
      expanded ? this._detail(task, names, detailId) : null,
    );
  }

  _doneGroup(task) {
    const inputId = `hm-minutes-${task.id}`;
    const input = h("input", {
      id: inputId,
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
      class: "primary",
      text: "Fait",
      "data-key": `done:${task.id}`,
      "aria-label": `Marquer « ${task.title} » comme faite`,
      onclick: () => this._complete(task, input, button),
    });
    return h("span", { class: "done-group" }, input, button);
  }

  async _complete(task, input, button) {
    const parsed = parseInteger(input.value, ...ACTUAL_MINUTES);
    if (parsed.error) {
      this._showNotice(`Durée réelle : un nombre entier de minutes entre ${ACTUAL_MINUTES[0]} et ${ACTUAL_MINUTES[1]}, ou laisser vide.`, "error");
      input.focus();
      return;
    }
    const message = { type: "household_maintenance/complete", task_id: task.id };
    if (parsed.value !== null) message.actual_minutes = parsed.value;
    button.disabled = true;
    const minutes = parsed.value !== null ? ` (${parsed.value} min)` : "";
    const outcome = await this._call(message, `« ${task.title} » marquée comme faite${minutes}.`);
    button.disabled = false;
    if (outcome.ok) this._minutes.delete(task.id);
    else this._showNotice(outcome.error, "error");
  }

  _adminActions(task) {
    const group = h("span", { class: "admin-actions" });
    if (task.recurrence && task.recurrence.type === "triggered" && task.status === "dormant") {
      const trigger = h("button", {
        type: "button",
        text: "Déclencher",
        "aria-label": `Déclencher « ${task.title} » maintenant`,
        onclick: async () => {
          trigger.disabled = true;
          const outcome = await this._call({ type: "household_maintenance/trigger", task_id: task.id }, `« ${task.title} » déclenchée : à faire aujourd'hui.`);
          trigger.disabled = false;
          if (!outcome.ok) this._showNotice(outcome.error, "error");
        },
      });
      group.append(trigger);
    }
    group.append(
      h("button", {
        type: "button",
        text: "Modifier",
        "aria-label": `Modifier « ${task.title} »`,
        onclick: () => this._openForm(task),
      }),
    );
    const remove = h("button", {
      type: "button",
      class: "danger",
      text: "Supprimer",
      "aria-label": `Supprimer « ${task.title} »`,
      onclick: async () => {
        if (!window.confirm(`Supprimer « ${task.title} » et tout son historique ? Cette action est définitive.`)) return;
        remove.disabled = true;
        const outcome = await this._call({ type: "household_maintenance/delete", task_id: task.id }, `« ${task.title} » supprimée.`);
        remove.disabled = false;
        if (outcome.ok) this._expanded.delete(task.id);
        else this._showNotice(outcome.error, "error");
      },
    });
    group.append(remove);
    return group;
  }

  _detail(task, names, detailId) {
    const assignees = this._assigneeNames(task, names);
    const rows = [
      ["Description", task.description || "—"],
      ["Récurrence", recurrenceText(task.recurrence)],
      ["Échéance", task.due_at ? formatDate(this._hass, task.due_at) : "—"],
      ["Préavis", plural(task.advance_notice_days ?? 0, "jour", "jours")],
      ["Durée estimée", task.estimated_minutes ? `${task.estimated_minutes} min` : "—"],
      ["Effort", EFFORT_LABELS[task.effort] || task.effort || "—"],
      ["Zone", this._areaName(task.area_id) || "Sans zone"],
      // Names only when known; nothing for assignees we cannot name.
      (task.assignees || []).length === 0 ? ["Responsables", "Non attribuée"] : assignees.length ? ["Responsables", assignees.join(", ")] : null,
      ["Risque concret", task.concrete_risk ? "Oui" : "Non"],
      ["Dernière réalisation", task.last_completed_at ? formatDate(this._hass, task.last_completed_at) : "Jamais"],
    ].filter(Boolean);

    const history = [...(task.history || [])].reverse();
    const historyList = history.length
      ? h(
          "ol",
          { reversed: true },
          history.map((entry) => {
            const parts = [formatDate(this._hass, entry.completed_at)];
            if (entry.actual_minutes) parts.push(`${entry.actual_minutes} min`);
            const who = entry.user_id && names.get(entry.user_id);
            if (who) parts.push(`par ${who}`);
            return h("li", { text: parts.join(" · ") });
          }),
        )
      : h("p", { class: "hint", text: "Aucune réalisation enregistrée." });

    return h(
      "section",
      { class: "detail", id: detailId, "aria-label": `Détail de « ${task.title} »` },
      h(
        "dl",
        {},
        rows.map(([term, value]) => [h("dt", { text: term }), h("dd", { text: value })]),
        // Admins write the automations that pass `task_id`.
        this._isAdmin() ? [h("dt", { text: "Identifiant (automatisations)" }), h("dd", {}, this._taskIdField(task))] : null,
      ),
      h("h3", { text: "Historique" }),
      historyList,
    );
  }

  _taskIdField(task) {
    const field = h("input", {
      class: "task-id",
      type: "text",
      readOnly: true,
      value: task.id,
      "aria-label": `Identifiant de « ${task.title} »`,
      onfocus: (ev) => ev.target.select(),
    });
    const copy = h("button", {
      type: "button",
      text: "Copier",
      "aria-label": `Copier l'identifiant de « ${task.title} »`,
      onclick: async () => {
        let copied = false;
        try {
          if (navigator.clipboard && window.isSecureContext) {
            await navigator.clipboard.writeText(task.id);
            copied = true;
          }
        } catch (_) {
          copied = false;
        }
        if (!copied) {
          // Plain-HTTP installs have no async clipboard API.
          field.focus();
          field.select();
          try {
            copied = document.execCommand("copy");
          } catch (_) {
            copied = false;
          }
        }
        this._showNotice(copied ? "Identifiant copié." : "Copie impossible : sélectionnez l'identifiant et copiez-le.", copied ? "success" : "error");
      },
    });
    return h("span", { class: "id-group" }, field, copy);
  }

  // ---- admin form ------------------------------------------------------------

  _openForm(task) {
    if (!this._isAdmin()) return;
    this._loadUsers();
    this._dialog.replaceChildren(this._buildForm(task));
    if (typeof this._dialog.showModal === "function") this._dialog.showModal();
    else this._dialog.setAttribute("open", "");
    const title = this._dialog.querySelector("input[name=title]");
    if (title) title.focus();
  }

  _closeForm() {
    if (typeof this._dialog.close === "function" && this._dialog.open) this._dialog.close();
    else {
      this._dialog.removeAttribute("open");
      this._dialog.replaceChildren();
    }
  }

  _buildForm(task) {
    const editing = Boolean(task);
    const t = task || {};
    const recurrence = t.recurrence || { type: "interval", days: 30 };
    const field = (label, control, hint) => labelled(`hm-f-${control.name}`, label, control, hint);

    const title = h("input", { name: "title", required: true, value: t.title || "", autocomplete: "off" });
    const description = h("textarea", { name: "description", value: t.description || "" });
    const areas = this._areas();
    const area = h(
      "select",
      { name: "area_id" },
      h("option", { value: "", text: "Sans zone", selected: !t.area_id }),
      areas.map((a) => h("option", { value: a.id, text: a.name, selected: a.id === t.area_id })),
      t.area_id && !areas.some((a) => a.id === t.area_id) ? h("option", { value: t.area_id, text: "Zone inconnue", selected: true }) : null,
    );
    const kind = h(
      "select",
      { name: "recurrence_type" },
      RECURRENCES.map(([value, label]) => h("option", { value, text: label, selected: value === recurrence.type })),
    );
    const days = h("input", { name: "days", type: "number", inputMode: "numeric", min: "1", step: "1", value: String(recurrence.days || 30) });
    const daysField = field("Tous les … jours", days);
    const due = h("input", { name: "due_at", type: "datetime-local", value: toLocalInput(t.due_at) });
    const dueHint = h("span", { class: "hint" });
    const dueField = field("Échéance", due, dueHint);
    const triggeredHint = h("p", { class: "hint", text: "Une tâche sur déclenchement n'a pas d'échéance : elle devient à faire quand on la déclenche." });
    const notice = h("input", { name: "advance_notice_days", type: "number", inputMode: "numeric", min: "0", step: "1", value: String(t.advance_notice_days ?? 7) });
    const estimated = h("input", {
      name: "estimated_minutes",
      type: "number",
      inputMode: "numeric",
      min: String(ESTIMATED_MINUTES[0]),
      max: String(ESTIMATED_MINUTES[1]),
      step: "1",
      placeholder: "facultatif",
      value: t.estimated_minutes ? String(t.estimated_minutes) : "",
    });
    const effort = h(
      "select",
      { name: "effort" },
      EFFORTS.map(([value, label]) => h("option", { value, text: label, selected: value === (t.effort || "medium") })),
    );
    const risk = h("input", { name: "concrete_risk", type: "checkbox", checked: Boolean(t.concrete_risk) });

    // Assignees: never pre-filled on creation; empty means unassigned.
    const users = this._users;
    const current = new Set(t.assignees || []);
    const userBoxes = (users || []).map((user) => ({
      user,
      box: h("input", { type: "checkbox", value: user.id, checked: editing && current.has(user.id) }),
    }));
    const assignees = h(
      "fieldset",
      {},
      h("legend", { text: "Responsables (aucun = non attribuée)" }),
      users
        ? userBoxes.length
          ? userBoxes.map(({ user, box }) => h("label", { class: "check" }, box, user.name || user.id))
          : h("p", { class: "hint", text: "Aucun utilisateur disponible." })
        : h("p", { class: "hint", text: "Liste des utilisateurs indisponible : les responsables ne seront pas modifiés." }),
    );

    const error = h("p", { class: "form-error", role: "alert" });
    const submit = h("button", { type: "submit", class: "primary", text: editing ? "Enregistrer" : "Créer la tâche" });

    const sync = () => {
      const type = kind.value;
      daysField.hidden = type !== "interval";
      dueField.hidden = type === "triggered";
      triggeredHint.hidden = type !== "triggered";
      due.required = type === "interval";
      dueHint.textContent = type === "interval" ? "Obligatoire pour une tâche périodique." : "Facultative.";
    };
    kind.addEventListener("change", sync);
    sync();

    const form = h(
      "form",
      {
        class: "task-form",
        novalidate: true,
        onsubmit: async (ev) => {
          ev.preventDefault();
          error.textContent = "";
          const built = this._formValues({ title, description, area, kind, days, due, notice, estimated, effort, risk, userBoxes, users });
          if (built.error) {
            error.textContent = built.error;
            return;
          }
          let message;
          if (editing) {
            const changes = this._changes(task, built);
            if (!Object.keys(changes).length) {
              this._closeForm();
              this._showNotice("Aucune modification.", "success");
              return;
            }
            message = { type: "household_maintenance/update", task_id: task.id, changes };
          } else {
            message = { type: "household_maintenance/create", ...this._createPayload(built) };
          }
          submit.disabled = true;
          const outcome = await this._call(message, editing ? `« ${built.values.title} » mise à jour.` : `« ${built.values.title} » créée.`);
          submit.disabled = false;
          if (outcome.ok) this._closeForm();
          else error.textContent = outcome.error;
        },
      },
      h("h2", { id: "hm-form-title", text: editing ? "Modifier la tâche" : "Nouvelle tâche" }),
      field("Titre", title),
      field("Description", description),
      h("div", { class: "row" }, field("Zone", area), field("Récurrence", kind)),
      h("div", { class: "row" }, daysField, dueField),
      triggeredHint,
      h("div", { class: "row" }, field("Préavis (jours)", notice, "Fenêtre « Bientôt » avant l'échéance."), field("Durée estimée (min)", estimated)),
      field("Effort", effort),
      assignees,
      h("label", { class: "check" }, risk, "Risque concret si elle n'est pas faite (sécurité, dégâts)"),
      error,
      h(
        "div",
        { class: "form-buttons" },
        h("button", { type: "button", text: "Annuler", onclick: () => this._closeForm() }),
        submit,
      ),
    );
    return form;
  }

  _formValues(f) {
    const title = f.title.value.trim();
    if (!title) return { error: "Le titre est obligatoire." };
    const type = f.kind.value;
    let recurrence = { type };
    if (type === "interval") {
      const days = parseInteger(f.days.value, 1);
      if (days.error || days.value === null) return { error: "Récurrence : un nombre entier de jours, au moins 1." };
      recurrence = { type, days: days.value };
    }
    let dueAt = null;
    if (type !== "triggered") {
      dueAt = fromLocalInput(f.due.value);
      if (dueAt === undefined) return { error: "Échéance invalide." };
      if (type === "interval" && !dueAt) return { error: "L'échéance est obligatoire pour une tâche périodique." };
    }
    const notice = parseInteger(f.notice.value, 0);
    if (notice.error) return { error: "Préavis : un nombre entier de jours, 0 ou plus." };
    const estimated = parseInteger(f.estimated.value, ...ESTIMATED_MINUTES);
    if (estimated.error) return { error: `Durée estimée : un nombre entier entre ${ESTIMATED_MINUTES[0]} et ${ESTIMATED_MINUTES[1]} minutes, ou vide.` };
    const values = {
      title,
      description: f.description.value.trim() || null,
      area_id: f.area.value || null,
      recurrence,
      advance_notice_days: notice.value === null ? 7 : notice.value,
      estimated_minutes: estimated.value,
      effort: f.effort.value,
      concrete_risk: f.risk.checked,
    };
    if (f.users) values.assignees = f.userBoxes.filter(({ box }) => box.checked).map(({ user }) => user.id);
    return { values, dueAt, dueInput: f.due.value };
  }

  _createPayload(built) {
    const payload = { ...built.values };
    const type = payload.recurrence.type;
    // due_at: required for interval, optional for once, absent for triggered.
    if (type !== "triggered" && built.dueAt) payload.due_at = built.dueAt;
    return payload;
  }

  _changes(task, built) {
    const changes = {};
    const values = built.values;
    for (const key of ["title", "description", "area_id", "advance_notice_days", "estimated_minutes", "effort", "concrete_risk"]) {
      const before = task[key] === undefined ? null : task[key];
      if (values[key] !== before) changes[key] = values[key];
    }
    const recurrenceChanged = JSON.stringify(values.recurrence) !== JSON.stringify(task.recurrence);
    if (recurrenceChanged) changes.recurrence = values.recurrence;
    if (values.assignees) {
      const known = new Set((this._users || []).map((u) => u.id));
      const before = (task.assignees || []).filter((id) => known.has(id)).sort();
      const after = [...values.assignees].sort();
      if (JSON.stringify(before) !== JSON.stringify(after)) changes.assignees = values.assignees;
    }
    // A triggered task gets its due date from triggering, never from the form.
    if (values.recurrence.type !== "triggered" && (recurrenceChanged || built.dueInput !== toLocalInput(task.due_at))) {
      changes.due_at = built.dueAt;
    }
    return changes;
  }
}

if (!customElements.get("household-maintenance-panel")) {
  customElements.define("household-maintenance-panel", HouseholdMaintenancePanel);
}

// Household Maintenance — Lovelace summary card and its visual editor.
// Shows the first `limit` tasks of the computed order that need attention
// (overdue, due today, upcoming), optionally filtered by status and area, with
// a Fait button and an optional actual duration. Management (create, edit,
// delete, sort) stays in the panel.
// Plain Web Components, no build step and no network dependency.
//
// The card and its editor are bilingual, in French or English, chosen by
// `hass.locale.language` (any `fr*` gives French, anything else English).
// Every label goes through the I18N dictionary at the top of this file.

const PANEL_PATH = "/household-maintenance";
const REFRESH_INTERVAL_MS = 5 * 60 * 1000;
const DOCUMENTATION_URL = "https://github.com/Antonin-Bruzard/household-maintenance#lovelace-card";
const DEFAULT_LIMIT = 3;
const MAX_LIMIT = 20;
const DEFAULT_TITLE = "Maintenance";
const ACTUAL_MINUTES = [1, 1440];
const CARD_STATUSES = ["overdue", "due_today", "upcoming"];
const ATTENTION = new Set(CARD_STATUSES);

const I18N = {
  fr: {
    "status.overdue": "En retard",
    "status.due_today": "Aujourd'hui",
    "status.upcoming": "Bientôt",

    "recurrence.daily": "Tous les jours",
    "recurrence.everyDays": "Tous les {days} jours",
    "recurrence.once": "Une seule fois",
    "recurrence.triggered": "Sur déclenchement",
    "recurrence.weekly.every": "Chaque {days} à {time}",
    "recurrence.weekly.everyOther": "Un {days} sur deux à {time}",
    "recurrence.weekly.everyN": "Un {days} toutes les {n} semaines à {time}",
    "recurrence.weekly.multiple": "{days} à {time}",
    "recurrence.weekly.multipleEvery": "{days}, une semaine sur {n} à {time}",

    "config.invalid": "Configuration de carte invalide.",
    "config.limit": "household-maintenance-card : « limit » doit être un entier entre 1 et {max}.",
    "config.title": "household-maintenance-card : « title » doit être un texte (vide pour masquer l'en-tête).",
    "config.statuses": "household-maintenance-card : « statuses » doit être une liste non vide parmi {list}.",
    "config.areas": "household-maintenance-card : « areas » doit être une liste d'identifiants de zone.",

    "card.loading": "Chargement…",
    "card.empty": "Rien à faire bientôt.",
    "card.listAria": "Tâches à faire",
    "card.count": "{n} à surveiller",
    "card.open": "Ouvrir le panel Maintenance",
    "card.openMore": "Ouvrir le panel Maintenance (+{n} autres)",
    "card.estimated": "≈ {min} min",
    "card.triggerLinked": "Linked to {name}",
    "card.triggerLinked": "Relié à {name}",
    "card.done": "Fait",
    "card.doneAria": "Marquer « {title} » comme faite",
    "card.minutesPlaceholder": "min",
    "card.minutesAria": "Durée réelle en minutes pour « {title} » (facultatif)",
    "card.minutesError": "Durée réelle : un entier entre {min} et {max} minutes, ou laisser vide.",
    "card.doneComplete": "« {title} » : fait{duration}.",
    "card.durationSuffix": " en {min} min",
    "card.description": "Tâches à faire bientôt, avec un bouton « Fait » et un lien vers le panel.",

    "editor.title": "Titre (vide pour masquer l'en-tête)",
    "editor.limit": "Nombre de tâches affichées",
    "editor.statuses": "Statuts affichés",
    "editor.areas": "Zones (aucune = toutes les tâches)",

    "error.invalid_task": "Données refusées{detail}.",
    "error.unauthorized": "Action non autorisée pour cet utilisateur.",
    "error.not_found": "Tâche introuvable : elle a peut-être été supprimée entre-temps.",
    "error.not_loaded": "L'intégration Household Maintenance n'est pas configurée.",
    "error.default": "Impossible de joindre Home Assistant{detail}.",
  },
  en: {
    "status.overdue": "Overdue",
    "status.due_today": "Due today",
    "status.upcoming": "Upcoming",

    "recurrence.daily": "Every day",
    "recurrence.everyDays": "Every {days} days",
    "recurrence.once": "Once",
    "recurrence.triggered": "On trigger",
    "recurrence.weekly.every": "Every {days} at {time}",
    "recurrence.weekly.everyOther": "Every other {days} at {time}",
    "recurrence.weekly.everyN": "Every {n} weeks on {days} at {time}",
    "recurrence.weekly.multiple": "{days} at {time}",
    "recurrence.weekly.multipleEvery": "{days}, every {n} weeks at {time}",

    "config.invalid": "Invalid card configuration.",
    "config.limit": "household-maintenance-card : “limit” must be an integer between 1 and {max}.",
    "config.title": "household-maintenance-card : “title” must be text (empty to hide the header).",
    "config.statuses": "household-maintenance-card : “statuses” must be a non-empty list among {list}.",
    "config.areas": "household-maintenance-card : “areas” must be a list of area ids.",

    "card.loading": "Loading…",
    "card.empty": "Nothing to do soon.",
    "card.listAria": "Tasks to do",
    "card.count": "{n} to watch",
    "card.open": "Open the Maintenance panel",
    "card.openMore": "Open the Maintenance panel (+{n} more)",
    "card.estimated": "≈ {min} min",
    "card.done": "Done",
    "card.doneAria": "Mark “{title}” as done",
    "card.minutesPlaceholder": "min",
    "card.minutesAria": "Actual duration in minutes for “{title}” (optional)",
    "card.minutesError": "Actual duration: an integer between {min} and {max} minutes, or leave empty.",
    "card.doneComplete": "“{title}”: done{duration}.",
    "card.durationSuffix": " in {min} min",
    "card.description": "Tasks to do soon, with a “Done” button and a link to the panel.",

    "editor.title": "Title (empty to hide the header)",
    "editor.limit": "Number of tasks shown",
    "editor.statuses": "Statuses shown",
    "editor.areas": "Areas (none = all tasks)",

    "error.invalid_task": "Data rejected{detail}.",
    "error.unauthorized": "Action not authorized for this user.",
    "error.not_found": "Task not found: it may have been deleted since.",
    "error.not_loaded": "The Household Maintenance integration is not configured.",
    "error.default": "Cannot reach Home Assistant{detail}.",
  },
};

function lang(hass) {
  const value = (hass && hass.locale && hass.locale.language) || (hass && hass.language) || "";
  return String(value).toLowerCase().startsWith("fr") ? "fr" : "en";
}

function tr(hass, key, params) {
  const dict = I18N[lang(hass)] || I18N.fr;
  let text = dict[key];
  if (text === undefined) text = key;
  if (params) {
    for (const [name, value] of Object.entries(params)) {
      text = text.split(`{${name}}`).join(String(value));
    }
  }
  return text;
}

function formatNumber(hass, value) {
  try {
    return new Intl.NumberFormat(lang(hass)).format(value);
  } catch (_) {
    return String(value);
  }
}

function weekdayName(hass, index, style = "long") {
  const date = new Date(2024, 0, 1 + index);
  try {
    return new Intl.DateTimeFormat(lang(hass), { weekday: style }).format(date);
  } catch (_) {
    return String(index);
  }
}

function recurrenceText(recurrence, t, hass) {
  if (!recurrence) return "";
  if (recurrence.type === "interval") {
    return recurrence.days === 1 ? t("recurrence.daily") : t("recurrence.everyDays", { days: recurrence.days });
  }
  if (recurrence.type === "weekly") {
    const weekdays = recurrence.weekdays || [];
    const names = weekdays.map((day) => weekdayName(hass, day));
    let days;
    if (names.length === 1) days = names[0];
    else {
      try {
        days = new Intl.ListFormat(lang(hass), { style: "long", type: "conjunction" }).format(names);
      } catch (_) {
        days = names.join(", ");
      }
    }
    const time = recurrence.time || "08:00";
    const every = recurrence.every_weeks || 1;
    if (weekdays.length === 1) {
      if (every === 1) return t("recurrence.weekly.every", { days, time });
      if (every === 2) return t("recurrence.weekly.everyOther", { days, time });
      return t("recurrence.weekly.everyN", { days, n: every, time });
    }
    if (every === 1) return t("recurrence.weekly.multiple", { days, time });
    return t("recurrence.weekly.multipleEvery", { days, n: every, time });
  }
  if (recurrence.type === "once") return t("recurrence.once");
  if (recurrence.type === "triggered") return t("recurrence.triggered");
  return recurrence.type;
}

function cardEntityName(hass, entityId) {
  const state = hass && hass.states && hass.states[entityId];
  const name = state && state.attributes && state.attributes.friendly_name;
  return name || entityId || "";
}

// Validates a card configuration and fills in the defaults. Throws an Error
// with a localized message for Home Assistant to show as a configuration error.
function normalizeConfig(config, language) {
  const t = (key, params) => {
    const dict = I18N[language] || I18N.fr;
    let text = dict[key];
    if (text === undefined) text = key;
    if (params) for (const [name, value] of Object.entries(params)) text = text.split(`{${name}}`).join(String(value));
    return text;
  };
  if (!config || typeof config !== "object" || Array.isArray(config)) throw new Error(t("config.invalid"));
  const limit = config.limit === undefined ? DEFAULT_LIMIT : config.limit;
  if (!Number.isInteger(limit) || limit < 1 || limit > MAX_LIMIT) {
    throw new Error(t("config.limit", { max: MAX_LIMIT }));
  }
  const title = config.title === undefined || config.title === null ? DEFAULT_TITLE : config.title;
  if (typeof title !== "string") {
    throw new Error(t("config.title"));
  }
  const statuses = config.statuses === undefined || config.statuses === null ? [...CARD_STATUSES] : config.statuses;
  if (!Array.isArray(statuses) || !statuses.length || statuses.some((status) => !ATTENTION.has(status))) {
    throw new Error(t("config.statuses", { list: CARD_STATUSES.join(", ") }));
  }
  const areas = config.areas === undefined || config.areas === null ? [] : config.areas;
  if (!Array.isArray(areas) || areas.some((area) => typeof area !== "string" || !area)) {
    throw new Error(t("config.areas"));
  }
  return { ...config, limit, title, statuses: [...new Set(statuses)], areas: [...new Set(areas)] };
}

function filterTasks(tasks, config) {
  const statuses = new Set(config.statuses);
  const areas = new Set(config.areas);
  return tasks.filter((task) => statuses.has(task.status) && (!areas.size || areas.has(task.area_id)));
}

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

function errorText(err, language) {
  const t = (key, params) => {
    const dict = I18N[language] || I18N.fr;
    let text = dict[key];
    if (text === undefined) text = key;
    if (params) for (const [name, value] of Object.entries(params)) text = text.split(`{${name}}`).join(String(value));
    return text;
  };
  const detail = err && err.message ? ` (${err.message})` : "";
  const code = err && err.code;
  const key = code && I18N.fr[`error.${code}`] ? `error.${code}` : "error.default";
  return t(key, { detail });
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
    this._config = normalizeConfig({});
    this.preview = false;
    this._tasks = [];
    this._loaded = false;
    this._error = "";
    this._minutes = new Map();
    this._seq = 0;
    this._started = false;
    this._t = (key, params) => tr(this._hass, key, params);
  }

  static getStubConfig() {
    return { limit: DEFAULT_LIMIT, title: DEFAULT_TITLE, statuses: [...CARD_STATUSES], areas: [] };
  }

  static getConfigElement() {
    return document.createElement("household-maintenance-card-editor");
  }

  _lang() {
    return lang(this._hass);
  }

  setConfig(config) {
    this._config = normalizeConfig(config, this._lang());
    this._render();
  }

  getCardSize() {
    return 2 + this._config.limit;
  }

  set hass(hass) {
    const first = !this._hass;
    const prevLang = first ? null : lang(this._hass);
    this._hass = hass;
    if (first || prevLang !== lang(hass)) this._render();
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
      this._error = errorText(err, this._lang());
    }
    this._loaded = true;
    this._render();
  }

  async _complete(task, input, button) {
    if (this.preview) return;
    const parsed = parseMinutes(input.value);
    if (parsed.error) {
      this._setNotice(this._t("card.minutesError", { min: ACTUAL_MINUTES[0], max: ACTUAL_MINUTES[1] }), true);
      input.focus();
      return;
    }
    const message = { type: "household_maintenance/complete", task_id: task.id };
    if (parsed.value !== null) message.actual_minutes = parsed.value;
    button.disabled = true;
    try {
      await this._hass.callWS(message);
      this._minutes.delete(task.id);
      this._setNotice(
        this._t("card.doneComplete", { title: task.title, duration: parsed.value !== null ? this._t("card.durationSuffix", { min: parsed.value }) : "" }),
        false,
      );
      this._scheduleRefresh(0);
    } catch (err) {
      this._setNotice(errorText(err, this._lang()), true);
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
      placeholder: this._t("card.minutesPlaceholder"),
      value: this._minutes.get(task.id) || "",
      "data-key": `minutes:${task.id}`,
      "aria-label": this._t("card.minutesAria", { title: task.title }),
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
      text: this._t("card.done"),
      "data-key": `done:${task.id}`,
      "aria-label": this._t("card.doneAria", { title: task.title }),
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
          h("span", { class: "badge", text: this._t(`status.${task.status}`) || task.status }),
          area ? h("span", { text: area }) : null,
          task.estimated_minutes ? h("span", { text: this._t("card.estimated", { min: task.estimated_minutes }) }) : null,
          task.trigger ? h("span", { text: this._t("card.triggerLinked", { name: cardEntityName(this._hass, task.trigger.entity_id) }) }) : null,
          h("span", { text: recurrenceText(task.recurrence, this._t, this._hass) }),
        ),
      ),
      h("span", { class: "done" }, input, button),
    );
  }

  _render() {
    const active = this.shadowRoot.activeElement;
    const focusKey = active && active.dataset ? active.dataset.key : null;
    const tasks = filterTasks(this._tasks, this._config);
    const shown = tasks.slice(0, this._config.limit);
    const more = tasks.length - shown.length;

    let body;
    if (!this._hass || !this._loaded) body = h("p", { class: "empty", text: this._t("card.loading") });
    else if (this._error) body = h("p", { class: "error", role: "alert", text: this._error });
    else if (!shown.length) body = h("p", { class: "empty", text: this._t("card.empty") });
    else body = h("ul", { "aria-label": this._t("card.listAria") }, shown.map((task) => this._row(task)));

    this._notice = h("p", { class: "notice", role: "status", "aria-live": "polite" });
    this._renderNotice();

    const count = this._loaded && !this._error && tasks.length
      ? h("span", { class: "count", text: this._t("card.count", { n: formatNumber(this._hass, tasks.length) }) })
      : null;
    const header = this._config.title
      ? h("div", { class: "header" }, h("h2", { text: this._config.title }), count)
      : null;
    this.shadowRoot.replaceChildren(
      h("style", { text: STYLE }),
      h(
        "ha-card",
        {},
        header,
        body,
        this._notice,
        h(
          "div",
          { class: "footer" },
          h("a", {
            href: PANEL_PATH,
            text: more > 0 ? this._t("card.openMore", { n: more }) : this._t("card.open"),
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

function buildEditorSchema(t) {
  return [
    { name: "title", selector: { text: {} } },
    { name: "limit", selector: { number: { min: 1, max: MAX_LIMIT, step: 1, mode: "box" } } },
    {
      name: "statuses",
      selector: {
        select: {
          multiple: true,
          mode: "list",
          options: CARD_STATUSES.map((value) => ({ value, label: t(`status.${value}`) })),
        },
      },
    },
    { name: "areas", selector: { area: { multiple: true } } },
  ];
}

// Visual editor shown by Home Assistant's card editor, built on `ha-form`.
class HouseholdMaintenanceCardEditor extends HTMLElement {
  setConfig(config) {
    this._config = { ...config };
    this._render();
  }

  set hass(hass) {
    const prevLang = this._hass ? lang(this._hass) : null;
    this._hass = hass;
    if (this._form) {
      this._form.hass = hass;
      if (prevLang !== lang(hass)) this._render();
    } else this._render();
  }

  get hass() {
    return this._hass;
  }

  connectedCallback() {
    this._render();
  }

  _data() {
    const config = this._config || {};
    return {
      title: config.title === undefined || config.title === null ? DEFAULT_TITLE : config.title,
      limit: config.limit === undefined ? DEFAULT_LIMIT : config.limit,
      statuses: Array.isArray(config.statuses) ? config.statuses : [...CARD_STATUSES],
      areas: Array.isArray(config.areas) ? config.areas : [],
    };
  }

  _render() {
    if (!this._config || !this._hass) return;
    if (!this._form) {
      this._form = document.createElement("ha-form");
      this._form.addEventListener("value-changed", (ev) => this._valueChanged(ev));
      this.replaceChildren(this._form);
    }
    this._form.computeLabel = (schema) => tr(this._hass, `editor.${schema.name}`) || schema.name;
    this._schema = buildEditorSchema((key) => tr(this._hass, key));
    this._form.hass = this._hass;
    this._form.schema = this._schema;
    this._form.data = this._data();
  }

  _valueChanged(ev) {
    ev.stopPropagation();
    const value = (ev.detail && ev.detail.value) || {};
    const config = { ...this._config };
    const schema = this._schema || buildEditorSchema((key) => I18N.fr[key]);
    for (const { name } of schema) {
      if (value[name] !== undefined) config[name] = value[name];
      else if (name === "title") config.title = "";
      else delete config[name];
    }
    this._config = config;
    this.dispatchEvent(new CustomEvent("config-changed", { detail: { config }, bubbles: true, composed: true }));
  }
}

if (!customElements.get("household-maintenance-card-editor")) {
  customElements.define("household-maintenance-card-editor", HouseholdMaintenanceCardEditor);
}

if (!customElements.get("household-maintenance-card")) {
  customElements.define("household-maintenance-card", HouseholdMaintenanceCard);
  window.customCards = window.customCards || [];
  window.customCards.push({
    type: "household-maintenance-card",
    name: "Household Maintenance",
    description: I18N.fr["card.description"],
    preview: true,
    documentationURL: DOCUMENTATION_URL,
  });
}

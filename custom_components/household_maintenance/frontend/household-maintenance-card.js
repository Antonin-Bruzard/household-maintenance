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
const CARD_STATUSES = ["overdue", "due_today", "due", "upcoming"];
const ATTENTION = new Set(CARD_STATUSES);
const UNDO_TTL_MS = 60 * 1000;
const MINUTE_SHORTCUTS = [5, 10, 15, 30];
const SHOW_DEFAULTS = { status: true, due: true, area: true, duration: true, recurrence: false, trigger: false, postpone: true };
const SHOW_KEYS = Object.keys(SHOW_DEFAULTS);
const RELATIVE_MAX_DAYS = 14;
const POSTPONE_DAYS = { tomorrow: 1, three_days: 3, one_week: 7 };

const I18N = {
  fr: {
    "status.overdue": "En retard",
    "status.due_today": "Aujourd'hui",
    "status.due": "À faire",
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
    "config.show": "household-maintenance-card : « show » doit être un objet de booléens.",
    "config.showUnknown": "household-maintenance-card : clé inconnue dans « show » : {key}. Clés permises : {list}.",
    "config.showValue": "household-maintenance-card : « show.{key} » doit être un booléen (true ou false).",

    "card.loading": "Chargement…",
    "card.empty": "Rien à faire bientôt.",
    "card.listAria": "Tâches à faire",
    "card.count": "{n} à surveiller",
    "card.open": "Ouvrir le panel Maintenance",
    "card.openMore": "Ouvrir le panel Maintenance (+{n} autres)",
    "card.estimated": "≈ {min} min",
    "card.due": "Échéance {date}",
    "card.dueTitle": "Échéance : {date}",
    "card.overdueBy": "en retard de {days} j",
    "card.overdueSince": "en retard depuis hier",
    "card.dueAgo": "prévue il y a {days} j",
    "card.dueYesterday": "prévue hier",
    "card.triggerLinked": "Relié à {name}",
    "card.nfcBadge": "NFC",
    "card.nfcBadgeCount": "NFC ×{n}",
    "card.done": "Fait",
    "card.doneAria": "Marquer « {title} » comme faite",
    "card.minutesPlaceholder": "min",
    "card.minutesAria": "Durée réelle en minutes pour « {title} » (facultatif)",
    "card.minutesError": "Durée réelle : un entier entre {min} et {max} minutes, ou laisser vide.",
    "card.doneComplete": "« {title} » : fait{duration}.",
    "card.durationSuffix": " en {min} min",
    "card.member": "Membre",
    "card.memberDoneBy": "Fait par",
    "card.memberRequired": "Choisissez un membre.",
    "card.minutesOptional": "Facultatif.",
    "card.validate": "Valider",
    "card.close": "Fermer",
    "card.undo": "Annuler ({s} s)",
    "card.undoAria": "Annuler la dernière action sur « {title} »",
    "card.undoFailed": "Annulation impossible.",
    "card.undoSuccess": "Action annulée.",
    "card.undoBanner.done": "« {title} » marquée faite",
    "card.undoBanner.postponed": "« {title} » reportée",
    "card.postpone": "Reporter",
    "card.postponeAria": "Reporter « {title} »",
    "card.postpone.title": "Reporter « {title} »",
    "card.postpone.tomorrow": "Demain",
    "card.postpone.plusDays3": "+3 jours",
    "card.postpone.plusWeek": "+1 semaine",
    "card.postpone.date": "Date…",
    "card.postpone.done": "« {title} » reportée.",
    "card.postpone.dateRequired": "Choisissez une date.",
    "card.postpone.dateInvalid": "Date invalide.",
    "card.description": "Tâches à faire bientôt, avec un bouton « Fait » et un lien vers le panel.",

    "editor.title": "Titre (vide pour masquer l'en-tête)",
    "editor.limit": "Nombre de tâches affichées",
    "editor.statuses": "Statuts affichés",
    "editor.areas": "Zones (aucune = toutes les tâches)",
    "editor.show": "Contenu affiché",
    "editor.show.status": "Statut",
    "editor.show.due": "Échéance relative",
    "editor.show.area": "Pièce",
    "editor.show.duration": "Durée estimée",
    "editor.show.recurrence": "Récurrence",
    "editor.show.trigger": "Capteur lié",
    "editor.show.postpone": "Bouton Reporter",

    "error.invalid_task": "Données refusées{detail}.",
    "error.unauthorized": "Action non autorisée pour cet utilisateur.",
    "error.not_found": "Tâche introuvable : elle a peut-être été supprimée entre-temps.",
    "error.not_loaded": "L'intégration Household Maintenance n'est pas configurée.",
    "error.default": "Impossible de joindre Home Assistant{detail}.",
  },
  en: {
    "status.overdue": "Overdue",
    "status.due_today": "Due today",
    "status.due": "To do",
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
    "config.show": "household-maintenance-card : “show” must be an object of booleans.",
    "config.showUnknown": "household-maintenance-card : unknown key in “show”: {key}. Allowed keys: {list}.",
    "config.showValue": "household-maintenance-card : “show.{key}” must be a boolean (true or false).",

    "card.loading": "Loading…",
    "card.empty": "Nothing to do soon.",
    "card.listAria": "Tasks to do",
    "card.count": "{n} to watch",
    "card.open": "Open the Maintenance panel",
    "card.openMore": "Open the Maintenance panel (+{n} more)",
    "card.estimated": "≈ {min} min",
    "card.due": "Due {date}",
    "card.dueTitle": "Due: {date}",
    "card.triggerLinked": "Linked to {name}",
    "card.nfcBadge": "NFC",
    "card.nfcBadgeCount": "NFC ×{n}",
    "card.overdueBy": "{days} d late",
    "card.overdueSince": "late since yesterday",
    "card.dueAgo": "due {days} d ago",
    "card.dueYesterday": "due yesterday",
    "card.done": "Done",
    "card.doneAria": "Mark “{title}” as done",
    "card.minutesPlaceholder": "min",
    "card.minutesAria": "Actual duration in minutes for “{title}” (optional)",
    "card.minutesError": "Actual duration: an integer between {min} and {max} minutes, or leave empty.",
    "card.doneComplete": "“{title}”: done{duration}.",
    "card.durationSuffix": " in {min} min",
    "card.member": "Member",
    "card.memberDoneBy": "Done by",
    "card.memberRequired": "Choose a member.",
    "card.minutesOptional": "Optional.",
    "card.validate": "Validate",
    "card.close": "Close",
    "card.undo": "Undo ({s} s)",
    "card.undoAria": "Undo the last action on “{title}”",
    "card.undoFailed": "Undo failed.",
    "card.undoSuccess": "Action undone.",
    "card.undoBanner.done": "“{title}” marked done",
    "card.undoBanner.postponed": "“{title}” postponed",
    "card.postpone": "Postpone",
    "card.postponeAria": "Postpone “{title}”",
    "card.postpone.title": "Postpone “{title}”",
    "card.postpone.tomorrow": "Tomorrow",
    "card.postpone.plusDays3": "+3 days",
    "card.postpone.plusWeek": "+1 week",
    "card.postpone.date": "Date…",
    "card.postpone.done": "“{title}” postponed.",
    "card.postpone.dateRequired": "Choose a date.",
    "card.postpone.dateInvalid": "Invalid date.",
    "card.description": "Tasks to do soon, with a “Done” button and a link to the panel.",

    "editor.title": "Title (empty to hide the header)",
    "editor.limit": "Number of tasks shown",
    "editor.statuses": "Statuses shown",
    "editor.areas": "Areas (none = all tasks)",
    "editor.show": "Displayed content",
    "editor.show.status": "Status",
    "editor.show.due": "Relative due date",
    "editor.show.area": "Area",
    "editor.show.duration": "Estimated duration",
    "editor.show.recurrence": "Recurrence",
    "editor.show.trigger": "Linked sensor",
    "editor.show.postpone": "Postpone button",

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

function formatLocale(hass) {
  return (hass && hass.locale && hass.locale.language) || (hass && hass.language) || lang(hass);
}

function timeZone(hass) {
  const pref = hass && hass.locale && hass.locale.time_zone;
  return pref === "server" && hass.config && hass.config.time_zone ? hass.config.time_zone : undefined;
}

// ---- dates: follow the Home Assistant profile (hass.locale) ---------------
// date_format: language | system | DMY | MDY | YMD ; time_format: language |
// system | 12 | 24. Explicit orders are numeric dd/mm/yyyy style with "/".

function browserLocale() {
  return (typeof navigator !== "undefined" && navigator && navigator.language) || undefined;
}

function localeSetting(hass, key) {
  return (hass && hass.locale && hass.locale[key]) || "language";
}

function formatDatePart(hass, date, zone) {
  const setting = localeSetting(hass, "date_format");
  const numeric = { year: "numeric", month: "2-digit", day: "2-digit", timeZone: zone };
  try {
    const orders = { DMY: ["day", "month", "year"], MDY: ["month", "day", "year"], YMD: ["year", "month", "day"] };
    if (orders[setting]) {
      const parts = {};
      for (const part of new Intl.DateTimeFormat("en-US", numeric).formatToParts(date)) parts[part.type] = part.value;
      return orders[setting].map((type) => parts[type]).join("/");
    }
    return new Intl.DateTimeFormat(setting === "system" ? browserLocale() : formatLocale(hass), numeric).format(date);
  } catch (_) {
    return date.toLocaleDateString();
  }
}

function formatTimePart(hass, date, zone) {
  const setting = localeSetting(hass, "time_format");
  try {
    if (setting === "24") {
      return new Intl.DateTimeFormat("en-US", { hour: "2-digit", minute: "2-digit", hourCycle: "h23", timeZone: zone }).format(date);
    }
    if (setting === "12") {
      return new Intl.DateTimeFormat("en-US", { hour: "numeric", minute: "2-digit", hour12: true, timeZone: zone }).format(date);
    }
    const locale = setting === "system" ? browserLocale() : formatLocale(hass);
    return new Intl.DateTimeFormat(locale, { hour: "numeric", minute: "2-digit", timeZone: zone }).format(date);
  } catch (_) {
    return date.toLocaleTimeString();
  }
}

// The only place that turns a timestamp into text for display.
function formatDate(hass, value, withTime = true) {
  if (!value) return "";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return String(value);
  const zone = timeZone(hass);
  const day = formatDatePart(hass, date, zone);
  return withTime ? `${day} ${formatTimePart(hass, date, zone)}` : day;
}

// Calendar day (in the HA time zone) as a day number, to count whole days.
function dayNumber(date, zone) {
  const parts = {};
  for (const part of new Intl.DateTimeFormat("en-US", { year: "numeric", month: "2-digit", day: "2-digit", timeZone: zone }).formatToParts(date)) {
    parts[part.type] = part.value;
  }
  return Math.round(Date.UTC(Number(parts.year), Number(parts.month) - 1, Number(parts.day)) / 86400000);
}

// Short relative due text: "" when nothing useful to add (today, done, unknown).
// "Late" wording is reserved for the overdue status and counts from the end of
// the ideal range (late_at); a task still "due" gets a neutral past phrase.
function relativeDue(hass, task, now = new Date()) {
  const status = task && task.status;
  if (!task || !task.due_at || status === "done") return "";
  const value = status === "overdue" && task.late_at ? task.late_at : task.due_at;
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "";
  let diff;
  try {
    const zone = timeZone(hass);
    diff = dayNumber(date, zone) - dayNumber(now, zone);
  } catch (_) {
    return formatDate(hass, value, false);
  }
  if (diff === 0) return "";
  if (diff < 0) {
    const late = status === "overdue";
    if (diff === -1) return tr(hass, late ? "card.overdueSince" : "card.dueYesterday");
    return tr(hass, late ? "card.overdueBy" : "card.dueAgo", { days: -diff });
  }
  if (diff > RELATIVE_MAX_DAYS) return formatDate(hass, value, false);
  try {
    return new Intl.RelativeTimeFormat(formatLocale(hass), { numeric: diff === 1 ? "auto" : "always", style: "short" }).format(diff, "day");
  } catch (_) {
    return formatDate(hass, value, false);
  }
}

function formatTime(hass, value) {
  if (!value) return "";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return String(value);
  return formatTimePart(hass, date, timeZone(hass));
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
  const rawShow = config.show === undefined || config.show === null ? {} : config.show;
  if (typeof rawShow !== "object" || Array.isArray(rawShow)) throw new Error(t("config.show"));
  for (const [key, value] of Object.entries(rawShow)) {
    if (!SHOW_KEYS.includes(key)) throw new Error(t("config.showUnknown", { key, list: SHOW_KEYS.join(", ") }));
    if (typeof value !== "boolean") throw new Error(t("config.showValue", { key }));
  }
  const show = { ...SHOW_DEFAULTS, ...rawShow };
  return { ...config, limit, title, statuses: [...new Set(statuses)], areas: [...new Set(areas)], show };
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

function memberInitial(name) {
  const trimmed = String(name || "").trim();
  return trimmed ? Array.from(trimmed)[0].toUpperCase() : "?";
}

function safePictureUrl(value) {
  if (typeof value !== "string") return null;
  if (/^https?:\/\//i.test(value) || value.startsWith("/")) return value;
  return null;
}

function memberAvatarNode(member, hass) {
  const avatar = h("div", { class: "member-tile-avatar" });
  let picture = null;
  if (member && member.person_entity_id && hass && hass.states) {
    const state = hass.states[member.person_entity_id];
    if (state && state.attributes) picture = safePictureUrl(state.attributes.entity_picture);
  }
  const fallback = () => {
    avatar.replaceChildren();
    if (member && member.color) avatar.setAttribute("style", `--member-color:${member.color}`);
    if (member && member.icon) avatar.append(h("ha-icon", { icon: member.icon }));
    else avatar.append(h("span", { class: "member-tile-initial", text: memberInitial(member && member.name) }));
  };
  if (picture) {
    const img = h("img", { class: "member-tile-img", src: picture, alt: "" });
    img.addEventListener("error", fallback);
    avatar.append(img);
  } else {
    fallback();
  }
  return avatar;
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

function fromLocalInput(value) {
  if (!value) return null;
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? undefined : date.toISOString();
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
  .badge {
    display: inline-flex; align-items: center; gap: 6px;
    font-size: 12px; font-weight: 500; padding: 2px 9px; border-radius: 999px;
    border: 1px solid var(--status-color); color: var(--primary-text-color, #212121);
  }
  .badge::before { content: ""; width: 8px; height: 8px; border-radius: 50%; background: var(--status-color); }
  .badge.area { border-color: var(--divider-color, rgba(0, 0, 0, 0.12)); }
  .badge.area::before { display: none; }
  .badge.area ha-icon { --mdc-icon-size: 14px; color: var(--secondary-text-color, #616161); }
  .badge.area .area-name { max-width: 16ch; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .badge.nfc { border-color: var(--divider-color, rgba(0, 0, 0, 0.12)); }
  .badge.nfc::before { display: none; }
  .badge.nfc ha-icon { --mdc-icon-size: 14px; color: var(--secondary-text-color, #616161); }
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
  [data-status="due"] { --status-color: var(--warning-color, #ffa600); }
  [data-status="due_today"] { --status-color: #1565c0; }
  [data-status="upcoming"] { --status-color: var(--info-color, #039be5); }
  .icon { --mdc-icon-size: 20px; color: var(--secondary-text-color, #616161); }
  .undo { border-color: var(--warning-color, #ffa600); }
  .undo-banner { margin: 8px 16px; display: flex; flex-direction: column; gap: 6px; }
  .undo-banner:empty { display: none; }
  .undo-entry {
    display: flex; flex-wrap: wrap; align-items: center; gap: 6px 10px;
    padding: 8px 10px; border-radius: 8px;
    border: 1px solid var(--warning-color, #ffa600); background: rgba(255, 166, 0, 0.12);
  }
  dialog {
    width: min(480px, calc(100vw - 24px)); max-height: calc(100vh - 24px);
    padding: 16px; border: none; border-radius: 16px;
    background: var(--card-background-color, #fff); color: var(--primary-text-color, #212121);
    box-shadow: 0 8px 32px rgba(0, 0, 0, 0.35);
  }
  dialog::backdrop { background: rgba(0, 0, 0, 0.45); }
  .dialog-field { display: flex; flex-direction: column; gap: 4px; margin: 10px 0; }
  .dialog-actions { display: flex; justify-content: flex-end; gap: 8px; margin-top: 12px; }
  .form-error { margin: 0; color: var(--error-color, #db4437); }
  .form-error:empty { display: none; }
  .shortcuts { display: flex; gap: 6px; margin-top: 6px; }
  .member-tiles { display: flex; flex-wrap: wrap; gap: 8px; }
  .member-tile {
    display: flex; flex-direction: column; align-items: center; gap: 6px;
    min-width: 64px; min-height: 88px; padding: 10px 8px;
    border: 2px solid var(--divider-color, rgba(0, 0, 0, 0.12)); border-radius: 12px;
    cursor: pointer; background: var(--card-background-color, #fff);
    color: var(--primary-text-color, #212121);
  }
  .member-tile[aria-checked="true"] {
    border-color: var(--primary-color, #03a9f4);
    background: color-mix(in srgb, var(--primary-color, #03a9f4) 16%, transparent);
  }
  .member-tile-avatar {
    width: 44px; height: 44px; border-radius: 50%; flex: none;
    display: flex; align-items: center; justify-content: center; overflow: hidden;
    background: var(--member-color, var(--secondary-text-color, #616161));
    color: #fff;
  }
  .member-tile-avatar ha-icon { --mdc-icon-size: 24px; color: #fff; }
  .member-tile-img { width: 44px; height: 44px; border-radius: 50%; object-fit: cover; display: block; }
  .member-tile-initial { font-size: 20px; font-weight: 600; }
  .member-tile-name { max-width: 72px; font-size: 13px; line-height: 1.2; text-align: center; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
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
    this._members = [];
    this._lastMemberId = null;
    this._undoTokens = new Map();
    this._undoTicker = null;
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
    this._loadMembers();
    this._timer = setInterval(() => this._refresh(), REFRESH_INTERVAL_MS);
  }

  _stop() {
    this._started = false;
    clearInterval(this._timer);
    clearTimeout(this._debounce);
    this._stopUndoTicker();
    const pending = this._unsubscribe;
    this._unsubscribe = null;
    if (pending) {
      pending.then((unsub) => Promise.resolve(unsub()).catch(() => {})).catch(() => {});
    }
  }

  async _loadMembers() {
    if (!this._hass) return;
    try {
      const result = await this._hass.callWS({ type: "household_maintenance/members" });
      this._members = (result && result.members) || [];
      this._lastMemberId = (result && result.last_member_id) || null;
    } catch (_) {
      this._members = [];
      this._lastMemberId = null;
    }
  }

  _activeMembers() {
    return this._members.filter((member) => !member.archived);
  }

  // ---- undo (60 s) -------------------------------------------------------

  _startUndo(taskId, token, title, kind) {
    this._undoTokens.set(taskId, { token, deadline: Date.now() + UNDO_TTL_MS, title, kind });
    if (!this._undoTicker) this._undoTicker = setInterval(() => this._tickUndo(), 1000);
    if (this._undoBanner) this._renderUndoBanner();
    else this._render();
  }

  _tickUndo() {
    const now = Date.now();
    for (const [taskId, entry] of this._undoTokens) if (now >= entry.deadline) this._undoTokens.delete(taskId);
    if (!this._undoTokens.size) this._stopUndoTicker();
    if (this.isConnected) this._renderUndoBanner();
  }

  _stopUndoTicker() {
    clearInterval(this._undoTicker);
    this._undoTicker = null;
  }

  _undoSecondsLeft(taskId) {
    const entry = this._undoTokens.get(taskId);
    if (!entry) return 0;
    return Math.max(0, Math.ceil((entry.deadline - Date.now()) / 1000));
  }

  async _undo(taskId) {
    const entry = this._undoTokens.get(taskId);
    if (!entry) return;
    this._undoTokens.delete(taskId);
    if (!this._undoTokens.size) this._stopUndoTicker();
    try {
      await this._hass.callWS({ type: "household_maintenance/undo", undo_token: entry.token });
      this._setNotice(this._t("card.undoSuccess"), false);
      this._scheduleRefresh(0);
    } catch (err) {
      this._setNotice(this._t("card.undoFailed"), true);
    }
    this._renderUndoBanner();
  }

  _renderUndoBanner() {
    if (!this._undoBanner) return;
    const entries = [];
    for (const [taskId, entry] of this._undoTokens) {
      const kind = entry.kind === "postponed" ? "postponed" : "done";
      const button = h("button", {
        type: "button",
        class: "undo",
        text: this._t("card.undo", { s: this._undoSecondsLeft(taskId) }),
        "data-key": `undo:${taskId}`,
        "aria-label": this._t("card.undoAria", { title: entry.title }),
        onclick: () => this._undo(taskId),
      });
      entries.push(
        h(
          "div",
          { class: "undo-entry" },
          h("span", { text: this._t(`card.undoBanner.${kind}`, { title: entry.title }) }),
          button,
        ),
      );
    }
    this._undoBanner.replaceChildren(...entries);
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

  _memberSelect(prefix, selectedId) {
    const active = this._activeMembers();
    if (!active.length) return { element: null, activeCount: 0, getValue: () => null };
    const preselected = selectedId && active.some((m) => m.id === selectedId) ? selectedId : "";
    let selected = preselected;
    let focusedIndex = 0;
    const group = h("div", { class: "member-tiles", role: "radiogroup", "aria-label": this._t("card.memberDoneBy") });
    const tiles = active.map((member) => ({
      id: member.id,
      node: h(
        "div",
        {
          class: "member-tile",
          role: "radio",
          onclick: () => choose(member.id),
          onkeydown: (ev) => keydown(member.id, ev),
        },
        memberAvatarNode(member, this._hass),
        h("span", { class: "member-tile-name", text: member.name }),
      ),
    }));
    for (const tile of tiles) group.append(tile.node);
    if (selected) {
      const index = tiles.findIndex((tile) => tile.id === selected);
      if (index >= 0) focusedIndex = index;
    }
    const paint = () => {
      tiles.forEach((tile, index) => {
        tile.node.setAttribute("aria-checked", String(tile.id === selected));
        tile.node.tabIndex = index === focusedIndex ? 0 : -1;
      });
    };
    const choose = (id) => {
      selected = id;
      const index = tiles.findIndex((tile) => tile.id === id);
      if (index >= 0) focusedIndex = index;
      paint();
      group.dispatchEvent(new CustomEvent("change"));
    };
    const keydown = (id, ev) => {
      const index = tiles.findIndex((tile) => tile.id === id);
      const key = ev.key;
      if (key === "ArrowRight" || key === "ArrowDown") {
        ev.preventDefault();
        focusedIndex = (index + 1) % tiles.length;
        paint();
        tiles[focusedIndex].node.focus();
      } else if (key === "ArrowLeft" || key === "ArrowUp") {
        ev.preventDefault();
        focusedIndex = (index - 1 + tiles.length) % tiles.length;
        paint();
        tiles[focusedIndex].node.focus();
      } else if (key === " " || key === "Enter") {
        ev.preventDefault();
        choose(id);
      }
    };
    paint();
    return { element: group, activeCount: active.length, getValue: () => selected || null };
  }

  _shortcutUntil(task, days) {
    const base = task.due_at ? new Date(task.due_at) : new Date();
    const now = new Date();
    return new Date(now.getFullYear(), now.getMonth(), now.getDate() + days, base.getHours(), base.getMinutes(), 0, 0);
  }

  _showDialog(body) {
    if (!this._dialog) this._dialog = document.createElement("dialog");
    if (this._dialog.parentNode !== this.shadowRoot) this.shadowRoot.append(this._dialog);
    this._dialog.replaceChildren(body);
    if (typeof this._dialog.showModal === "function") this._dialog.showModal();
    else this._dialog.setAttribute("open", "");
  }

  _closeDialog() {
    if (!this._dialog) return;
    if (typeof this._dialog.close === "function" && this._dialog.open) this._dialog.close();
    else this._dialog.removeAttribute("open");
    this._dialog.replaceChildren();
  }

  _openDoneDialog(task) {
    if (this.preview) return;
    this._loadMembers();
    const activeCount = this._activeMembers().length;
    const member = this._memberSelect("done", this._lastMemberId);
    const minutes = h("input", {
      type: "number",
      inputMode: "numeric",
      min: String(ACTUAL_MINUTES[0]),
      max: String(ACTUAL_MINUTES[1]),
      step: "1",
      placeholder: this._t("card.minutesOptional"),
      value: this._minutes.get(task.id) || "",
      oninput: (ev) => this._minutes.set(task.id, ev.target.value),
    });
    const shortcuts = h(
      "span",
      { class: "shortcuts" },
      MINUTE_SHORTCUTS.map((value) =>
        h("button", { type: "button", text: `${value}`, onclick: () => { minutes.value = String(value); this._minutes.set(task.id, String(value)); } }),
      ),
    );
    const error = h("p", { class: "form-error", role: "alert" });
    const submit = h("button", { type: "button", class: "primary", text: this._t("card.validate") });
    const refresh = () => {
      submit.disabled = activeCount > 0 && !member.getValue();
    };
    if (member.element) member.element.addEventListener("change", refresh);
    refresh();
    submit.onclick = async () => {
      const parsed = parseMinutes(minutes.value);
      if (parsed.error) {
        error.textContent = this._t("card.minutesError", { min: ACTUAL_MINUTES[0], max: ACTUAL_MINUTES[1] });
        return;
      }
      const message = { type: "household_maintenance/complete", task_id: task.id };
      if (parsed.value !== null) message.actual_minutes = parsed.value;
      const memberId = member.getValue();
      if (memberId) message.member_id = memberId;
      submit.disabled = true;
      try {
        const result = await this._hass.callWS(message);
        this._minutes.delete(task.id);
        this._setNotice(
          this._t("card.doneComplete", { title: task.title, duration: parsed.value !== null ? this._t("card.durationSuffix", { min: parsed.value }) : "" }),
          false,
        );
        this._closeDialog();
        if (result && result.undo_token) this._startUndo(task.id, result.undo_token, task.title, "done");
        this._scheduleRefresh(0);
      } catch (err) {
        submit.disabled = false;
        error.textContent = errorText(err, this._lang());
      }
    };
    this._showDialog(
      h(
        "div",
        {},
        h("div", { class: "title", text: task.title }),
        member.element ? h("div", { class: "dialog-field" }, h("label", { text: this._t("card.member") }), member.element) : null,
        h("div", { class: "dialog-field" }, h("label", { text: this._t("card.minutesAria", { title: task.title }) }), minutes, shortcuts),
        error,
        h("div", { class: "dialog-actions" }, h("button", { type: "button", text: this._t("card.close"), onclick: () => this._closeDialog() }), submit),
      ),
    );
  }

  _openPostponeDialog(task) {
    if (this.preview) return;
    this._loadMembers();
    const activeCount = this._activeMembers().length;
    const member = this._memberSelect("postpone", this._lastMemberId);
    const date = h("input", { type: "datetime-local" });
    const error = h("p", { class: "form-error", role: "alert" });
    const submit = h("button", { type: "button", class: "primary", text: this._t("card.validate") });
    const refresh = () => {
      submit.disabled = activeCount > 0 && !member.getValue();
    };
    if (member.element) member.element.addEventListener("change", refresh);
    refresh();
    const send = async (until) => {
      const message = { type: "household_maintenance/postpone", task_id: task.id, until };
      const memberId = member.getValue();
      if (memberId) message.member_id = memberId;
      submit.disabled = true;
      try {
        const result = await this._hass.callWS(message);
        this._setNotice(this._t("card.postpone.done", { title: task.title }), false);
        this._closeDialog();
        if (result && result.undo_token) this._startUndo(task.id, result.undo_token, task.title, "postponed");
        this._scheduleRefresh(0);
      } catch (err) {
        submit.disabled = false;
        error.textContent = errorText(err, this._lang());
      }
    };
    submit.onclick = async () => {
      const value = fromLocalInput(date.value);
      if (value === undefined) {
        error.textContent = this._t("card.postpone.dateInvalid");
        return;
      }
      if (!value) {
        error.textContent = this._t("card.postpone.dateRequired");
        return;
      }
      await send(value);
    };
    const shortcut = (days, label) => h("button", { type: "button", text: label, onclick: () => send(this._shortcutUntil(task, days).toISOString()) });
    this._showDialog(
      h(
        "div",
        {},
        h("div", { class: "title", text: this._t("card.postpone.title", { title: task.title }) }),
        member.element ? h("div", { class: "dialog-field" }, h("label", { text: this._t("card.member") }), member.element) : null,
        h("div", { class: "shortcuts" }, shortcut(POSTPONE_DAYS.tomorrow, this._t("card.postpone.tomorrow")), shortcut(POSTPONE_DAYS.three_days, this._t("card.postpone.plusDays3")), shortcut(POSTPONE_DAYS.one_week, this._t("card.postpone.plusWeek"))),
        h("div", { class: "dialog-field" }, h("label", { text: this._t("card.postpone.date") }), date),
        error,
        h("div", { class: "dialog-actions" }, h("button", { type: "button", text: this._t("card.close"), onclick: () => this._closeDialog() }), submit),
      ),
    );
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

  _areaIcon(areaId) {
    const area = areaId && this._hass && this._hass.areas && this._hass.areas[areaId];
    return area && area.icon ? area.icon : "mdi:home-outline";
  }

  _postponable(task) {
    return Boolean(task.due_at) && task.status !== "done";
  }

  _row(task) {
    const show = this._config.show;
    const button = h("button", {
      type: "button",
      text: this._t("card.done"),
      "data-key": `done:${task.id}`,
      "aria-label": this._t("card.doneAria", { title: task.title }),
      onclick: () => this._openDoneDialog(task),
    });
    const area = show.area ? this._area(task) : "";
    const postpone = show.postpone && this._postponable(task)
      ? h("button", {
          type: "button",
          text: this._t("card.postpone"),
          "data-key": `postpone:${task.id}`,
          "aria-label": this._t("card.postponeAria", { title: task.title }),
          onclick: () => this._openPostponeDialog(task),
        })
      : null;
    const due = show.due ? relativeDue(this._hass, task) : "";
    const recurrence = show.recurrence ? recurrenceText(task.recurrence, this._t, this._hass) : "";
    const tags = task.tags || [];
    const nfc = tags.length
      ? h(
          "span",
          { class: "badge nfc" },
          h("ha-icon", { icon: "mdi:nfc-variant" }),
          h("span", { text: tags.length > 1 ? this._t("card.nfcBadgeCount", { n: tags.length }) : this._t("card.nfcBadge") }),
        )
      : null;
    return h(
      "li",
      { class: "task", "data-status": task.status },
      task.display_icon ? h("ha-icon", { class: "icon", icon: task.display_icon }) : null,
      h(
        "div",
        { class: "info" },
        h("div", { class: "title", text: task.title }),
        h(
          "div",
          { class: "meta" },
          show.status ? h("span", { class: "badge", text: this._t(`status.${task.status}`) || task.status }) : null,
          due ? h("span", { class: "due", text: due, title: this._t("card.dueTitle", { date: formatDate(this._hass, task.due_at) }) }) : null,
          area
            ? h(
                "span",
                { class: "badge area" },
                h("ha-icon", { icon: this._areaIcon(task.area_id) }),
                h("span", { class: "area-name", text: area, title: area }),
              )
            : null,
          show.duration && task.estimated_minutes ? h("span", { class: "duration", text: this._t("card.estimated", { min: task.estimated_minutes }) }) : null,
          show.trigger && task.trigger ? h("span", { text: this._t("card.triggerLinked", { name: cardEntityName(this._hass, task.trigger.entity_id) }) }) : null,
          nfc,
          recurrence ? h("span", { class: "recurrence", text: recurrence }) : null,
        ),
      ),
      h("span", { class: "done" }, button, postpone),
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
    this._undoBanner = h("div", { class: "undo-banner", role: "status", "aria-live": "polite" });
    this._renderUndoBanner();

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
        this._undoBanner,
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
    {
      type: "expandable",
      name: "show",
      flatten: false,
      schema: SHOW_KEYS.map((name) => ({ name, selector: { boolean: {} } })),
    },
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
      show: { ...SHOW_DEFAULTS, ...(config.show && typeof config.show === "object" ? config.show : {}) },
    };
  }

  _render() {
    if (!this._config || !this._hass) return;
    if (!this._form) {
      this._form = document.createElement("ha-form");
      this._form.addEventListener("value-changed", (ev) => this._valueChanged(ev));
      this.replaceChildren(this._form);
    }
    this._form.computeLabel = (schema) => {
      const key = SHOW_KEYS.includes(schema.name) ? `editor.show.${schema.name}` : `editor.${schema.name}`;
      return tr(this._hass, key) || schema.name;
    };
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

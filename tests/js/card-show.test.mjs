// Card 1.6.0: lighter default row and the `show` option (config validation,
// each option on/off, relative due date, visual editor).
import { test } from "node:test";
import assert from "node:assert/strict";
import { loadFrontend, hassWith, allText, findAll, CARD } from "./harness.mjs";

const NOW = new Date();
NOW.setUTCHours(12, 0, 0, 0); // same UTC day as the real clock the card reads
const at = (days) => new Date(NOW.getTime() + days * 86400000).toISOString();
const KEYS = ["status", "due", "area", "duration", "recurrence", "trigger", "postpone"];

const { sandbox, registry } = loadFrontend(CARD);
const Card = registry.get("household-maintenance-card");
const Editor = registry.get("household-maintenance-card-editor");

function hass(language = "en", locale = {}) {
  const h = hassWith({ "sensor.pump": { attributes: { friendly_name: "Pompe" } } }, { language, date_format: "DMY", ...locale });
  h.areas = { kitchen: { name: "Cuisine" } };
  return h;
}

const task = {
  id: "t1", title: "Filtre", status: "overdue", due_at: at(-3), area_id: "kitchen", estimated_minutes: 15,
  recurrence: { type: "interval", days: 7 }, trigger: { entity_id: "sensor.pump" },
};

async function render(config, t = task, language = "en") {
  const card = new Card();
  card.setConfig({ type: "custom:household-maintenance-card", ...config });
  const h = hass(language);
  h.callWS = async (m) => (m.type === "household_maintenance/list" ? { tasks: [t] } : {});
  card.hass = h;
  await card._refresh();
  card._render();
  return card;
}

const has = (card, cls) => findAll(card.shadowRoot, (n) => (n.className || "").split(" ").includes(cls)).length > 0;
const buttons = (card) => findAll(card.shadowRoot, (n) => n.tagName === "button" && n.attributes && n.attributes["data-key"]).map((n) => n.attributes["data-key"]);

test("default row: status, relative due, area, duration, both buttons; no recurrence, trigger, absolute date", async () => {
  const card = await render({});
  const text = allText(card.shadowRoot);
  assert.match(text, /Overdue/);
  assert.match(text, /\d+ d late/);
  assert.match(text, /Cuisine/);
  assert.match(text, /15 min/);
  assert.deepEqual(buttons(card), ["done:t1", "postpone:t1"]);
  assert.doesNotMatch(text, /Every 7 days/);
  assert.doesNotMatch(text, /Pompe/);
  assert.doesNotMatch(text, /Due /);
});

test("each show option hides or reveals its element", async () => {
  const probe = {
    status: (c) => has(c, "badge") && /Overdue/.test(allText(c.shadowRoot)),
    due: (c) => has(c, "due"),
    area: (c) => has(c, "area"),
    duration: (c) => has(c, "duration"),
    recurrence: (c) => /Every 7 days/.test(allText(c.shadowRoot)),
    trigger: (c) => /Pompe/.test(allText(c.shadowRoot)),
    postpone: (c) => buttons(c).includes("postpone:t1"),
  };
  for (const key of KEYS) {
    const defaultOn = { status: 1, due: 1, area: 1, duration: 1, postpone: 1 }[key] === 1;
    const flipped = await render({ show: { [key]: !defaultOn } });
    assert.equal(probe[key](flipped), !defaultOn, `${key} flipped`);
    const same = await render({ show: { [key]: defaultOn } });
    assert.equal(probe[key](same), defaultOn, `${key} unchanged`);
  }
});

test("relative due date", () => {
  const rel = (days, status = "due", language = "en", extra = {}) =>
    sandbox.relativeDue(hass(language), { status, due_at: at(days), ...extra }, NOW);
  assert.equal(rel(-3, "overdue"), "3 d late");
  assert.equal(rel(-3, "overdue", "fr"), "en retard de 3 j");
  assert.equal(rel(-1, "overdue"), "late since yesterday");
  assert.equal(rel(-1, "overdue", "fr"), "en retard depuis hier");
  assert.equal(rel(0, "due_today"), "", "no duplicate of the status pill");
  assert.match(rel(2, "upcoming"), /in 2 days?/);
  assert.match(rel(2, "upcoming", "fr"), /dans 2\s+j/);
  assert.equal(rel(14, "upcoming").includes("/"), false);
  assert.equal(rel(15, "upcoming"), sandbox.formatDate(hass(), at(15), false), "beyond 14 days: short date in the HA format");
  assert.equal(rel(5, "done"), "");
  assert.equal(sandbox.relativeDue(hass(), { status: "due", due_at: null }, NOW), "");
});

test("a task still in its ideal range never says late; overdue counts from late_at", () => {
  const rel = (task, language = "en") => sandbox.relativeDue(hass(language), task, NOW);
  assert.equal(rel({ status: "due", due_at: at(-4), late_at: at(3) }), "due 4 d ago");
  assert.equal(rel({ status: "due", due_at: at(-4), late_at: at(3) }, "fr"), "prévue il y a 4 j");
  assert.equal(rel({ status: "due", due_at: at(-1) }), "due yesterday");
  assert.equal(rel({ status: "due", due_at: at(-1) }, "fr"), "prévue hier");
  for (const language of ["en", "fr"]) {
    assert.doesNotMatch(rel({ status: "due", due_at: at(-9) }, language), /late|retard/i);
  }
  assert.equal(rel({ status: "overdue", due_at: at(-10), late_at: at(-2) }), "2 d late");
  assert.equal(rel({ status: "overdue", due_at: at(-10), late_at: at(-1) }), "late since yesterday");
  assert.equal(rel({ status: "overdue", due_at: at(-5) }), "5 d late", "falls back to due_at without late_at");
});

test("the due pill carries the absolute date as title", async () => {
  const card = await render({});
  const pill = findAll(card.shadowRoot, (n) => (n.className || "") === "due")[0];
  assert.ok(pill && /\d{2}\/\d{2}\/\d{4}/.test(pill.attributes.title || pill.title));
});

test("config validation for show", () => {
  const norm = (show) => sandbox.normalizeConfig({ show }, "en");
  assert.deepEqual({ ...norm(undefined).show }, { status: true, due: true, area: true, duration: true, recurrence: false, trigger: false, postpone: true });
  assert.equal(norm({ recurrence: true }).show.recurrence, true);
  assert.throws(() => norm({ colour: true }), /unknown key in “show”: colour/);
  assert.throws(() => norm({ area: "yes" }), /“show.area” must be a boolean/);
  assert.throws(() => norm([true]), /“show” must be an object/);
  assert.throws(() => norm("all"), /“show” must be an object/);
  assert.throws(() => sandbox.normalizeConfig({ show: { x: 1 } }, "fr"), /clé inconnue/);
});

test("visual editor exposes the seven show booleans with labels", () => {
  const editor = new Editor();
  editor.setConfig({ type: "custom:household-maintenance-card" });
  editor.hass = hass("fr");
  const section = editor._schema.find((s) => s.name === "show");
  assert.equal(section.type, "expandable");
  assert.deepEqual([...section.schema.map((s) => s.name)], KEYS);
  assert.ok(section.schema.every((s) => s.selector.boolean));
  assert.equal(editor._form.computeLabel(section), "Contenu affiché");
  assert.equal(editor._form.computeLabel(section.schema[0]), "Statut");
  assert.equal(editor._form.data.show.recurrence, false);
  let out;
  editor.addEventListener("config-changed", (ev) => (out = ev.detail.config));
  editor._valueChanged({ stopPropagation() {}, detail: { value: { ...editor._form.data, show: { ...editor._form.data.show, trigger: true } } } });
  assert.equal(out.show.trigger, true);
});

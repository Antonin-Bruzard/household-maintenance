// Node tests for the trigger display helper of the panel (no dependency).
import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import vm from "node:vm";
import { fileURLToPath } from "node:url";

const here = path.dirname(fileURLToPath(import.meta.url));

function loadPanel() {
  const registry = new Map();
  const context = {
    HTMLElement: class {},
    customElements: {
      get: (name) => registry.get(name),
      define: (name, cls) => registry.set(name, cls),
    },
    document: { createElement: (tag) => ({ tagName: tag, addEventListener() {} }) },
    window: null,
    Intl,
    Date,
    Number,
    String,
    Object,
    Array,
    JSON,
    Math,
    setTimeout,
    clearTimeout,
    setInterval,
    clearInterval,
    console,
  };
  context.window = context;
  vm.createContext(context);
  const source = fs.readFileSync(
    path.join(here, "..", "..", "custom_components", "household_maintenance", "frontend", "panel.js"),
    "utf8",
  );
  vm.runInContext(source, context);
  return context;
}

const hass = { locale: { language: "fr", time_zone: "UTC" }, config: { time_zone: "UTC" } };
const messages = {
  "trigger.waiting": "En attente",
  "trigger.unavailable": "Entité indisponible",
  "trigger.cycleSince": "Cycle en cours depuis {time}",
  "trigger.lastFired": "Dernier déclenchement : {date}",
};
const t = (key, params) => {
  let text = messages[key] || key;
  for (const [name, value] of Object.entries(params || {})) text = text.split(`{${name}}`).join(String(value));
  return text;
};

test("an idle trigger shows waiting and the last trigger date", () => {
  const panel = loadPanel();
  const text = panel.triggerStateText(
    {
      trigger: { type: "state", entity_id: "input_boolean.wake", to: "on" },
      trigger_state: { phase: "idle", since: null, last_fired_at: "2026-12-02T10:30:00+00:00", unavailable: false },
    },
    t,
    hass,
  );
  assert.match(text, /En attente/);
  assert.match(text, /Dernier déclenchement/);
});

test("a running cycle shows its start time", () => {
  const panel = loadPanel();
  const text = panel.triggerStateText(
    {
      trigger: { type: "cycle_end", entity_id: "sensor.washer_power" },
      trigger_state: { phase: "started", since: "2026-12-02T10:30:00+00:00", last_fired_at: null, unavailable: false },
    },
    t,
    hass,
  );
  assert.match(text, /Cycle en cours depuis/);
  assert.doesNotMatch(text, /En attente/);
});

test("an unavailable entity replaces the running state", () => {
  const panel = loadPanel();
  const text = panel.triggerStateText(
    {
      trigger: { type: "cycle_end", entity_id: "sensor.washer_power" },
      trigger_state: { phase: "started", since: "2026-12-02T10:30:00+00:00", last_fired_at: null, unavailable: true },
    },
    t,
    hass,
  );
  assert.match(text, /Entité indisponible/);
});

test("a task without a trigger renders no trigger state", () => {
  const panel = loadPanel();
  assert.equal(panel.triggerStateText({ trigger: null }, t, hass), "");
});

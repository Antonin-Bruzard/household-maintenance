// Notification section and cycle settings of the task form (no dependency).
import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import vm from "node:vm";
import { PANEL } from "./harness.mjs";

function loadPanel() {
  const registry = new Map();
  const node = (tag) => ({
    tagName: tag,
    children: [],
    attributes: {},
    value: "",
    checked: false,
    hidden: false,
    setAttribute(name, value) { this.attributes[name] = value; },
    addEventListener() {},
    append(...nodes) { this.children.push(...nodes); },
  });
  const context = {
    HTMLElement: class {},
    customElements: { get: (name) => registry.get(name), define: (name, cls) => registry.set(name, cls) },
    document: { createElement: node, createTextNode: (text) => ({ text }) },
    Intl,
    console,
  };
  context.window = context;
  vm.createContext(context);
  vm.runInContext(fs.readFileSync(PANEL, "utf8"), context);
  const Panel = registry.get("household-maintenance-panel");
  const panel = Object.create(Panel.prototype);
  panel._t = (key) => key;
  panel._hass = {
    devices: {
      a: { id: "a", name: "Phone A", identifiers: [["mobile_app", "x"]] },
      b: { id: "b", name: "Hub", identifiers: [["zha", "y"]] },
    },
  };
  return { context, panel };
}

const plain = (value) => JSON.parse(JSON.stringify(value));

test("only companion app devices are offered", () => {
  const { panel } = loadPanel();
  assert.deepEqual(plain(panel._mobileDevices()), [{ id: "a", name: "Phone A" }]);
});

test("a task without notification stays without one", () => {
  const { panel } = loadPanel();
  assert.equal(panel._notifyControls(null).getNotify(), null);
});

test("saved overrides are sent back unchanged", () => {
  const { panel } = loadPanel();
  const saved = { enabled: true, devices: ["a", "gone"], title: "T", message: "M", channel: "C", home_only: false };
  assert.deepEqual(plain(panel._notifyControls(saved).getNotify()), saved);
});

test("a running cycle shows the pass counter", () => {
  const { context } = loadPanel();
  const t = (key, params) => (params && params.total ? `${key} ${params.count}/${params.total}` : key);
  const task = {
    trigger: { type: "cycle_end", end_count: 2 },
    trigger_state: { phase: "started", since: "2026-12-09T10:00:00+00:00", end_passes: 1 },
  };
  const hass = { locale: { language: "fr" }, config: { time_zone: "UTC" } };
  assert.match(context.triggerStateText(task, t, hass), /trigger\.passes 1\/2/);
});

test("a finished cycle shows its result until the next one", () => {
  const { context } = loadPanel();
  const t = (key, params) => (params && params.total ? `${key} ${params.count}/${params.total}` : key);
  const hass = { locale: { language: "fr" }, config: { time_zone: "UTC" } };
  const text = (reason, count) =>
    context.triggerStateText(
      {
        trigger: { type: "cycle_end", end_count: 2 },
        trigger_state: { phase: "idle", last_cycle: { ended_at: "2026-12-09T10:00:00+00:00", end_passes: count, reason } },
      },
      t,
      hass,
    );
  assert.equal(text("end", 2), "trigger.done – trigger.donePasses 2/2");
  assert.equal(text("max_minutes", 1), "trigger.doneMax – trigger.donePasses 1/2");
});

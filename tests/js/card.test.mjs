import { test } from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import vm from "node:vm";
import { fileURLToPath } from "node:url";

const here = path.dirname(fileURLToPath(import.meta.url));
const FRONTEND = path.resolve(here, "..", "..", "custom_components", "household_maintenance", "frontend");
const CARD = path.join(FRONTEND, "household-maintenance-card.js");
const PANEL = path.join(FRONTEND, "panel.js");

// ---------------------------------------------------------------------------
// Minimal DOM shim. The card and the panel are plain scripts (no build, no
// network — A14 / S8) that talk to `document`, `customElements`, `HTMLElement`
// and the WebSocket `hass`. This reproduces just enough of that surface to run
// a real render under `node --test`.
// ---------------------------------------------------------------------------

class FakeEvent {
  constructor(type, init = {}) {
    this.type = type;
    Object.assign(this, init);
    this.defaultPrevented = false;
    this.button = 0;
  }
  preventDefault() {
    this.defaultPrevented = true;
  }
  stopPropagation() {}
}

class FakeNode {
  constructor(tagName) {
    this.tagName = tagName;
    this.children = [];
    this.parentNode = null;
    this.dataset = {};
    this.style = {};
    this.attributes = {};
    this._listeners = {};
    this.className = "";
    this.value = "";
    this.checked = false;
    this.disabled = false;
    this.hidden = false;
    this.id = "";
    this.required = false;
    this.readOnly = false;
    this.type = "";
    this._text = "";
  }
  addEventListener(type, fn) {
    (this._listeners[type] ||= []).push(fn);
  }
  removeEventListener(type, fn) {
    const list = this._listeners[type] || [];
    const index = list.indexOf(fn);
    if (index !== -1) list.splice(index, 1);
  }
  dispatchEvent(ev) {
    for (const fn of (this._listeners[ev.type] || []).slice()) fn(ev);
    return !ev.defaultPrevented;
  }
  setAttribute(name, value) {
    this.attributes[name] = String(value);
  }
  getAttribute(name) {
    return this.attributes[name];
  }
  removeAttribute(name) {
    delete this.attributes[name];
  }
  append(...nodes) {
    for (const node of nodes.flat(Infinity)) {
      if (node === null || node === undefined || node === false) continue;
      node.parentNode = this;
      this.children.push(node);
    }
  }
  appendChild(node) {
    this.append(node);
    return node;
  }
  replaceChildren(...nodes) {
    this.children = [];
    this.append(...nodes);
  }
  get textContent() {
    if (this._text) return this._text;
    return this.children.map((child) => child.textContent).join("");
  }
  set textContent(value) {
    this._text = String(value);
    this.children = [];
  }
  get firstChild() {
    return this.children[0] || null;
  }
  focus() {}
  select() {}
  click() {
    for (const fn of (this._listeners.click || []).slice()) {
      fn(new FakeEvent("click", { target: this }));
    }
  }
  querySelector() {
    return null;
  }
}

class FakeShadowRoot extends FakeNode {
  constructor() {
    super("#shadow-root");
    this.activeElement = null;
  }
}

class FakeHTMLElement extends FakeNode {
  constructor() {
    super("htmlelement");
  }
  attachShadow() {
    this.shadowRoot = new FakeShadowRoot();
    return this.shadowRoot;
  }
}

// Loads one frontend script into a fresh VM context that provides the DOM
// shim and the Node host timers the scripts schedule on.
function loadFrontend(file) {
  const source = fs.readFileSync(file, "utf8");
  const registry = new Map();
  const sandbox = {
    setTimeout,
    clearTimeout,
    setInterval,
    clearInterval,
    console,
    CSS: { escape: (value) => String(value) },
    CustomEvent: FakeEvent,
    HTMLElement: FakeHTMLElement,
    customElements: {
      get: (name) => registry.get(name),
      define: (name, cls) => {
        if (registry.has(name)) throw new Error(`already defined: ${name}`);
        registry.set(name, cls);
      },
    },
    document: { createElement: (tag) => new FakeNode(tag), execCommand: () => false },
    navigator: {},
    history: { pushState() {} },
  };
  sandbox.window = sandbox;
  sandbox.dispatchEvent = () => true;
  vm.createContext(sandbox);
  vm.runInContext(source, sandbox, { filename: file });
  return { sandbox, registry };
}

function sampleTasks() {
  return [
    { id: "1", title: "Vidange", status: "overdue", recurrence: { type: "interval", days: 1 } },
    { id: "2", title: "Test fumée", status: "due_today", recurrence: { type: "once" } },
    { id: "3", title: "Filtre", status: "upcoming", recurrence: { type: "triggered" } },
    {
      id: "4",
      title: "Tonte",
      status: "overdue",
      recurrence: { type: "weekly", weekdays: [1], every_weeks: 1, time: "09:00" },
    },
  ];
}

function sampleHass(tasks) {
  return {
    locale: { language: "en" },
    user: { id: "u1", name: "User", is_admin: false },
    areas: {},
    states: {},
    callWS: async (message) => {
      if (message.type === "household_maintenance/list") return { tasks };
      if (message.type === "household_maintenance/catalog") return { templates: [] };
      return {};
    },
  };
}

function collectText(node, out = []) {
  if (node === null || typeof node !== "object") return out;
  if (node._text) out.push(node._text);
  for (const child of node.children || []) collectText(child, out);
  return out;
}

test("the card renders every recurrence type without throwing", async () => {
  const { registry } = loadFrontend(CARD);
  const Card = registry.get("household-maintenance-card");
  const tasks = sampleTasks();

  const card = new Card();
  card.setConfig({ limit: 20 });
  card.hass = sampleHass(tasks);
  await card._refresh();

  const text = collectText(card.shadowRoot).join(" ");
  assert.ok(!text.includes("Loading…"), "card must not stay on Loading…");
  assert.ok(!text.includes("Chargement…"), "card must not stay on Chargement…");
  for (const task of tasks) {
    assert.ok(text.includes(task.title), `missing task title ${task.title}`);
  }
});

test("the panel renders every recurrence type without throwing", async () => {
  const { registry } = loadFrontend(PANEL);
  const Panel = registry.get("household-maintenance-panel");
  const tasks = sampleTasks();

  const panel = new Panel();
  panel.hass = sampleHass(tasks);
  await panel._refresh();

  const text = collectText(panel.shadowRoot).join(" ");
  for (const task of tasks) {
    assert.ok(text.includes(task.title), `missing task title ${task.title}`);
  }
});

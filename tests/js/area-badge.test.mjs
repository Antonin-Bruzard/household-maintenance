// Node tests for the area ("pièce") pill on the task row: the panel and the
// card render the area as a `.badge.area` pill (icon + name, `mdi:home-outline`
// fallback, "No area" muted pill when the task has no area), remove the area
// from the meta line, and keep the status pill.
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
    for (const fn of (this._listeners.click || []).slice()) fn(new FakeEvent("click", { target: this }));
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

function hassWith({ tasks, areas }) {
  return {
    locale: { language: "en", time_zone: "UTC" },
    config: { time_zone: "UTC" },
    user: { id: "u1", name: "User", is_admin: false },
    areas: areas || {},
    states: {},
    callWS: async (message) => {
      if (message.type === "household_maintenance/list") return { tasks: tasks || [] };
      if (message.type === "household_maintenance/catalog") return { templates: [] };
      return {};
    },
  };
}

function findAll(node, predicate, out = []) {
  if (node === null || typeof node !== "object") return out;
  if (predicate(node)) out.push(node);
  for (const child of node.children || []) findAll(child, predicate, out);
  return out;
}

function areaBadges(root) {
  return findAll(root, (n) => typeof n.className === "string" && n.className.includes("badge area"));
}

function areaNames(root) {
  return findAll(root, (n) => n.className === "area-name");
}

const taskWithArea = { id: "1", title: "Vidange", status: "due", area_id: "kitchen", recurrence: { type: "interval", days: 1 } };
const taskNoArea = { id: "2", title: "Filtre", status: "due", recurrence: { type: "interval", days: 7 } };

// ---- Panel ----------------------------------------------------------------

test("panel: area badge shows the area name and its icon", async () => {
  const { registry } = loadFrontend(PANEL);
  const Panel = registry.get("household-maintenance-panel");
  const areas = { kitchen: { area_id: "kitchen", name: "Kitchen", icon: "mdi:stove" } };
  const panel = new Panel();
  panel.hass = hassWith({ tasks: [taskWithArea], areas });
  await panel._refresh();

  const badges = areaBadges(panel.shadowRoot);
  assert.equal(badges.length, 1, "one area badge must be rendered");
  const icon = findAll(badges[0], (n) => n.tagName === "ha-icon")[0];
  assert.ok(icon, "the area icon must be rendered");
  assert.equal(icon.getAttribute("icon"), "mdi:stove");
  const name = areaNames(badges[0])[0];
  assert.equal(name._text, "Kitchen");
  assert.equal(name.getAttribute("title"), "Kitchen");
});

test("panel: area without an icon falls back to mdi:home-outline", async () => {
  const { registry } = loadFrontend(PANEL);
  const Panel = registry.get("household-maintenance-panel");
  const areas = { garage: { area_id: "garage", name: "Garage" } };
  const panel = new Panel();
  panel.hass = hassWith({ tasks: [{ ...taskWithArea, area_id: "garage" }], areas });
  await panel._refresh();

  const badge = areaBadges(panel.shadowRoot)[0];
  const icon = findAll(badge, (n) => n.tagName === "ha-icon")[0];
  assert.ok(icon, "a fallback icon must be rendered");
  assert.equal(icon.getAttribute("icon"), "mdi:home-outline");
});

test("panel: a task without an area shows a muted No area pill without an icon", async () => {
  const { registry } = loadFrontend(PANEL);
  const Panel = registry.get("household-maintenance-panel");
  const panel = new Panel();
  panel.hass = hassWith({ tasks: [taskNoArea] });
  await panel._refresh();

  const badges = areaBadges(panel.shadowRoot);
  assert.equal(badges.length, 1);
  assert.ok(badges[0].className.includes("no-area"), "the no-area pill must be muted");
  assert.equal(findAll(badges[0], (n) => n.tagName === "ha-icon").length, 0, "no icon for a missing area");
  assert.equal(areaNames(badges[0])[0]._text, "No area");
});

test("panel: the area is no longer a plain meta list item", async () => {
  const { registry } = loadFrontend(PANEL);
  const Panel = registry.get("household-maintenance-panel");
  const areas = { kitchen: { area_id: "kitchen", name: "Kitchen", icon: "mdi:stove" } };
  const panel = new Panel();
  panel.hass = hassWith({ tasks: [taskWithArea], areas });
  await panel._refresh();

  const metaItems = findAll(panel.shadowRoot, (n) => n.tagName === "li" && n._text === "Kitchen");
  assert.equal(metaItems.length, 0, "the area must not appear as a plain meta item");
});

test("panel: the status pill is still rendered alongside the area pill", async () => {
  const { registry } = loadFrontend(PANEL);
  const Panel = registry.get("household-maintenance-panel");
  const areas = { kitchen: { area_id: "kitchen", name: "Kitchen", icon: "mdi:stove" } };
  const panel = new Panel();
  panel.hass = hassWith({ tasks: [taskWithArea], areas });
  await panel._refresh();

  const status = findAll(panel.shadowRoot, (n) => n.className === "badge" && n._text === "To do");
  assert.equal(status.length, 1, "the status pill must be rendered");
});

// ---- Card ----------------------------------------------------------------

test("card: area badge shows the area name and its icon", async () => {
  const { registry } = loadFrontend(CARD);
  const Card = registry.get("household-maintenance-card");
  const areas = { kitchen: { area_id: "kitchen", name: "Kitchen", icon: "mdi:stove" } };
  const card = new Card();
  card.setConfig({ limit: 20 });
  card.hass = hassWith({ tasks: [taskWithArea], areas });
  await card._refresh();

  const badges = areaBadges(card.shadowRoot);
  assert.equal(badges.length, 1, "one area badge must be rendered");
  const icon = findAll(badges[0], (n) => n.tagName === "ha-icon")[0];
  assert.equal(icon.getAttribute("icon"), "mdi:stove");
  assert.equal(areaNames(badges[0])[0]._text, "Kitchen");
});

test("card: area without an icon falls back to mdi:home-outline", async () => {
  const { registry } = loadFrontend(CARD);
  const Card = registry.get("household-maintenance-card");
  const areas = { garage: { area_id: "garage", name: "Garage" } };
  const card = new Card();
  card.setConfig({ limit: 20 });
  card.hass = hassWith({ tasks: [{ ...taskWithArea, area_id: "garage" }], areas });
  await card._refresh();

  const badge = areaBadges(card.shadowRoot)[0];
  const icon = findAll(badge, (n) => n.tagName === "ha-icon")[0];
  assert.equal(icon.getAttribute("icon"), "mdi:home-outline");
});

test("card: a task without an area renders no area pill", async () => {
  const { registry } = loadFrontend(CARD);
  const Card = registry.get("household-maintenance-card");
  const card = new Card();
  card.setConfig({ limit: 20 });
  card.hass = hassWith({ tasks: [taskNoArea] });
  await card._refresh();

  assert.equal(areaBadges(card.shadowRoot).length, 0, "no area pill when the task has no area");
});

test("card: the area is no longer a plain meta text and the status pill remains", async () => {
  const { registry } = loadFrontend(CARD);
  const Card = registry.get("household-maintenance-card");
  const areas = { kitchen: { area_id: "kitchen", name: "Kitchen", icon: "mdi:stove" } };
  const card = new Card();
  card.setConfig({ limit: 20 });
  card.hass = hassWith({ tasks: [taskWithArea], areas });
  await card._refresh();

  const plainArea = findAll(card.shadowRoot, (n) => n.tagName === "span" && n._text === "Kitchen" && n.className === "");
  assert.equal(plainArea.length, 0, "the area must not appear as a bare meta span");
  const status = findAll(card.shadowRoot, (n) => n.className === "badge" && n._text === "To do");
  assert.equal(status.length, 1, "the status pill must be rendered");
});

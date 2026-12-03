// Node tests for the member selection tiles (card and panel): avatar / icon /
// initial fallback, click + keyboard selection, the change event and the
// disabled Validate button when nothing is selected.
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
    this.tabIndex = 0;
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

function hassWith(states) {
  return {
    locale: { language: "en", time_zone: "UTC" },
    config: { time_zone: "UTC" },
    user: { id: "u1", name: "User", is_admin: true },
    areas: {},
    states: states || {},
    callWS: async () => ({}),
  };
}

function findAll(node, predicate, out = []) {
  if (node === null || typeof node !== "object") return out;
  if (predicate(node)) out.push(node);
  for (const child of node.children || []) findAll(child, predicate, out);
  return out;
}

function radios(root) {
  return findAll(root, (n) => n.getAttribute && n.getAttribute("role") === "radio");
}

function members() {
  return [
    { id: "m1", name: "Alice", icon: null, color: "#e91e63", person_entity_id: "person.alice", archived: false },
    { id: "m2", name: "Bob", icon: "mdi:broom", color: null, person_entity_id: null, archived: false },
    { id: "m3", name: "Carol", icon: null, color: null, person_entity_id: null, archived: false },
    { id: "m4", name: "Dave", icon: null, color: null, person_entity_id: null, archived: true },
  ];
}

test("card renders one tile per active member in order", () => {
  const { registry } = loadFrontend(CARD);
  const Card = registry.get("household-maintenance-card");
  const card = new Card();
  card._members = members();
  card._hass = hassWith();
  const m = card._memberSelect("done", null);
  assert.ok(m.element, "a radiogroup must be present");
  assert.equal(m.element.getAttribute("role"), "radiogroup");
  assert.equal(m.activeCount, 3, "archived members are excluded");
  const tiles = radios(m.element);
  assert.equal(tiles.length, 3, "one tile per active member");
  const names = findAll(m.element, (n) => n.className === "member-tile-name").map((n) => n._text);
  assert.deepEqual(names, ["Alice", "Bob", "Carol"]);
});

test("panel renders the same tiles", () => {
  const { registry } = loadFrontend(PANEL);
  const Panel = registry.get("household-maintenance-panel");
  const panel = new Panel();
  panel._members = members();
  panel._hass = hassWith();
  const m = panel._memberSelect("done", null);
  assert.equal(m.element.getAttribute("role"), "radiogroup");
  assert.equal(radios(m.element).length, 3);
});

test("avatar wins when the person has entity_picture", () => {
  const { registry } = loadFrontend(CARD);
  const Card = registry.get("household-maintenance-card");
  const card = new Card();
  card._members = members();
  card._hass = hassWith({ "person.alice": { attributes: { entity_picture: "/local/alice.jpg" } } });
  const m = card._memberSelect("done", null);
  const alice = radios(m.element)[0];
  const img = findAll(alice, (n) => n.tagName === "img")[0];
  assert.ok(img, "an img must be used for the avatar");
  assert.equal(img.getAttribute("src"), "/local/alice.jpg");
  assert.equal(findAll(alice, (n) => n.tagName === "ha-icon").length, 0, "no icon when avatar exists");
});

test("a non-http/js entity_picture is rejected and falls back to initial", () => {
  const { registry } = loadFrontend(CARD);
  const Card = registry.get("household-maintenance-card");
  const card = new Card();
  card._members = members();
  card._hass = hassWith({ "person.alice": { attributes: { entity_picture: "javascript:alert(1)" } } });
  const m = card._memberSelect("done", null);
  const alice = radios(m.element)[0];
  assert.equal(findAll(alice, (n) => n.tagName === "img").length, 0, "unsafe src must be rejected");
  const initial = findAll(alice, (n) => n.className === "member-tile-initial")[0];
  assert.equal(initial._text, "A");
});

test("icon fallback when there is no avatar", () => {
  const { registry } = loadFrontend(PANEL);
  const Panel = registry.get("household-maintenance-panel");
  const panel = new Panel();
  panel._members = members();
  panel._hass = hassWith();
  const m = panel._memberSelect("done", null);
  const bob = radios(m.element)[1];
  const icon = findAll(bob, (n) => n.tagName === "ha-icon")[0];
  assert.ok(icon, "the icon must be shown");
  assert.equal(icon.getAttribute("icon"), "mdi:broom");
});

test("initial fallback when there is no avatar and no icon", () => {
  const { registry } = loadFrontend(CARD);
  const Card = registry.get("household-maintenance-card");
  const card = new Card();
  card._members = members();
  card._hass = hassWith();
  const m = card._memberSelect("done", null);
  const carol = radios(m.element)[2];
  const initial = findAll(carol, (n) => n.className === "member-tile-initial")[0];
  assert.equal(initial._text, "C");
});

test("avatar onerror falls back to the icon", () => {
  const { registry } = loadFrontend(CARD);
  const Card = registry.get("household-maintenance-card");
  const card = new Card();
  const withIcon = [{ id: "m1", name: "Alice", icon: "mdi:face", color: null, person_entity_id: "person.alice", archived: false }];
  card._members = withIcon;
  card._hass = hassWith({ "person.alice": { attributes: { entity_picture: "/local/alice.jpg" } } });
  const m = card._memberSelect("done", null);
  const alice = radios(m.element)[0];
  const img = findAll(alice, (n) => n.tagName === "img")[0];
  img.dispatchEvent(new FakeEvent("error"));
  const icon = findAll(alice, (n) => n.tagName === "ha-icon")[0];
  assert.ok(icon, "the icon must appear after the image fails");
  assert.equal(icon.getAttribute("icon"), "mdi:face");
});

test("clicking a tile selects it, emits change and getValue returns it", () => {
  const { registry } = loadFrontend(CARD);
  const Card = registry.get("household-maintenance-card");
  const card = new Card();
  card._members = members();
  card._hass = hassWith();
  const m = card._memberSelect("done", null);
  assert.equal(m.getValue(), null, "no selection by default");
  let changed = 0;
  m.element.addEventListener("change", () => changed++);
  const tiles = radios(m.element);
  tiles[1].click();
  assert.equal(m.getValue(), "m2");
  assert.equal(changed, 1, "a change event must be emitted");
  assert.equal(tiles[1].getAttribute("aria-checked"), "true");
  assert.equal(tiles[0].getAttribute("aria-checked"), "false");
});

test("keyboard selection via Enter updates getValue", () => {
  const { registry } = loadFrontend(PANEL);
  const Panel = registry.get("household-maintenance-panel");
  const panel = new Panel();
  panel._members = members();
  panel._hass = hassWith();
  const m = panel._memberSelect("done", null);
  const tiles = radios(m.element);
  tiles[0].dispatchEvent(new FakeEvent("keydown", { key: "Enter" }));
  assert.equal(m.getValue(), "m1");
  assert.equal(tiles[0].getAttribute("aria-checked"), "true");
});

test("arrow keys move the roving focus without selecting", () => {
  const { registry } = loadFrontend(CARD);
  const Card = registry.get("household-maintenance-card");
  const card = new Card();
  card._members = members();
  card._hass = hassWith();
  const m = card._memberSelect("done", null);
  const tiles = radios(m.element);
  tiles[0].dispatchEvent(new FakeEvent("keydown", { key: "ArrowRight" }));
  assert.equal(m.getValue(), null, "arrow navigation alone does not select");
  assert.equal(tiles[1].tabIndex, 0, "focus moves to the next tile");
});

test("last member is preselected", () => {
  const { registry } = loadFrontend(CARD);
  const Card = registry.get("household-maintenance-card");
  const card = new Card();
  card._members = members();
  card._hass = hassWith();
  const m = card._memberSelect("done", "m2");
  const tiles = radios(m.element);
  assert.equal(m.getValue(), "m2");
  assert.equal(tiles[1].getAttribute("aria-checked"), "true");
  assert.equal(tiles[1].tabIndex, 0);
});

test("no active members returns a null element", () => {
  const { registry } = loadFrontend(PANEL);
  const Panel = registry.get("household-maintenance-panel");
  const panel = new Panel();
  panel._members = [];
  panel._hass = hassWith();
  const m = panel._memberSelect("done", null);
  assert.equal(m.element, null);
  assert.equal(m.activeCount, 0);
  assert.equal(m.getValue(), null);
});

test("Validate stays disabled until a tile is selected", () => {
  const { registry } = loadFrontend(PANEL);
  const Panel = registry.get("household-maintenance-panel");
  const panel = new Panel();
  panel.hass = hassWith();
  panel._members = members();
  panel._lastMemberId = null;
  panel._minutes = new Map();
  panel._openDoneDialog({ id: "9", title: "Task", display_icon: "mdi:broom" });
  const validate = findAll(panel._dialog, (n) => n.tagName === "button" && n._text === "Validate")[0];
  assert.ok(validate, "the Validate button must be present");
  assert.equal(validate.disabled, true, "Validate is disabled without a selection");
  radios(panel._dialog)[0].click();
  assert.equal(validate.disabled, false, "Validate is enabled once a tile is selected");
  if (panel._stop) panel._stop();
});

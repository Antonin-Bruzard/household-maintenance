// Node tests for the standalone undo banner (1.5.1 fix). After a "Fait" or a
// postpone, the task leaves the active list (the card filters it out, the
// panel no longer returns it), yet the "Annuler (N s)" button must stay visible
// in a banner independent of the task rows, send the right undo_token, and
// expire after 60 seconds (fake clock by rewinding the deadline).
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
    let result;
    for (const fn of (this._listeners.click || []).slice()) result = fn(new FakeEvent("click", { target: this }));
    return result;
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
    confirm: () => true,
  };
  sandbox.window = sandbox;
  sandbox.dispatchEvent = () => true;
  vm.createContext(sandbox);
  vm.runInContext(source, sandbox, { filename: file });
  return { sandbox, registry };
}

function makeHass(getTasks, opts = {}) {
  const calls = [];
  const hass = {
    locale: { language: "en", time_zone: "UTC" },
    config: { time_zone: "UTC" },
    user: { id: "u1", name: "User", is_admin: opts.admin ?? false },
    areas: {},
    states: {},
    callWS: async (message) => {
      calls.push(message);
      if (message.type === "household_maintenance/list") return { tasks: getTasks() };
      if (message.type === "household_maintenance/catalog") return { templates: [] };
      if (message.type === "household_maintenance/members") {
        return { members: opts.members || [], last_member_id: opts.lastMemberId || null };
      }
      if (message.type === "household_maintenance/complete") return { id: message.task_id, undo_token: "tok-complete" };
      if (message.type === "household_maintenance/postpone") return { id: message.task_id, undo_token: "tok-postpone" };
      if (message.type === "household_maintenance/undo") return { id: message.task_id };
      return {};
    },
  };
  return { hass, calls };
}

function findAll(node, predicate, out = []) {
  if (node === null || typeof node !== "object") return out;
  if (predicate(node)) out.push(node);
  for (const child of node.children || []) findAll(child, predicate, out);
  return out;
}

function findByText(root, text) {
  return findAll(root, (n) => n._text === text);
}

function collectText(node, out = []) {
  if (node === null || typeof node !== "object") return out;
  if (node._text) out.push(node._text);
  for (const child of node.children || []) collectText(child, out);
  return out;
}

function cleanup(component) {
  if (component._stop) component._stop();
  if (component._undoTicker) {
    clearInterval(component._undoTicker);
    component._undoTicker = null;
  }
  if (component._undoTokens) component._undoTokens.clear();
  clearTimeout(component._noticeTimer);
  clearTimeout(component._debounce);
}

function findUndoButton(root) {
  return findAll(root, (n) => n.tagName === "button" && /Undo/.test(n._text || ""))[0] || null;
}

test("panel: the undo banner survives the task leaving the list and sends the token", async () => {
  const { registry } = loadFrontend(PANEL);
  const Panel = registry.get("household-maintenance-panel");
  let tasks = [{ id: "1", title: "Overdue", status: "overdue", display_icon: "mdi:broom", recurrence: { type: "interval", days: 1 } }];
  const { hass, calls } = makeHass(() => tasks);
  const panel = new Panel();
  panel.hass = hass;
  await panel._refresh();

  panel._openDoneDialog({ id: "1", title: "Overdue", display_icon: "mdi:broom" });
  const validate = findByText(panel._dialog, "Validate")[0];
  assert.ok(validate, "the Fait dialog Validate button must be present");
  await validate.onclick();

  tasks = [];
  await panel._refresh();

  const listText = collectText(panel._list).join(" ");
  assert.ok(!listText.includes("Overdue"), "the completed task must leave the list");

  const undoButton = findUndoButton(panel.shadowRoot);
  assert.ok(undoButton, "the undo button must remain in the banner after the task leaves the list");

  await undoButton.click();
  const undo = calls.find((c) => c.type === "household_maintenance/undo");
  assert.ok(undo, "an undo command must be sent");
  assert.equal(undo.undo_token, "tok-complete");
  assert.ok(!panel._undoTokens.has("1"), "the undo entry must be removed after the click");
  cleanup(panel);
});

test("panel: the undo entry expires after 60 seconds", async () => {
  const { registry } = loadFrontend(PANEL);
  const Panel = registry.get("household-maintenance-panel");
  const { hass } = makeHass(() => []);
  const panel = new Panel();
  panel.hass = hass;
  await panel._refresh();

  panel._startUndo("1", "tok1", "Overdue", "done");
  panel.isConnected = true;
  assert.ok(panel._undoTokens.has("1"));
  assert.ok(findUndoButton(panel.shadowRoot), "the undo banner must render the button");

  panel._undoTokens.get("1").deadline = Date.now() - 1;
  panel._tickUndo();

  assert.ok(!panel._undoTokens.has("1"), "the undo entry must disappear after 60 s");
  assert.equal(findUndoButton(panel.shadowRoot), null, "the undo button must leave the banner after expiry");
  cleanup(panel);
});

test("card: the undo banner survives the task leaving the list and sends the token", async () => {
  const { registry } = loadFrontend(CARD);
  const Card = registry.get("household-maintenance-card");
  let tasks = [{ id: "1", title: "Overdue", status: "overdue", display_icon: "mdi:broom", recurrence: { type: "interval", days: 1 } }];
  const { hass, calls } = makeHass(() => tasks);
  const card = new Card();
  card.setConfig({ limit: 20 });
  card.hass = hass;
  await card._refresh();

  card._openDoneDialog({ id: "1", title: "Overdue", display_icon: "mdi:broom" });
  const validate = findByText(card._dialog, "Validate")[0];
  assert.ok(validate, "the Fait dialog Validate button must be present");
  await validate.onclick();

  tasks = [];
  await card._refresh();

  const cardText = collectText(card.shadowRoot).join(" ");
  assert.equal(findByText(card.shadowRoot, "Done").length, 0, "the completed task must leave the card list (no Done button)");
  assert.ok(cardText.includes("Nothing to do soon."), "the card must show its empty state");

  const undoButton = findUndoButton(card.shadowRoot);
  assert.ok(undoButton, "the undo button must remain in the banner after the task leaves the card");

  await undoButton.click();
  const undo = calls.find((c) => c.type === "household_maintenance/undo");
  assert.ok(undo, "an undo command must be sent");
  assert.equal(undo.undo_token, "tok-complete");
  assert.ok(!card._undoTokens.has("1"), "the undo entry must be removed after the click");
  cleanup(card);
});

test("card: the undo entry expires after 60 seconds", async () => {
  const { registry } = loadFrontend(CARD);
  const Card = registry.get("household-maintenance-card");
  const { hass } = makeHass(() => []);
  const card = new Card();
  card.setConfig({ limit: 20 });
  card.hass = hass;
  await card._refresh();

  card._startUndo("1", "tok1", "Overdue", "done");
  card.isConnected = true;
  assert.ok(card._undoTokens.has("1"));
  assert.ok(findUndoButton(card.shadowRoot), "the undo banner must render the button");

  card._undoTokens.get("1").deadline = Date.now() - 1;
  card._tickUndo();

  assert.ok(!card._undoTokens.has("1"), "the undo entry must disappear after 60 s");
  assert.equal(findUndoButton(card.shadowRoot), null, "the undo button must leave the banner after expiry");
  cleanup(card);
});

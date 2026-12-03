// Node tests for the Lot B UX features of the panel and card (no dependency):
// "due" status + display icon rendering, the Fait popup (member selection and
// required member_id), the 60-second undo, the postpone shortcuts and the
// Members tab commands.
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

function loadFrontend(file, extra = {}) {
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
    ...extra,
  };
  sandbox.window = sandbox;
  sandbox.dispatchEvent = () => true;
  vm.createContext(sandbox);
  vm.runInContext(source, sandbox, { filename: file });
  return { sandbox, registry };
}

function makeHass(tasks, opts = {}) {
  const calls = [];
  const hass = {
    locale: { language: "en", time_zone: "UTC" },
    config: { time_zone: "UTC" },
    user: { id: "u1", name: "User", is_admin: opts.admin ?? false },
    areas: {},
    states: {},
    callWS: async (message) => {
      calls.push(message);
      if (message.type === "household_maintenance/list") return { tasks };
      if (message.type === "household_maintenance/catalog") return { templates: [] };
      if (message.type === "household_maintenance/members") {
        return { members: opts.members || [], last_member_id: opts.lastMemberId || null };
      }
      if (message.type === "household_maintenance/complete") return { id: message.task_id, undo_token: "tok-complete" };
      if (message.type === "household_maintenance/postpone") return { id: message.task_id, undo_token: "tok-postpone" };
      if (message.type === "household_maintenance/undo") return { id: message.task_id };
      if (message.type === "household_maintenance/member_create") return { id: "m-new", name: message.name, archived: false };
      if (message.type === "household_maintenance/member_archive") return { id: message.member_id, archived: true };
      return {};
    },
  };
  return { hass, calls };
}

function sampleTasks() {
  return [
    { id: "1", title: "Overdue", status: "overdue", display_icon: "mdi:broom", recurrence: { type: "interval", days: 1 } },
    { id: "2", title: "Due today", status: "due_today", display_icon: "mdi:smoke-detector", recurrence: { type: "once" } },
    { id: "3", title: "Due window", status: "due", display_icon: "mdi:vacuum", grace_days: 3, late_at: "2026-12-05T00:00:00+00:00", due_at: "2026-12-02T00:00:00+00:00", recurrence: { type: "interval", days: 7 } },
    { id: "4", title: "Upcoming", status: "upcoming", display_icon: "mdi:bed", recurrence: { type: "triggered" } },
  ];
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

test("the panel renders every status including due and display icons", async () => {
  const { registry } = loadFrontend(PANEL);
  const Panel = registry.get("household-maintenance-panel");
  const { hass } = makeHass(sampleTasks());
  const panel = new Panel();
  panel.hass = hass;
  await panel._refresh();
  const text = collectText(panel.shadowRoot).join(" ");
  for (const task of sampleTasks()) assert.ok(text.includes(task.title), `missing ${task.title}`);
  assert.ok(text.includes("To do"), "the due status label must be present");
});

test("the card renders the due status without throwing", async () => {
  const { registry } = loadFrontend(CARD);
  const Card = registry.get("household-maintenance-card");
  const { hass } = makeHass(sampleTasks());
  const card = new Card();
  card.setConfig({ limit: 20, statuses: ["overdue", "due_today", "due", "upcoming"] });
  card.hass = hass;
  await card._refresh();
  const text = collectText(card.shadowRoot).join(" ");
  assert.ok(text.includes("Due window"), "the due task must be rendered");
});

test("the Fait popup preselects last_member_id and validates with member_id", async () => {
  const { registry } = loadFrontend(PANEL);
  const Panel = registry.get("household-maintenance-panel");
  const members = [{ id: "m1", name: "Alice", icon: null, color: null, person_entity_id: null, archived: false }];
  const { hass, calls } = makeHass(sampleTasks(), { members, lastMemberId: "m1" });
  const panel = new Panel();
  panel.hass = hass;
  panel._members = members;
  panel._lastMemberId = "m1";

  panel._openDoneDialog({ id: "9", title: "Task", display_icon: "mdi:broom" });

  const radios = findAll(panel._dialog, (n) => n.getAttribute("role") === "radio");
  assert.ok(radios.length === 1, "one member tile must be present");
  assert.equal(radios[0].getAttribute("aria-checked"), "true", "last_member_id must be preselected");

  const validate = findByText(panel._dialog, "Validate")[0];
  assert.ok(validate, "the Validate button must be present");
  assert.equal(validate.disabled, false, "Validate is enabled once a member is selected");
  await validate.onclick();

  const complete = calls.find((c) => c.type === "household_maintenance/complete");
  assert.ok(complete, "a complete command must be sent");
  assert.equal(complete.member_id, "m1");
  assert.equal(complete.task_id, "9");
  cleanup(panel);
});

test("without active members the Fait popup has no selector and sends no member_id", async () => {
  const { registry } = loadFrontend(PANEL);
  const Panel = registry.get("household-maintenance-panel");
  const { hass, calls } = makeHass(sampleTasks(), { members: [] });
  const panel = new Panel();
  panel.hass = hass;
  panel._members = [];
  panel._lastMemberId = null;

  panel._openDoneDialog({ id: "9", title: "Task", display_icon: "mdi:broom" });

  const selects = findAll(panel._dialog, (n) => n.tagName === "select");
  assert.equal(selects.length, 0, "no member selector when no active member exists");
  const radios = findAll(panel._dialog, (n) => n.getAttribute("role") === "radio");
  assert.equal(radios.length, 0, "no member tile when no active member exists");

  const validate = findByText(panel._dialog, "Validate")[0];
  assert.equal(validate.disabled, false);
  await validate.onclick();

  const complete = calls.find((c) => c.type === "household_maintenance/complete");
  assert.ok(complete);
  assert.equal(complete.member_id, undefined, "no member_id must be sent without members");
  cleanup(panel);
});

test("the undo button appears with the token, sends undo and expires after 60 s", async () => {
  const { registry } = loadFrontend(PANEL);
  const Panel = registry.get("household-maintenance-panel");
  const { hass, calls } = makeHass(sampleTasks());
  const panel = new Panel();
  panel.hass = hass;
  await panel._refresh();

  panel._startUndo("1", "tok1", "Overdue", "done");
  assert.ok(panel._undoTokens.has("1"));
  assert.ok(panel._undoSecondsLeft("1") > 0 && panel._undoSecondsLeft("1") <= 60);

  panel._renderList();
  const undoButton = findAll(panel.shadowRoot, (n) => n.tagName === "button" && /Undo/.test(n._text || ""))[0];
  assert.ok(undoButton, "the undo button must be rendered");

  panel._undoTokens.get("1").deadline = Date.now() - 1;
  panel._tickUndo();
  assert.ok(!panel._undoTokens.has("1"), "the undo entry must disappear after 60 s");

  panel._startUndo("1", "tok2", "Overdue", "done");
  panel._renderList();
  const undoButton2 = findAll(panel.shadowRoot, (n) => n.tagName === "button" && /Undo/.test(n._text || ""))[0];
  await undoButton2.click();

  const undo = calls.find((c) => c.type === "household_maintenance/undo");
  assert.ok(undo, "an undo command must be sent");
  assert.equal(undo.undo_token, "tok2");
  cleanup(panel);
});

test("each postpone shortcut produces the right until", async () => {
  const { registry } = loadFrontend(PANEL);
  const Panel = registry.get("household-maintenance-panel");
  const panel = new Panel();
  panel.hass = makeHass([]).hass;

  const task = { id: "1", due_at: "2026-12-02T18:30:00+00:00" };
  const now = new Date();
  const due = new Date(task.due_at);
  for (const days of [1, 3, 7]) {
    const until = panel._shortcutUntil(task, days);
    const expected = new Date(now.getFullYear(), now.getMonth(), now.getDate() + days, due.getHours(), due.getMinutes(), 0, 0);
    assert.equal(until.getTime(), expected.getTime(), `+${days} days shortcut`);
  }
});

test("postponing sends the postpone command with the until date", async () => {
  const { registry } = loadFrontend(PANEL);
  const Panel = registry.get("household-maintenance-panel");
  const members = [{ id: "m1", name: "Alice", icon: null, color: null, person_entity_id: null, archived: false }];
  const { hass, calls } = makeHass(sampleTasks(), { members, lastMemberId: "m1" });
  const panel = new Panel();
  panel.hass = hass;
  panel._members = members;
  panel._lastMemberId = "m1";

  panel._openPostponeDialog({ id: "3", title: "Due window", due_at: "2026-12-02T18:30:00+00:00" });
  const tomorrow = findByText(panel._dialog, "Tomorrow")[0];
  assert.ok(tomorrow, "the Tomorrow shortcut must be present");
  await tomorrow.click();

  const postpone = calls.find((c) => c.type === "household_maintenance/postpone");
  assert.ok(postpone, "a postpone command must be sent");
  assert.equal(postpone.member_id, "m1");
  assert.ok(postpone.until, "an until date must be sent");
  cleanup(panel);
});

test("the Members tab create and archive send the right commands", async () => {
  const { registry } = loadFrontend(PANEL);
  const Panel = registry.get("household-maintenance-panel");
  const { hass, calls } = makeHass([], { admin: true });
  const panel = new Panel();
  panel.hass = hass;
  panel._members = [];

  panel._openMemberForm(null);
  const nameInput = findAll(panel._dialog, (n) => n.tagName === "input" && n.attributes.name === "name")[0];
  assert.ok(nameInput, "the member name input must be present");
  nameInput.value = "Alice";
  const form = findAll(panel._dialog, (n) => n.tagName === "form")[0];
  assert.ok(form, "the member form must be present");
  await form._listeners.submit[0](new FakeEvent("submit"));

  const create = calls.find((c) => c.type === "household_maintenance/member_create");
  assert.ok(create, "a member_create command must be sent");
  assert.equal(create.name, "Alice");

  panel._members = [{ id: "m-new", name: "Alice", icon: null, color: null, person_entity_id: null, archived: false }];
  panel._renderMembers();
  const archive = findAll(panel.shadowRoot, (n) => n.tagName === "button" && n._text === "Archive")[0];
  assert.ok(archive, "the archive button must be present");
  await archive.click();

  const archiveCall = calls.find((c) => c.type === "household_maintenance/member_archive");
  assert.ok(archiveCall, "a member_archive command must be sent");
  assert.equal(archiveCall.member_id, "m-new");
  cleanup(panel);
});

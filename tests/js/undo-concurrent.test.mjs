// Node test for chaining actions during the 60 s undo window (1.7.1 fix).
// While an undo banner is visible, its one-second tick must only refresh the
// banner. It must never rebuild the card/panel DOM or close the "Fait" and
// "Reporter" dialogs, otherwise a second task cannot be validated or
// postponed until the first undo expires.
import { test } from "node:test";
import assert from "node:assert/strict";
import { loadFrontend, CARD, PANEL, findAll } from "./harness.mjs";

function makeHass() {
  const calls = [];
  const hass = {
    locale: { language: "en", time_zone: "UTC" },
    config: { time_zone: "UTC" },
    user: { id: "u1", name: "User", is_admin: false },
    areas: {},
    states: {},
    callWS: async (message) => {
      calls.push(message);
      if (message.type === "household_maintenance/list") return { tasks: [] };
      if (message.type === "household_maintenance/catalog") return { templates: [] };
      if (message.type === "household_maintenance/members") return { members: [], last_member_id: null };
      if (message.type === "household_maintenance/complete") {
        return { id: message.task_id, undo_token: `tok-complete-${message.task_id}` };
      }
      if (message.type === "household_maintenance/postpone") {
        return { id: message.task_id, undo_token: `tok-postpone-${message.task_id}` };
      }
      if (message.type === "household_maintenance/undo") return { id: message.task_id };
      return {};
    },
  };
  return { hass, calls };
}

function dialogNodes(root) {
  return findAll(root, (n) => n.tagName === "dialog");
}

function findByText(root, text) {
  return findAll(root, (n) => n._text === text)[0] || null;
}

function findButton(root, text) {
  return findAll(root, (n) => n.tagName === "button" && n._text === text)[0] || null;
}

function undoButtons(root) {
  return findAll(root, (n) => n.tagName === "button" && /Undo/.test(n._text || ""));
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

test("card: a tick keeps the open Fait dialog and lets a second task be validated", async () => {
  const { registry } = loadFrontend(CARD);
  const Card = registry.get("household-maintenance-card");
  const { hass, calls } = makeHass();
  const card = new Card();
  card.setConfig({ limit: 20 });
  card.hass = hass;
  await card._refresh();
  card.isConnected = true;

  card._startUndo("1", "tok1", "Task one", "done");
  card._openDoneDialog({ id: "2", title: "Task two", display_icon: "mdi:broom" });
  assert.equal(dialogNodes(card.shadowRoot).length, 1, "the Fait dialog must be attached");

  card._tickUndo();
  card._tickUndo();

  assert.equal(dialogNodes(card.shadowRoot).length, 1, "the undo tick must not detach the open Fait dialog");
  const validate = findByText(card.shadowRoot, "Validate");
  assert.ok(validate, "the Validate button must stay reachable during the undo window");
  await validate.onclick();

  const complete = calls.find((c) => c.type === "household_maintenance/complete" && c.task_id === "2");
  assert.ok(complete, "validating a second task must send its complete command");
  assert.equal(undoButtons(card.shadowRoot).length, 2, "both undos must appear in the banner");
  assert.ok(card._undoTokens.has("1") && card._undoTokens.has("2"), "each task keeps its own undo entry");
  cleanup(card);
});

test("card: a tick keeps the open Reporter dialog and lets a second task be postponed", async () => {
  const { registry } = loadFrontend(CARD);
  const Card = registry.get("household-maintenance-card");
  const { hass, calls } = makeHass();
  const card = new Card();
  card.setConfig({ limit: 20 });
  card.hass = hass;
  await card._refresh();
  card.isConnected = true;

  card._startUndo("1", "tok1", "Task one", "done");
  card._openPostponeDialog({ id: "2", title: "Task two", due_at: "2026-12-12T18:00:00+00:00" });
  assert.equal(dialogNodes(card.shadowRoot).length, 1, "the Reporter dialog must be attached");

  card._tickUndo();
  card._tickUndo();

  assert.equal(dialogNodes(card.shadowRoot).length, 1, "the undo tick must not detach the open Reporter dialog");
  const tomorrow = findButton(card.shadowRoot, "Tomorrow");
  assert.ok(tomorrow, "the postpone shortcut must stay reachable during the undo window");
  await tomorrow._listeners.click[0]();

  const postpone = calls.find((c) => c.type === "household_maintenance/postpone" && c.task_id === "2");
  assert.ok(postpone, "postponing a second task must send its postpone command");
  assert.equal(undoButtons(card.shadowRoot).length, 2, "both undos must appear in the banner");
  cleanup(card);
});

test("panel: a tick keeps the open Fait dialog and lets a second task be validated", async () => {
  const { registry } = loadFrontend(PANEL);
  const Panel = registry.get("household-maintenance-panel");
  const { hass, calls } = makeHass();
  const panel = new Panel();
  panel.hass = hass;
  await panel._refresh();
  panel.isConnected = true;

  panel._startUndo("1", "tok1", "Task one", "done");
  panel._openDoneDialog({ id: "2", title: "Task two", display_icon: "mdi:broom" });
  assert.equal(dialogNodes(panel.shadowRoot).length, 1, "the Fait dialog must be attached");

  panel._tickUndo();
  panel._tickUndo();

  assert.equal(dialogNodes(panel.shadowRoot).length, 1, "the undo tick must not detach the open Fait dialog");
  const validate = findByText(panel.shadowRoot, "Validate");
  assert.ok(validate, "the Validate button must stay reachable during the undo window");
  await validate.onclick();

  const complete = calls.find((c) => c.type === "household_maintenance/complete" && c.task_id === "2");
  assert.ok(complete, "validating a second task must send its complete command");
  assert.equal(undoButtons(panel.shadowRoot).length, 2, "both undos must appear in the banner");
  cleanup(panel);
});

test("panel: a tick keeps the open Reporter dialog and lets a second task be postponed", async () => {
  const { registry } = loadFrontend(PANEL);
  const Panel = registry.get("household-maintenance-panel");
  const { hass, calls } = makeHass();
  const panel = new Panel();
  panel.hass = hass;
  await panel._refresh();
  panel.isConnected = true;

  panel._startUndo("1", "tok1", "Task one", "done");
  panel._openPostponeDialog({ id: "2", title: "Task two", due_at: "2026-12-12T18:00:00+00:00" });
  assert.equal(dialogNodes(panel.shadowRoot).length, 1, "the Reporter dialog must be attached");

  panel._tickUndo();
  panel._tickUndo();

  assert.equal(dialogNodes(panel.shadowRoot).length, 1, "the undo tick must not detach the open Reporter dialog");
  const tomorrow = findButton(panel.shadowRoot, "Tomorrow");
  assert.ok(tomorrow, "the postpone shortcut must stay reachable during the undo window");
  await tomorrow._listeners.click[0]();

  const postpone = calls.find((c) => c.type === "household_maintenance/postpone" && c.task_id === "2");
  assert.ok(postpone, "postponing a second task must send its postpone command");
  assert.equal(undoButtons(panel.shadowRoot).length, 2, "both undos must appear in the banner");
  cleanup(panel);
});

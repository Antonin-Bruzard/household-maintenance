// A rendered view must never show the literal text "null", "undefined",
// "[object …]" or "NaN". The fake DOM follows the real one: append(null) and
// replaceChildren(null) write the text "null". Optional fields are null here.
import { test } from "node:test";
import assert from "node:assert/strict";
import { loadFrontend, hassWith, allText, CARD, PANEL } from "./harness.mjs";

const BAD = /\bnull\b|\bundefined\b|\[object|\bNaN\b/;

function check(label, root) {
  const text = allText(root);
  const match = text.match(BAD);
  assert.ok(!match, `${label} renders "${match && match[0]}" in:\n${text.slice(Math.max(0, text.search(BAD) - 80), text.search(BAD) + 80)}`);
}

const members = [
  { id: "m1", name: "Alice", icon: null, color: null, person_entity_id: null, archived: false },
  { id: "m2", name: "Bob", icon: null, color: null, person_entity_id: null, archived: false },
];
const archivedMember = { id: "m3", name: "Dave", icon: null, color: null, person_entity_id: null, archived: true };

function task(overrides = {}) {
  return {
    id: "t1", title: "Filtre", description: null, status: "due", area_id: null, assignees: [], due_at: null,
    late_at: null, last_completed_at: null, estimated_minutes: null, display_icon: null, icon: null, trigger: null,
    template_id: null, grace_days: 0, advance_notice_days: 7, effort: "low", concrete_risk: false,
    recurrence: { type: "interval", days: 7 }, history: [], ...overrides,
  };
}

const tasks = [
  task(),
  task({ id: "t2", recurrence: { type: "once" } }),
  task({ id: "t3", recurrence: { type: "triggered" }, status: "dormant" }),
  task({ id: "t4", recurrence: { type: "weekly", weekdays: [1], every_weeks: 1, time: "08:00" } }),
];
const template = {
  id: "tpl", revision: 1, retired: false, category: "kitchen", room_kinds: [], icon: null, trigger_hint: null,
  frequency: null, active: [], recommendations: { why: null, steps: [], materials: [], precautions: [] }, sources: [],
  defaults: { title: "Modèle", description: null, recurrence: { type: "interval", days: 30 }, advance_notice_days: 7, estimated_minutes: null, effort: "low", concrete_risk: false },
};

function hassFor(memberList, extra = {}) {
  const hass = hassWith({}, extra.locale);
  hass.callWS = async (message) => {
    if (message.type === "household_maintenance/list") return { tasks };
    if (message.type === "household_maintenance/catalog") return { templates: [template] };
    if (message.type === "household_maintenance/members") return { members: memberList, last_member_id: null };
    if (message.type === "config/auth/list") return [{ id: "u1", name: "User", is_active: true, system_generated: false }];
    return {};
  };
  return hass;
}

async function newPanel(memberList = members) {
  const { registry } = loadFrontend(PANEL);
  const panel = new (registry.get("household-maintenance-panel"))();
  panel.hass = hassFor(memberList);
  await panel._refresh();
  panel._members = memberList;
  panel._catalog = [template];
  panel._catalogLoaded = true;
  return panel;
}

for (const [label, memberList] of [["no archived member", members], ["with an archived member", [...members, archivedMember]]]) {
  test(`panel members tab (${label}) shows no null`, async () => {
    const panel = await newPanel(memberList);
    panel._tab = "members";
    panel._renderTab();
    check("members tab", panel._membersSection);
  });
}

test("panel task list, details, catalog and forms show no null", async () => {
  const panel = await newPanel();
  check("list", panel.shadowRoot);
  for (const t of tasks) panel._expanded.add(t.id);
  panel._renderList();
  check("expanded details", panel.shadowRoot);
  panel._tab = "catalog";
  panel._renderTab();
  check("catalog", panel._catalogSection);
  panel._catalogSelected.add(template.id);
  panel._openGroupActivation();
  check("group activation", panel._dialog);
  panel._openActivation(template);
  check("activation form", panel._dialog);
  for (const t of [null, ...tasks]) {
    panel._openForm(t);
    check(`task form ${t ? t.id : "new"}`, panel._dialog);
  }
  for (const m of [null, ...members]) {
    panel._openMemberForm(m);
    check(`member form ${m ? m.id : "new"}`, panel._dialog);
  }
  panel._openDoneDialog(tasks[0]);
  check("done dialog", panel._dialog);
  panel._openPostponeDialog(tasks[0]);
  check("postpone dialog", panel._dialog);
  if (panel._stop) panel._stop();
});

test("card list and dialogs show no null", async () => {
  const { registry } = loadFrontend(CARD);
  const card = new (registry.get("household-maintenance-card"))();
  card.setConfig({ type: "custom:household-maintenance-card" });
  card.hass = hassFor(members);
  await card._refresh();
  card._members = members;
  card._render();
  check("card", card.shadowRoot);
  card._openDoneDialog(tasks[0]);
  check("card done dialog", card.shadowRoot);
  card._openPostponeDialog(tasks[0]);
  check("card postpone dialog", card.shadowRoot);
});

// NFC tag editor and badge in the panel (no dependency).
import test from "node:test";
import assert from "node:assert/strict";
import { PANEL, loadFrontend, hassWith, findAll, allText } from "./harness.mjs";

const plain = (value) => JSON.parse(JSON.stringify(value));

function makePanel(tags) {
  const { sandbox, registry } = loadFrontend(PANEL);
  const Panel = registry.get("household-maintenance-panel");
  const panel = new Panel();
  panel._hass = hassWith({}, { language: "fr" });
  panel._t = (key, params) => sandbox.tr(panel._hass, key, params);
  panel._tags = tags;
  panel._tagsLoaded = true;
  return { panel, sandbox };
}

test("a task with tags shows the NFC badge, singular or counted", () => {
  const { panel } = makePanel([]);
  const task = { id: "1", title: "Sortir", status: "due", display_icon: "mdi:broom", recurrence: { type: "interval", days: 1 }, tags: ["T1"] };
  const one = panel._taskItem(task, new Map());
  assert.match(allText(one), /NFC/);
  assert.equal(findAll(one, (n) => n.tagName === "ha-icon" && n.attributes.icon === "mdi:nfc-variant").length, 1);
  const two = panel._taskItem({ ...task, tags: ["T1", "T2"] }, new Map());
  assert.match(allText(two), /NFC ×2/);
});

test("unknown linked tags stay removable and nothing is sent before save", () => {
  const { panel } = makePanel([{ id: "T1", name: "Cuisine" }]);
  const control = panel._tagControls(["T1", "gone"], () => {});
  const text = allText(control.section);
  assert.match(text, /Cuisine/);
  assert.match(text, /Tag inconnu/);
  assert.deepEqual(plain(control.getTags()), ["T1", "gone"]);
  const remove = findAll(control.section, (n) => n.tagName === "button" && n.attributes["aria-label"] && String(n.attributes["aria-label"]).includes("Cuisine"))[0];
  assert.ok(remove);
  remove.click();
  assert.deepEqual(plain(control.getTags()), ["gone"]);
});

test("scan to link adds the next scanned tag and shows the success message", async () => {
  const { panel } = makePanel([{ id: "T1", name: "Cuisine" }, { id: "T2", name: "Entrée" }]);
  panel._hass.callWS = async (message) => {
    if (message.type === "household_maintenance/scan_tag") return { tag_id: "T2" };
    return {};
  };
  const control = panel._tagControls([], () => {});
  const scan = findAll(control.section, (n) => n.tagName === "button" && n._text === "Scanner pour lier")[0];
  assert.ok(scan);
  scan.click();
  await new Promise((resolve) => setTimeout(resolve, 0));
  assert.deepEqual(plain(control.getTags()), ["T2"]);
  assert.match(allText(control.section), /Tag « Entrée » ajouté à la tâche\./);
});

test("a scan timeout shows no tag scanned and a retry button", async () => {
  const { panel } = makePanel([]);
  panel._hass.callWS = async () => ({ tag_id: null });
  const control = panel._tagControls([], () => {});
  const scan = findAll(control.section, (n) => n.tagName === "button" && n._text === "Scanner pour lier")[0];
  scan.click();
  await new Promise((resolve) => setTimeout(resolve, 0));
  assert.deepEqual(plain(control.getTags()), []);
  assert.match(allText(control.section), /Aucun tag scanné\./);
  assert.ok(findAll(control.section, (n) => n.tagName === "button" && n._text === "Réessayer").length === 1);
});

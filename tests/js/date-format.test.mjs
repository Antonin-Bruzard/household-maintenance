// Dates follow the Home Assistant profile: hass.locale.date_format
// (language | system | DMY | MDY | YMD) and hass.locale.time_format
// (language | system | 12 | 24), in the HA time zone.
import { test } from "node:test";
import assert from "node:assert/strict";
import { loadFrontend, hassWith, allText, CARD, PANEL } from "./harness.mjs";

const NOON = "2026-12-03T14:05:00+00:00";
const MORNING = "2026-12-03T09:05:00+00:00";

function hass(locale) {
  return hassWith({}, { time_zone: "server", ...locale });
}

for (const [name, file] of [["panel", PANEL], ["card", CARD]]) {
  const { sandbox } = loadFrontend(file);
  sandbox.navigator = { language: "en-GB" };
  const fmt = (locale, value = NOON, withTime = true) => sandbox.formatDate(hass(locale), value, withTime);

  test(`${name}: explicit date formats use two-digit day and month, four-digit year and "/"`, () => {
    assert.equal(fmt({ date_format: "DMY" }, NOON, false), "03/12/2026");
    assert.equal(fmt({ date_format: "MDY" }, NOON, false), "12/03/2026");
    assert.equal(fmt({ date_format: "YMD" }, NOON, false), "2026/12/03");
    assert.equal(fmt({ date_format: "DMY", language: "en" }, NOON, false), "03/12/2026");
  });

  test(`${name}: "language" uses the numeric format of the HA language, "system" the browser's`, () => {
    assert.equal(fmt({ date_format: "language", language: "fr" }, NOON, false), "03/12/2026");
    assert.equal(fmt({ date_format: "language", language: "en" }, NOON, false), "12/03/2026");
    assert.equal(fmt({ language: "fr" }, NOON, false), "03/12/2026", "missing preference means language");
    assert.equal(fmt({ date_format: "system", language: "en" }, NOON, false), "03/12/2026", "browser is en-GB");
    sandbox.navigator = { language: "en-US" };
    assert.equal(fmt({ date_format: "system", language: "fr" }, NOON, false), "12/03/2026");
    sandbox.navigator = { language: "en-GB" };
  });

  test(`${name}: time format 24 h, 12 h, language and system`, () => {
    assert.equal(fmt({ time_format: "24", date_format: "DMY" }), "03/12/2026 14:05");
    assert.equal(fmt({ time_format: "24", date_format: "DMY" }, MORNING), "03/12/2026 09:05");
    assert.equal(fmt({ time_format: "12", date_format: "DMY" }), "03/12/2026 2:05 PM");
    assert.equal(fmt({ time_format: "12", date_format: "DMY" }, MORNING), "03/12/2026 9:05 AM");
    assert.equal(fmt({ time_format: "language", date_format: "DMY", language: "fr" }), "03/12/2026 14:05");
    assert.equal(fmt({ time_format: "language", date_format: "DMY", language: "en" }), "03/12/2026 2:05 PM");
    assert.equal(fmt({ time_format: "system", date_format: "DMY", language: "en" }), "03/12/2026 14:05");
  });

  test(`${name}: the HA time zone is kept`, () => {
    const h = hass({ date_format: "DMY", time_format: "24", time_zone: "server" });
    h.config.time_zone = "Asia/Tokyo";
    assert.equal(sandbox.formatDate(h, "2026-12-03T20:30:00+00:00"), "04/12/2026 05:30");
  });

  test(`${name}: empty and invalid values`, () => {
    assert.equal(sandbox.formatDate(hass({}), null), "");
    assert.equal(sandbox.formatDate(hass({}), "nope"), "nope");
  });
}

test("panel list and detail render dates in the profile format", async () => {
  const { registry } = loadFrontend(PANEL);
  const panel = new (registry.get("household-maintenance-panel"))();
  const task = {
    id: "t1", title: "Filtre", status: "due", due_at: NOON, last_completed_at: MORNING, late_at: NOON,
    recurrence: { type: "interval", days: 7 }, history: [],
  };
  const h = hass({ date_format: "DMY", time_format: "24", language: "fr" });
  h.callWS = async (m) => (m.type === "household_maintenance/list" ? { tasks: [task] } : {});
  panel.hass = h;
  await panel._refresh();
  panel._expanded.add("t1");
  panel._renderList();
  const text = allText(panel.shadowRoot);
  assert.match(text, /03\/12\/2026 14:05/);
  assert.match(text, /03\/12\/2026 09:05/);
  assert.doesNotMatch(text, /déc\./);
});

test("card due pill title holds the absolute due date in the profile format", async () => {
  const { registry, sandbox } = loadFrontend(CARD);
  const card = new (registry.get("household-maintenance-card"))();
  card.setConfig({ type: "custom:household-maintenance-card" });
  const due = new Date(Date.now() - 3 * 86400000).toISOString();
  const task = { id: "t1", title: "Filtre", status: "overdue", due_at: due, recurrence: { type: "interval", days: 7 } };
  const h = hass({ date_format: "MDY", time_format: "12", language: "en" });
  h.callWS = async (m) => (m.type === "household_maintenance/list" ? { tasks: [task] } : {});
  card.hass = h;
  await card._refresh();
  card._render();
  const expected = sandbox.formatDate(h, due);
  assert.match(expected, /^\d\d\/\d\d\/\d{4} \d{1,2}:\d\d [AP]M$/);
  assert.ok(allText(card.shadowRoot).includes(`Due: ${expected}`));
});

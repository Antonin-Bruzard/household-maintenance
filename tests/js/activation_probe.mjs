// Probe for tests/test_activation_contract.py (not a test file).
// Reads public catalog templates (JSON, stdin), opens the activation dialog of
// each one in the panel, submits it with defaults, and prints the exact WS
// messages the panel emits as JSON ({template_id, message|error}).
import { loadFrontend, hassWith, findAll, PANEL } from "./harness.mjs";

const templates = JSON.parse(await new Promise((resolve) => {
  let data = "";
  process.stdin.on("data", (chunk) => (data += chunk));
  process.stdin.on("end", () => resolve(data));
}));

const results = [];
for (const template of templates) {
  const { registry } = loadFrontend(PANEL);
  const Panel = registry.get("household-maintenance-panel");
  const panel = new Panel();
  const sent = [];
  const hass = hassWith();
  hass.callWS = async (message) => {
    if (message.type === "config/auth/list") return [];
    sent.push(message);
    return { tasks: [] };
  };
  panel.hass = hass;
  panel._users = [];
  panel._catalog = [{ ...template, active: [] }];
  try {
    panel._openActivation(panel._catalog[0]);
    const form = panel._dialog.children[0];
    const monday = findAll(form, (n) => (n.name === "weekdays" || (n.getAttribute && n.getAttribute("name") === "weekdays")) && String(n.value ?? n.getAttribute("value")) === "1")[0];
    if (monday) monday.checked = true;
    const ev = { type: "submit", preventDefault() {}, defaultPrevented: false };
    for (const fn of form._listeners.submit || []) await fn(ev);
    results.push({ template_id: template.id, messages: sent.filter((m) => m.type === "household_maintenance/activate") });
  } catch (err) {
    results.push({ template_id: template.id, error: String(err && err.message ? err.message : err) });
  }
  if (panel._stop) panel._stop();
}
process.stdout.write(JSON.stringify(results));
process.exit(0);

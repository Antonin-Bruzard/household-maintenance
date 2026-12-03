// Members tab: each row shows the member avatar (HA person picture > icon in a
// coloured circle > initial), like the selection tiles.
import { test } from "node:test";
import assert from "node:assert/strict";
import { loadFrontend, hassWith, findAll, PANEL } from "./harness.mjs";

function rows(panel, list) {
  panel._members = list;
  panel._hass = hassWith({ "person.alice": { attributes: { entity_picture: "/local/alice.jpg" } } });
  panel._tab = "members";
  panel._renderMembers();
  return findAll(panel._membersList, (n) => typeof n.className === "string" && n.className.startsWith("member-row"));
}

test("members list shows picture, icon and initial avatars", () => {
  const { registry } = loadFrontend(PANEL);
  const panel = new (registry.get("household-maintenance-panel"))();
  panel._membersList = panel.shadowRoot;
  const list = rows(panel, [
    { id: "m1", name: "Alice", icon: "mdi:face", color: "#e91e63", person_entity_id: "person.alice", archived: false },
    { id: "m2", name: "Bob", icon: "mdi:broom", color: null, person_entity_id: null, archived: false },
    { id: "m3", name: "Carol", icon: null, color: null, person_entity_id: null, archived: false },
  ]);
  assert.equal(list.length, 3);
  const img = findAll(list[0], (n) => n.tagName === "img")[0];
  assert.ok(img, "picture when the person has one");
  assert.equal(img.getAttribute("src"), "/local/alice.jpg");
  assert.equal(findAll(list[1], (n) => n.tagName === "ha-icon")[0].getAttribute("icon"), "mdi:broom");
  assert.equal(findAll(list[2], (n) => n.className === "member-tile-initial")[0]._text, "C");
});

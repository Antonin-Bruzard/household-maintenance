"""Contract of the Lovelace card: card picker entry, visual editor, options.

The card script runs in Node with a minimal browser stub, so the tests check
what Home Assistant actually reads from it without a browser or a network.
"""
from __future__ import annotations

import asyncio
import importlib
import json
import shutil
import subprocess
import sys
import textwrap
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
COMPONENT = ROOT / "custom_components" / "household_maintenance"
CARD = COMPONENT / "frontend" / "household-maintenance-card.js"

# Loads the card into a VM context with stubbed browser globals, runs the
# probe and prints its result as JSON. Function declarations of the script
# (normalizeConfig, filterTasks) are globals of that context.
NODE_HARNESS = textwrap.dedent(
    """
    const fs = require("fs");
    const vm = require("vm");
    const registry = new Map();
    const context = {
      HTMLElement: class {},
      CustomEvent: class { constructor(type, init) { this.type = type; Object.assign(this, init); } },
      customElements: {
        get: (name) => registry.get(name),
        define: (name, cls) => {
          if (registry.has(name)) throw new Error(`already defined: ${name}`);
          registry.set(name, cls);
        },
      },
      document: { createElement: (tag) => ({ tagName: tag }) },
      setTimeout, clearTimeout, setInterval, clearInterval,
    };
    context.window = context;
    vm.createContext(context);
    const source = fs.readFileSync(process.argv[1], "utf8");
    const loads = Number(process.argv[3] || 1);
    vm.runInContext(source, context);
    // Later loads get their own scope, like a second ES module in a browser.
    for (let i = 1; i < loads; i += 1) vm.runInContext(`(function () {\\n${source}\\n})();`, context);
    const probe = new Function("ctx", "registry", process.argv[2]);
    process.stdout.write(JSON.stringify(probe(context, registry)));
    """
)


@unittest.skipUnless(shutil.which("node"), "node is required for the card contract")
class CardContractTest(unittest.TestCase):
    def run_card(self, probe: str, loads: int = 1):
        result = subprocess.run(
            ["node", "-e", NODE_HARNESS, str(CARD), probe, str(loads)],
            check=True,
            capture_output=True,
            encoding="utf-8",
        )
        return json.loads(result.stdout)

    def normalize(self, config: object):
        return self.run_card(
            f"""
            try {{ return {{ config: ctx.normalizeConfig({json.dumps(config)}) }}; }}
            catch (err) {{ return {{ error: err.message }}; }}
            """
        )

    def test_card_picker_entry_has_a_preview_and_documentation(self) -> None:
        cards = self.run_card("return ctx.customCards;")

        self.assertEqual(len(cards), 1)
        self.assertEqual(cards[0]["type"], "household-maintenance-card")
        self.assertEqual(cards[0]["name"], "Household Maintenance")
        self.assertIs(cards[0]["preview"], True)
        self.assertTrue(cards[0]["documentationURL"].startswith("https://github.com/"))

    def test_loading_the_script_twice_is_harmless(self) -> None:
        # The integration loads the card with add_extra_js_url; a leftover manual
        # Lovelace resource loads it again.
        cards = self.run_card("return ctx.customCards.length;", loads=2)

        self.assertEqual(cards, 1)

    def test_stub_config_and_editor_element(self) -> None:
        result = self.run_card(
            """
            const card = registry.get("household-maintenance-card");
            return {
              stub: card.getStubConfig(),
              editor: card.getConfigElement().tagName,
              editorDefined: typeof registry.get("household-maintenance-card-editor"),
            };
            """
        )

        self.assertEqual(
            result["stub"],
            {"limit": 3, "title": "Maintenance", "statuses": ["overdue", "due_today", "due", "upcoming"], "areas": []},
        )
        self.assertEqual(result["editor"], "household-maintenance-card-editor")
        self.assertEqual(result["editorDefined"], "function")

    def test_editor_uses_ha_form_and_emits_config_changed(self) -> None:
        source = CARD.read_text(encoding="utf-8")
        editor = source.split("class HouseholdMaintenanceCardEditor", 1)[1]

        self.assertIn('createElement("ha-form")', editor)
        self.assertIn('"config-changed"', editor)
        self.assertIn("area: { multiple: true }", source)
        self.assertNotIn("innerHTML", source)
        self.assertNotIn("fetch(", source)
        self.assertNotIn("import ", source)

    def test_editor_change_keeps_unknown_keys_and_an_empty_title(self) -> None:
        result = self.run_card(
            """
            const Editor = registry.get("household-maintenance-card-editor");
            const editor = new Editor();
            const events = [];
            editor.dispatchEvent = (ev) => events.push(ev.detail.config);
            editor.setConfig = function (config) { this._config = { ...config }; };
            editor.setConfig({ type: "custom:household-maintenance-card", limit: 5 });
            editor._valueChanged({
              stopPropagation() {},
              detail: { value: { title: undefined, limit: 4, statuses: ["overdue"], areas: ["cuisine"] } },
            });
            return events;
            """
        )

        self.assertEqual(
            result,
            [{"type": "custom:household-maintenance-card", "limit": 4, "title": "", "statuses": ["overdue"], "areas": ["cuisine"]}],
        )

    def test_existing_limit_only_config_still_works(self) -> None:
        result = self.normalize({"type": "custom:household-maintenance-card", "limit": 5})

        self.assertEqual(
            result["config"],
            {
                "type": "custom:household-maintenance-card",
                "limit": 5,
                "title": "Maintenance",
                "statuses": ["overdue", "due_today", "due", "upcoming"],
                "areas": [],
                "show": {
                    "status": True, "due": True, "area": True, "duration": True,
                    "recurrence": False, "trigger": False, "postpone": True,
                },
            },
        )

    def test_limit_validation_is_unchanged(self) -> None:
        for limit in (0, 21, 2.5, "3"):
            with self.subTest(limit=limit):
                self.assertIn("« limit »", self.normalize({"limit": limit})["error"])

    def test_statuses_must_be_a_non_empty_subset_of_the_card_statuses(self) -> None:
        self.assertEqual(self.normalize({"statuses": ["overdue"]})["config"]["statuses"], ["overdue"])
        for statuses in (["overdue", "done"], ["snoozed"], [], "overdue"):
            with self.subTest(statuses=statuses):
                self.assertIn("« statuses »", self.normalize({"statuses": statuses})["error"])

    def test_title_must_be_text_and_may_be_empty(self) -> None:
        self.assertEqual(self.normalize({"title": ""})["config"]["title"], "")
        self.assertEqual(self.normalize({"title": "Maison"})["config"]["title"], "Maison")
        for title in (3, ["Maison"], True):
            with self.subTest(title=title):
                self.assertIn("« title »", self.normalize({"title": title})["error"])

    def test_areas_must_be_a_list_of_area_ids(self) -> None:
        for areas in ("cuisine", [3], [""]):
            with self.subTest(areas=areas):
                self.assertIn("« areas »", self.normalize({"areas": areas})["error"])

    def test_filters_by_status_and_area_before_the_limit(self) -> None:
        tasks = [
            {"id": "1", "status": "overdue", "area_id": "cuisine"},
            {"id": "2", "status": "upcoming", "area_id": "salon"},
            {"id": "3", "status": "due_today", "area_id": None},
            {"id": "4", "status": "overdue", "area_id": "garage"},
        ]
        cases = [
            ({}, ["1", "2", "3", "4"]),
            ({"statuses": ["overdue"]}, ["1", "4"]),
            ({"areas": ["cuisine", "salon"]}, ["1", "2"]),
            # An area deleted from Home Assistant matches nothing, without an error.
            ({"areas": ["deleted_area"]}, []),
            ({"statuses": ["overdue"], "areas": ["garage", "salon"]}, ["4"]),
        ]
        for config, expected in cases:
            with self.subTest(config=config):
                ids = self.run_card(
                    f"""
                    const config = ctx.normalizeConfig({json.dumps(config)});
                    return ctx.filterTasks({json.dumps(tasks)}, config).map((task) => task.id);
                    """
                )
                self.assertEqual(ids, expected)

    def test_card_counts_filtered_tasks_hides_empty_title_and_ignores_done_in_preview(self) -> None:
        source = CARD.read_text(encoding="utf-8")
        render = source.split("  _render() {", 1)[1].split("\n  }\n", 1)[0]
        complete = source.split("_openDoneDialog(task) {", 1)[1].split("\n  }\n", 1)[0]

        self.assertIn("filterTasks(this._tasks, this._config)", render)
        self.assertIn("tasks.slice(0, this._config.limit)", render)
        self.assertIn('"card.count"', render)
        self.assertIn("this._config.title", render)
        self.assertIn('"card.empty"', render)
        self.assertIn("if (this.preview) return;", complete)


def _stub_home_assistant() -> dict[str, types.ModuleType]:
    """Minimal Home Assistant and voluptuous modules for importing the package."""
    names = [
        "voluptuous",
        "homeassistant",
        "homeassistant.components",
        "homeassistant.components.frontend",
        "homeassistant.components.panel_custom",
        "homeassistant.components.websocket_api",
        "homeassistant.config_entries",
        "homeassistant.const",
        "homeassistant.core",
        "homeassistant.exceptions",
        "homeassistant.helpers",
        "homeassistant.helpers.area_registry",
        "homeassistant.helpers.config_validation",
        "homeassistant.helpers.device_registry",
        "homeassistant.helpers.entity_registry",
        "homeassistant.helpers.event",
        "homeassistant.helpers.start",
        "homeassistant.helpers.storage",
        "homeassistant.loader",
        "homeassistant.util",
        "homeassistant.util.dt",
    ]
    modules = {name: mock.MagicMock(name=name) for name in names}
    identity = lambda func: func  # noqa: E731
    modules["homeassistant.core"].callback = identity
    api = modules["homeassistant.components.websocket_api"]
    api.websocket_command = lambda schema: identity
    api.async_response = identity
    components = modules["homeassistant.components"]
    components.frontend = modules["homeassistant.components.frontend"]
    components.panel_custom = modules["homeassistant.components.panel_custom"]
    components.websocket_api = api
    helpers = modules["homeassistant.helpers"]
    helpers.area_registry = modules["homeassistant.helpers.area_registry"]
    helpers.config_validation = modules["homeassistant.helpers.config_validation"]
    helpers.event = modules["homeassistant.helpers.event"]
    helpers.device_registry = modules["homeassistant.helpers.device_registry"]
    helpers.entity_registry = modules["homeassistant.helpers.entity_registry"]
    modules["homeassistant.loader"].async_get_integration = mock.AsyncMock(
        return_value=mock.MagicMock(version="9.9.9")
    )
    modules["homeassistant.util"].dt = modules["homeassistant.util.dt"]
    return modules


class CardRegistrationTest(unittest.TestCase):
    def test_runtime_loads_the_card_with_add_extra_js_url(self) -> None:
        modules = _stub_home_assistant()
        frontend = modules["homeassistant.components.frontend"]
        modules["homeassistant.components.panel_custom"].async_register_panel = mock.AsyncMock()
        package = "custom_components.household_maintenance"
        with mock.patch.dict(sys.modules, modules):
            for name in [name for name in sys.modules if name.startswith(package)]:
                del sys.modules[name]
            sys.path.insert(0, str(ROOT))
            try:
                integration = importlib.import_module(package)
                with mock.patch.object(integration, "MaintenanceStore") as store_cls:
                    store_cls.return_value.async_load = mock.AsyncMock()
                    hass = mock.MagicMock()
                    hass.data = {}
                    hass.http.async_register_static_paths = mock.AsyncMock()

                    async def _run(func, *args):
                        return func(*args)

                    hass.async_add_executor_job = _run
                    asyncio.run(integration._async_setup_runtime(hass))
            finally:
                sys.path.remove(str(ROOT))
                for name in [name for name in sys.modules if name.startswith(package)]:
                    del sys.modules[name]

        frontend.add_extra_js_url.assert_called_once_with(
            hass, "/household_maintenance/household-maintenance-card.js?v=9.9.9"
        )
        served = [call.args for call in frontend.StaticPathConfig.call_args_list]
        self.assertIn("/household_maintenance/household-maintenance-card.js", [args[0] for args in served])


if __name__ == "__main__":
    unittest.main()

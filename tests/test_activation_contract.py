"""End to end contract of the catalog activation: panel payload -> model.

The panel script runs in Node (tests/js/activation_probe.mjs) for every
template of the shipped catalog; the exact WebSocket message it emits must be
accepted by the activation item keys of the backend and build a valid task.
"""
from __future__ import annotations

import importlib.util
import json
import shutil
import subprocess
import sys
import unittest
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
COMPONENT = ROOT / "custom_components" / "household_maintenance"
PROBE = ROOT / "tests" / "js" / "activation_probe.mjs"


def _load(name: str, filename: str):
    spec = importlib.util.spec_from_file_location(name, COMPONENT / filename)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


model = _load("household_maintenance_model_activation_contract", "model.py")
catalog = _load("household_maintenance_catalog_activation_contract", "catalog.py")
NOW = datetime(2026, 12, 3, 12, 0, tzinfo=UTC)


@unittest.skipUnless(shutil.which("node"), "node is required")
class ActivationContractTest(unittest.TestCase):
    def test_every_template_activates_from_the_panel_payload(self) -> None:
        loaded = catalog.load_catalog(COMPONENT / "catalog")
        for language in ("fr", "en"):
            index = loaded.index(language)
            templates = [catalog.public_template(template) for template in index.values()]
            out = subprocess.run(
                ["node", str(PROBE)], input=json.dumps(templates), capture_output=True, text=True, check=True
            ).stdout
            results = json.loads(out)
            self.assertEqual(len(results), len(templates))
            for result in results:
                template_id = result["template_id"]
                with self.subTest(language=language, template=template_id):
                    self.assertNotIn("error", result, result.get("error"))
                    self.assertEqual(len(result["messages"]), 1)
                    message = result["messages"][0]
                    self.assertEqual(len(message["items"]), 1)
                    item = message["items"][0]
                    self.assertLessEqual(set(item), model.ACTIVATION_FIELDS)
                    task = model.activate_template(index[template_id], item, task_id="t", now=NOW)
                    self.assertEqual(task["template_id"], template_id)


if __name__ == "__main__":
    unittest.main()

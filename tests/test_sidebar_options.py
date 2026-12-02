"""Unit tests for the sidebar title validation (no Home Assistant needed)."""
from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MODEL_PATH = ROOT / "custom_components" / "household_maintenance" / "model.py"

# Load model.py directly: importing the package would import Home Assistant.
_spec = importlib.util.spec_from_file_location("household_maintenance_model_sidebar", MODEL_PATH)
model = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = model
_spec.loader.exec_module(model)


class ValidateSidebarTitleTest(unittest.TestCase):
    def test_keeps_a_valid_title(self) -> None:
        self.assertEqual(model.validate_sidebar_title("Maintenance"), "Maintenance")

    def test_strips_surrounding_spaces(self) -> None:
        self.assertEqual(model.validate_sidebar_title("  Tâches maison  "), "Tâches maison")

    def test_rejects_an_empty_title(self) -> None:
        for value in ("", "   ", "\t\n"):
            with self.assertRaises(ValueError):
                model.validate_sidebar_title(value)

    def test_rejects_a_non_string_title(self) -> None:
        for value in (None, 42, ["Maintenance"]):
            with self.assertRaises(ValueError):
                model.validate_sidebar_title(value)

    def test_rejects_a_title_longer_than_forty_characters(self) -> None:
        with self.assertRaises(ValueError):
            model.validate_sidebar_title("a" * 41)

    def test_accepts_exactly_forty_characters(self) -> None:
        self.assertEqual(model.validate_sidebar_title("a" * 40), "a" * 40)


if __name__ == "__main__":
    unittest.main()

"""Unit tests for the options flow contract (no Home Assistant needed).

Since Home Assistant 2024.12 the ``OptionsFlow`` base class provides
``config_entry`` itself and no longer lets integrations assign it. These tests
parse ``config_flow.py`` to guarantee the integration no longer stores the
entry in ``__init__`` and instantiates the flow without arguments.
"""
from __future__ import annotations

import ast
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CONFIG_FLOW = ROOT / "custom_components" / "household_maintenance" / "config_flow.py"


def _parse() -> ast.Module:
    return ast.parse(CONFIG_FLOW.read_text(encoding="utf-8"))


def _class(node: ast.Module, name: str) -> ast.ClassDef:
    for item in node.body:
        if isinstance(item, ast.ClassDef) and item.name == name:
            return item
    raise AssertionError(f"{name} class not found")


class OptionsFlowContractTest(unittest.TestCase):
    def test_options_flow_does_not_assign_config_entry(self) -> None:
        options_flow = _class(_parse(), "HouseholdMaintenanceOptionsFlow")
        for item in options_flow.body:
            if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)) and item.name == "__init__":
                self.fail("HouseholdMaintenanceOptionsFlow must not define an __init__ that assigns config_entry")
            for node in ast.walk(item):
                if isinstance(node, ast.Attribute) and node.attr == "config_entry":
                    if isinstance(node.ctx, ast.Store):
                        self.fail("HouseholdMaintenanceOptionsFlow must not assign self.config_entry")

    def test_get_options_flow_instantiates_without_arguments(self) -> None:
        config_flow = _class(_parse(), "HouseholdMaintenanceConfigFlow")
        get_flow = next(
            item
            for item in config_flow.body
            if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef))
            and item.name == "async_get_options_flow"
        )
        calls = [
            node
            for node in ast.walk(get_flow)
            if isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id == "HouseholdMaintenanceOptionsFlow"
        ]
        self.assertTrue(calls, "async_get_options_flow must instantiate HouseholdMaintenanceOptionsFlow")
        self.assertEqual(calls[0].args, [])
        self.assertEqual(calls[0].keywords, [])


if __name__ == "__main__":
    unittest.main()

"""Signature contract between the WebSocket layer and the store (no Home Assistant).

The runtime keeps crashing with ``TypeError: async_create() got an unexpected
keyword argument`` whenever ``_known_references`` gains a key that the store
method does not accept, because ``_async_apply`` unpacks the whole dict with
``**``. This test locks the signatures so such a mismatch fails the unit suite
without a Home Assistant container.
"""
from __future__ import annotations

import ast
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
COMPONENT = ROOT / "custom_components" / "household_maintenance"

# Keyword arguments accepted by the task store methods (unpacked from _known_references).
_TASK_REFERENCE_KEYS = {"area_ids", "user_ids", "entity_ids", "device_ids", "tag_ids"}


def _method_kwonly_args(filename: str, class_name: str, method_name: str) -> set[str]:
    tree = ast.parse((COMPONENT / filename).read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if not isinstance(node, ast.ClassDef) or node.name != class_name:
            continue
        for item in node.body:
            if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)) and item.name == method_name:
                args = item.args
                # Keyword-only arguments come after ``*`` (or ``*args``).
                return {arg.arg for arg in args.kwonlyargs}
    raise AssertionError(f"Could not find {class_name}.{method_name} in {filename}")


def _known_references_keys(filename: str) -> set[str]:
    tree = ast.parse((COMPONENT / filename).read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) or node.name != "_known_references":
            continue
        for statement in ast.walk(node):
            if isinstance(statement, ast.Return) and isinstance(statement.value, ast.Dict):
                return {key.value for key in statement.value.keys if isinstance(key, ast.Constant)}
    raise AssertionError(f"Could not find _known_references return dict in {filename}")


class StoreReferenceContractTest(unittest.TestCase):
    def test_task_store_methods_do_not_accept_person_entity_ids(self) -> None:
        for method in ("async_create", "async_update", "async_activate"):
            with self.subTest(method=method):
                kwargs = _method_kwonly_args("store.py", "MaintenanceStore", method)
                self.assertTrue(
                    _TASK_REFERENCE_KEYS <= kwargs,
                    f"{method} should accept {sorted(_TASK_REFERENCE_KEYS)}, got {sorted(kwargs)}",
                )
                self.assertNotIn("person_entity_ids", kwargs, f"{method} must not accept person_entity_ids")

    def test_member_store_methods_accept_person_entity_ids(self) -> None:
        for method in ("async_create_member", "async_update_member"):
            with self.subTest(method=method):
                self.assertIn(
                    "person_entity_ids", _method_kwonly_args("store.py", "MaintenanceStore", method)
                )

    def test_known_references_returns_only_task_keys(self) -> None:
        keys = _known_references_keys("__init__.py")
        self.assertEqual(keys, _TASK_REFERENCE_KEYS)
        self.assertNotIn("person_entity_ids", keys)


if __name__ == "__main__":
    unittest.main()

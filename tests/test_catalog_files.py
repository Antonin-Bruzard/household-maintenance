"""Validate the real catalog files shipped with the integration, when present.

The catalog content (``custom_components/household_maintenance/catalog/``) is
maintained separately from the loader. When it exists, these tests prove it
loads with the strict schema and that no template id ever disappears: every
id of ``ids.lock`` must stay in both languages (retire a template with
``"retired": true``, never delete it).
"""
from __future__ import annotations

import importlib.util
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
COMPONENT = ROOT / "custom_components" / "household_maintenance"
CATALOG_DIR = COMPONENT / "catalog"

_spec = importlib.util.spec_from_file_location("household_maintenance_catalog_files", COMPONENT / "catalog.py")
catalog = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = catalog
_spec.loader.exec_module(catalog)

HAS_FILES = any(CATALOG_DIR.glob("*.json"))


@unittest.skipUnless(HAS_FILES, "no catalog/*.json shipped with the integration yet")
class ShippedCatalogTest(unittest.TestCase):
    def test_every_language_file_exists(self) -> None:
        for language in catalog.LANGUAGES:
            self.assertTrue((CATALOG_DIR / f"{language}.json").is_file(), f"{language}.json is missing")
        unexpected = sorted(
            path.name for path in CATALOG_DIR.glob("*.json") if path.stem not in catalog.LANGUAGES
        )
        self.assertEqual(unexpected, [], "only fr.json and en.json are loaded")

    def test_catalog_loads_with_the_strict_schema(self) -> None:
        loaded = catalog.load_catalog(CATALOG_DIR)
        self.assertFalse(loaded.is_empty)

    def test_ids_lock_ids_never_disappear(self) -> None:
        lock = CATALOG_DIR / catalog.IDS_LOCK_FILENAME
        self.assertTrue(lock.is_file(), "ids.lock is required next to the catalog files")
        ids = {}
        for language in catalog.LANGUAGES:
            document = json.loads((CATALOG_DIR / f"{language}.json").read_text(encoding="utf-8"))
            ids[language] = {template["id"] for template in document["templates"]}
        locked = catalog.validate_ids_lock(lock.read_text(encoding="utf-8"), ids[catalog.LANGUAGES[0]])
        for language in catalog.LANGUAGES:
            with self.subTest(language=language):
                self.assertEqual(sorted(set(locked) - ids[language]), [], f"ids removed from {language}.json")
                self.assertEqual(sorted(ids[language] - set(locked)), [], f"ids missing from ids.lock")

    def test_every_template_has_a_valid_icon(self) -> None:
        for language in catalog.LANGUAGES:
            document = json.loads((CATALOG_DIR / f"{language}.json").read_text(encoding="utf-8"))
            for template in document["templates"]:
                with self.subTest(language=language, template=template["id"]):
                    icon = template.get("icon")
                    self.assertIsNotNone(icon, f"{template['id']} has no icon")
                    self.assertTrue(
                        catalog.ICON_PATTERN.fullmatch(icon),
                        f"{template['id']} icon {icon!r} is not mdi:<name>",
                    )
                    self.assertLessEqual(len(icon), catalog.ICON_MAX_LENGTH)

    def test_icon_identical_across_languages(self) -> None:
        documents = {
            language: json.loads((CATALOG_DIR / f"{language}.json").read_text(encoding="utf-8"))
            for language in catalog.LANGUAGES
        }
        for language in catalog.LANGUAGES[1:]:
            for left, right in zip(documents[catalog.LANGUAGES[0]]["templates"], documents[language]["templates"]):
                with self.subTest(template=left["id"], language=language):
                    self.assertEqual(left.get("icon"), right.get("icon"), f"icon differs for {left['id']}")


if __name__ == "__main__":
    unittest.main()

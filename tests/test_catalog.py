"""Unit tests for the Home Assistant-free task catalog loader (catalog.py)."""
from __future__ import annotations

import importlib.util
import json
import logging
import shutil
import sys
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CATALOG_PATH = ROOT / "custom_components" / "household_maintenance" / "catalog.py"
FIXTURES = ROOT / "tests" / "fixtures" / "catalog"

# Load catalog.py directly: importing the package would import Home Assistant.
_spec = importlib.util.spec_from_file_location("household_maintenance_catalog", CATALOG_PATH)
catalog = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = catalog
_spec.loader.exec_module(catalog)


def fixture(language: str) -> dict:
    return json.loads((FIXTURES / f"{language}.json").read_text(encoding="utf-8"))


def template(language: str = "fr", template_id: str = "kitchen-hood-filter") -> dict:
    return deepcopy(next(t for t in fixture(language)["templates"] if t["id"] == template_id))


class CatalogSourceTest(unittest.TestCase):
    def test_catalog_has_no_home_assistant_import(self) -> None:
        self.assertNotIn("homeassistant", CATALOG_PATH.read_text(encoding="utf-8"))


class LanguageTest(unittest.TestCase):
    def test_french_only_for_fr_prefixes(self) -> None:
        for requested in ("fr", "fr-FR", "FR", "fr_CA", " fr-be"):
            with self.subTest(requested=requested):
                self.assertEqual(catalog.resolve_language(requested), "fr")
        for requested in ("en", "en-GB", "de", "", None, 3, "f", "afr"):
            with self.subTest(requested=requested):
                self.assertEqual(catalog.resolve_language(requested), "en")


class FixtureCatalogTest(unittest.TestCase):
    def setUp(self) -> None:
        self.catalog = catalog.load_catalog(FIXTURES)

    def test_loads_both_languages_in_order(self) -> None:
        fr_ids = [t["id"] for t in self.catalog.templates["fr"]]
        en_ids = [t["id"] for t in self.catalog.templates["en"]]
        self.assertEqual(fr_ids, en_ids)
        self.assertEqual(len(fr_ids), 8)
        self.assertFalse(self.catalog.is_empty)

    def test_resolves_language_and_retired_templates(self) -> None:
        self.assertEqual(self.catalog.get("kitchen-hood-filter", "fr-FR")["defaults"]["title"], "Nettoyer le filtre de la hotte")
        self.assertEqual(self.catalog.get("kitchen-hood-filter", "de")["defaults"]["title"], "Clean the cooker hood filter")
        retired = self.catalog.get("light-bulb-dusting", "en")
        self.assertTrue(retired["retired"])
        self.assertIsNone(self.catalog.get("no-such-template"))
        language, templates = self.catalog.for_language("fr")
        self.assertEqual(language, "fr")
        self.assertIn("light-bulb-dusting", [t["id"] for t in templates])

    def test_public_template_drops_sources_only(self) -> None:
        source = self.catalog.get("smoke-detector-test")
        public = catalog.public_template(source)
        self.assertNotIn("sources", public)
        self.assertEqual(set(public), set(source) - {"sources"})
        public["defaults"]["title"] = "changed"
        self.assertNotEqual(source["defaults"]["title"], "changed", "projection must be a copy")


class DocumentValidationTest(unittest.TestCase):
    """Every rule of the schema rejects its violation."""

    def assert_rejected(self, mutate, message: str | None = None, template_id: str = "kitchen-hood-filter") -> None:
        document = fixture("fr")
        target = next(t for t in document["templates"] if t["id"] == template_id)
        mutate(target)
        with self.assertRaises(catalog.CatalogError) as context:
            catalog.validate_document(document, "fr")
        if message:
            self.assertIn(message, str(context.exception))

    def test_fixtures_are_valid(self) -> None:
        for language in catalog.LANGUAGES:
            with self.subTest(language=language):
                self.assertEqual(len(catalog.validate_document(fixture(language), language)), 8)

    def test_document_level_violations(self) -> None:
        cases = {
            "schema_version": lambda d: d.update(schema_version=2),
            "schema_version bool": lambda d: d.update(schema_version=True),
            "language": lambda d: d.update(language="en"),
            "templates not list": lambda d: d.update(templates={}),
            "unknown key": lambda d: d.update(extra=1),
            "missing key": lambda d: d.pop("templates"),
            "duplicate id": lambda d: d["templates"].append(deepcopy(d["templates"][0])),
        }
        for name, mutate in cases.items():
            document = fixture("fr")
            mutate(document)
            with self.subTest(name), self.assertRaises(catalog.CatalogError):
                catalog.validate_document(document, "fr")
        with self.assertRaises(catalog.CatalogError):
            catalog.validate_document([], "fr")

    def test_empty_template_list_is_valid(self) -> None:
        self.assertEqual(catalog.validate_document({"schema_version": 1, "language": "en", "templates": []}, "en"), [])

    def test_template_key_violations(self) -> None:
        self.assert_rejected(lambda t: t.update(extra=True), "unknown keys")
        self.assert_rejected(lambda t: t.pop("sources"), "missing")
        self.assert_rejected(lambda t: t.pop("frequency"), "missing")

    def test_id_violations(self) -> None:
        for bad in ("Kitchen-hood", "kitchen_hood", "kitchen--hood", "-kitchen", "kitchen-", "hotte-é", "", 3, None, "a b"):
            with self.subTest(bad=bad):
                self.assert_rejected(lambda t, bad=bad: t.update(id=bad), "id")

    def test_revision_retired_category_room_kinds(self) -> None:
        for bad in (0, -1, 1.0, True, "1", None):
            with self.subTest(revision=bad):
                self.assert_rejected(lambda t, bad=bad: t.update(revision=bad), "revision")
        for bad in (None, 0, "false"):
            with self.subTest(retired=bad):
                self.assert_rejected(lambda t, bad=bad: t.update(retired=bad), "retired")
        self.assert_rejected(lambda t: t.update(category="cellar"), "category")
        self.assert_rejected(lambda t: t.update(room_kinds="kitchen"), "room_kinds")
        self.assert_rejected(lambda t: t.update(room_kinds=["attic"]), "room_kinds")
        self.assert_rejected(lambda t: t.update(room_kinds=["kitchen", "kitchen"]), "duplicates")

    def test_defaults_violations(self) -> None:
        def defaults(**values):
            return lambda t: t["defaults"].update(values)

        for household in ("area_id", "assignees", "due_at"):
            with self.subTest(household=household):
                self.assert_rejected(defaults(**{household: None}), "household-specific")
        self.assert_rejected(lambda t: t["defaults"].pop("effort"), "missing")
        self.assert_rejected(defaults(extra=1), "unknown keys")
        cases = {
            "title empty": {"title": " "},
            "title padded": {"title": " Title"},
            "title null": {"title": None},
            "description empty": {"description": ""},
            "description number": {"description": 3},
            "notice negative": {"advance_notice_days": -1},
            "notice bool": {"advance_notice_days": False},
            "minutes zero": {"estimated_minutes": 0},
            "minutes too long": {"estimated_minutes": 601},
            "minutes float": {"estimated_minutes": 15.0},
            "effort": {"effort": "huge"},
            "risk": {"concrete_risk": "no"},
            "recurrence type": {"recurrence": {"type": "weekly"}},
            "recurrence days zero": {"recurrence": {"type": "interval", "days": 0}},
            "recurrence extra": {"recurrence": {"type": "interval", "days": 45, "every": 1}},
            "once with days": {"recurrence": {"type": "once", "days": 3}},
            "recurrence not object": {"recurrence": "interval"},
        }
        for name, values in cases.items():
            with self.subTest(name):
                self.assert_rejected(defaults(**values))

    def test_frequency_violations(self) -> None:
        def frequency(**values):
            return lambda t: t["frequency"].update(values)

        self.assert_rejected(lambda t: t.update(frequency=None), "required for interval")
        self.assert_rejected(frequency(min_days=50), "midpoint")
        self.assert_rejected(frequency(min_days=70), "min_days must be <= max_days")
        self.assert_rejected(frequency(min_days=0), "min_days")
        self.assert_rejected(frequency(max_days="60"), "max_days")
        self.assert_rejected(frequency(reason=""), "reason")
        self.assert_rejected(frequency(source="x"), "unknown keys")
        self.assert_rejected(lambda t: t["frequency"].pop("reason"), "missing")
        # days outside [min, max] is never the midpoint
        self.assert_rejected(lambda t: t["defaults"]["recurrence"].update(days=61), "midpoint")
        for template_id in ("shower-seal-check", "washing-machine-filter"):
            with self.subTest(template_id=template_id):
                self.assert_rejected(
                    lambda t: t.update(frequency={"min_days": 1, "max_days": 3, "reason": "x"}),
                    "must be null",
                    template_id=template_id,
                )

    def test_half_midpoint_accepts_either_neighbour(self) -> None:
        for days in (10, 11):
            document = fixture("fr")
            target = document["templates"][0]
            target["frequency"].update(min_days=7, max_days=14)
            target["defaults"]["recurrence"]["days"] = days
            with self.subTest(days=days):
                catalog.validate_document(document, "fr")
        target["defaults"]["recurrence"]["days"] = 12
        with self.assertRaises(catalog.CatalogError):
            catalog.validate_document(document, "fr")

    def test_frequency_range_is_bounded_to_twice_min(self) -> None:
        self.assert_rejected(lambda t: t["frequency"].update(min_days=14, max_days=60), "at most 2 times")
        # min_days == max_days stays valid
        document = fixture("fr")
        target = next(t for t in document["templates"] if t["id"] == "kitchen-hood-filter")
        target["frequency"].update(min_days=45, max_days=45)
        catalog.validate_document(document, "fr")

    def test_frequency_basis_must_be_source_or_usage(self) -> None:
        self.assert_rejected(lambda t: t["frequency"].update(basis="annual"), "basis must be one of")
        self.assert_rejected(lambda t: t["frequency"].update(basis=""), "basis must be one of")

    def test_usage_basis_needs_no_frequency_source(self) -> None:
        document = fixture("fr")
        target = next(t for t in document["templates"] if t["id"] == "kitchen-hood-filter")
        target["frequency"]["basis"] = "usage"
        target["sources"][0]["covers"] = ["steps"]
        catalog.validate_document(document, "fr")

    def test_source_basis_still_requires_a_frequency_source(self) -> None:
        self.assert_rejected(
            lambda t: t["sources"][0].update(covers=["steps"]), "no source covers the frequency"
        )

    def test_recommendation_violations(self) -> None:
        def rec(**values):
            return lambda t: t["recommendations"].update(values)

        self.assert_rejected(rec(why=""), "why")
        self.assert_rejected(rec(why="Line one.\nLine two."), "single sentence")
        self.assert_rejected(rec(steps=["a", "b"]), "3 to 6")
        self.assert_rejected(rec(steps=["a", "b", "c", "d", "e", "f", "g"]), "3 to 6")
        self.assert_rejected(rec(steps=["a", "b", ""]), "steps[2]")
        self.assert_rejected(rec(materials="soap"), "materials")
        self.assert_rejected(rec(materials=[None]), "materials[0]")
        self.assert_rejected(rec(precautions=[3]), "precautions[0]")
        self.assert_rejected(rec(tips=[]), "unknown keys")
        self.assert_rejected(lambda t: t["recommendations"].pop("materials"), "missing")

    def test_source_violations(self) -> None:
        def source(**values):
            return lambda t: t["sources"][0].update(values)

        self.assert_rejected(lambda t: t.update(sources=[]), "non-empty list")
        self.assert_rejected(source(url="http://example.org"), "https://")
        self.assert_rejected(source(url="https://"), "https://")
        self.assert_rejected(source(url="https://exa mple.org"), "https://")
        self.assert_rejected(source(title=""), "title")
        self.assert_rejected(source(covers=["history"]), "covers")
        self.assert_rejected(source(covers="frequency"), "covers")
        self.assert_rejected(source(covers=["frequency", "frequency"]), "duplicates")
        self.assert_rejected(source(language="fr"), "unknown keys")
        self.assert_rejected(source(covers=["steps"]), "frequency")
        self.assert_rejected(
            lambda t: t["sources"][0].update(covers=["frequency"]), "precautions", template_id="smoke-detector-test"
        )
        self.assert_rejected(
            lambda t: t["recommendations"].update(precautions=["Wear gloves."]), "precautions"
        )


class ConsistencyTest(unittest.TestCase):
    def documents(self) -> dict[str, list[dict]]:
        return {language: fixture(language)["templates"] for language in catalog.LANGUAGES}

    def assert_inconsistent(self, mutate, message: str) -> None:
        documents = self.documents()
        mutate(documents["en"])
        with self.assertRaises(catalog.CatalogError) as context:
            catalog.check_consistency(documents)
        self.assertIn(message, str(context.exception))

    def test_fixtures_are_consistent(self) -> None:
        catalog.check_consistency(self.documents())

    def test_texts_may_differ(self) -> None:
        documents = self.documents()
        documents["en"][0]["defaults"]["description"] = "Only in English"
        documents["en"][0]["sources"][0]["title"] = "Another title"
        documents["en"][0]["frequency"]["reason"] = "Another reason"
        catalog.check_consistency(documents)

    def test_ids_and_order(self) -> None:
        self.assert_inconsistent(lambda en: en.pop(), "ids differ")
        self.assert_inconsistent(lambda en: en.reverse(), "same order")

    def test_language_independent_values(self) -> None:
        cases = {
            "revision": lambda en: en[0].update(revision=3),
            "retired": lambda en: en[0].update(retired=True),
            "category": lambda en: en[0].update(category="floors"),
            "room_kinds": lambda en: en[0].update(room_kinds=["kitchen", "garage"]),
            "defaults": lambda en: en[0]["defaults"].update(estimated_minutes=20),
            "frequency": lambda en: en[0]["frequency"].update(max_days=61),
            "sources": lambda en: en[0]["sources"][0].update(url="https://example.org/other"),
        }
        for key, mutate in cases.items():
            with self.subTest(key):
                self.assert_inconsistent(mutate, key)
        self.assert_inconsistent(lambda en: en[0]["sources"][0].update(covers=["frequency"]), "sources")
        self.assert_inconsistent(lambda en: en[0]["defaults"]["recurrence"].update(days=44), "defaults")

    def test_frequency_basis_must_match(self) -> None:
        self.assert_inconsistent(lambda en: en[0]["frequency"].update(basis="usage"), "frequency")


class IdsLockTest(unittest.TestCase):
    IDS = ["kitchen-hood-filter", "smoke-detector-test"]

    def test_valid_lock_may_hold_more_ids(self) -> None:
        self.assertEqual(
            catalog.validate_ids_lock("kitchen-hood-filter\nold-template\nsmoke-detector-test\n", self.IDS),
            ["kitchen-hood-filter", "old-template", "smoke-detector-test"],
        )

    def test_lock_violations(self) -> None:
        cases = {
            "missing id": "kitchen-hood-filter\n",
            "unsorted": "smoke-detector-test\nkitchen-hood-filter\n",
            "duplicate": "kitchen-hood-filter\nkitchen-hood-filter\nsmoke-detector-test\n",
            "invalid id": "Kitchen\nkitchen-hood-filter\nsmoke-detector-test\n",
        }
        for name, text in cases.items():
            with self.subTest(name), self.assertRaises(catalog.CatalogError):
                catalog.validate_ids_lock(text, self.IDS)


class LoadingTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.directory = Path(self._tmp.name) / "catalog"
        shutil.copytree(FIXTURES, self.directory)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_absent_catalog_is_empty(self) -> None:
        missing = Path(self._tmp.name) / "nothing-here"
        loaded = catalog.load_catalog(missing)
        self.assertTrue(loaded.is_empty)
        self.assertEqual(loaded.for_language("fr"), ("fr", ()))
        for path in self.directory.iterdir():
            path.unlink()
        self.assertTrue(catalog.load_catalog(self.directory).is_empty)
        with self.assertNoLogs(level=logging.ERROR):
            self.assertTrue(catalog.load_catalog_or_empty(self.directory).is_empty)

    def test_lock_is_optional_at_runtime(self) -> None:
        (self.directory / "ids.lock").unlink()
        self.assertFalse(catalog.load_catalog(self.directory).is_empty)

    def test_invalid_catalogs_raise_and_are_logged_as_empty(self) -> None:
        def missing_language():
            (self.directory / "en.json").unlink()

        def broken_json():
            (self.directory / "fr.json").write_text("{", encoding="utf-8")

        def duplicate_key():
            (self.directory / "fr.json").write_text('{"schema_version": 1, "schema_version": 1}', encoding="utf-8")

        def bad_template():
            document = fixture("en")
            document["templates"][0]["category"] = "cellar"
            (self.directory / "en.json").write_text(json.dumps(document), encoding="utf-8")

        def inconsistent():
            document = fixture("en")
            document["templates"][0]["revision"] = 9
            (self.directory / "en.json").write_text(json.dumps(document), encoding="utf-8")

        def stale_lock():
            (self.directory / "ids.lock").write_text("kitchen-hood-filter\n", encoding="utf-8")

        for name, breaker in {
            "missing language": missing_language,
            "broken json": broken_json,
            "duplicate key": duplicate_key,
            "bad template": bad_template,
            "inconsistent": inconsistent,
            "stale lock": stale_lock,
        }.items():
            with self.subTest(name):
                shutil.rmtree(self.directory)
                shutil.copytree(FIXTURES, self.directory)
                breaker()
                with self.assertRaises(catalog.CatalogError):
                    catalog.load_catalog(self.directory)
                logger = logging.getLogger("test_catalog")
                with self.assertLogs(logger, level=logging.ERROR) as logs:
                    self.assertTrue(catalog.load_catalog_or_empty(self.directory, logger).is_empty)
                self.assertIn("invalid", logs.output[0])


if __name__ == "__main__":
    unittest.main()

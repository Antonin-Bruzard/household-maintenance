"""Unit tests for the fixed-calendar ``weekly`` recurrence (no Home Assistant needed)."""
from __future__ import annotations

import importlib.util
import sys
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
COMPONENT = ROOT / "custom_components" / "household_maintenance"

PARIS = ZoneInfo("Europe/Paris")


def _load(name: str, filename: str):
    spec = importlib.util.spec_from_file_location(name, COMPONENT / filename)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


model = _load("household_maintenance_model_weekly", "model.py")
catalog = _load("household_maintenance_catalog_weekly", "catalog.py")

CATALOG = catalog.load_catalog(ROOT / "tests" / "fixtures" / "catalog")

# 2026-11-16 is a Monday (verified in the assertions below).
MONDAY = datetime(2026, 11, 16, 10, 0, tzinfo=PARIS)


def weekly(**overrides):
    recurrence = {"type": "weekly", "weekdays": [0], "every_weeks": 1, "time": "18:00"}
    recurrence.update(overrides)
    return recurrence


class ValidationTest(unittest.TestCase):
    def test_weekdays_are_sorted_and_deduplicated_with_defaults(self) -> None:
        task = model.build_task(
            {"title": "Bins", "recurrence": {"type": "weekly", "weekdays": [6, 0, 6]}},
            task_id="x",
            now=MONDAY,
        )
        self.assertEqual(task["recurrence"], {"type": "weekly", "weekdays": [0, 6], "every_weeks": 1, "time": "08:00"})

    def test_rejects_invalid_values(self) -> None:
        base = {"title": "x", "recurrence": weekly()}
        invalid = [
            {"recurrence": {"type": "weekly", "weekdays": [7]}},  # out of 0..6
            {"recurrence": {"type": "weekly", "weekdays": [-1]}},
            {"recurrence": {"type": "weekly", "weekdays": []}},  # empty
            {"recurrence": {"type": "weekly", "weekdays": "monday"}},
            {"recurrence": {"type": "weekly", "weekdays": [0], "every_weeks": 5}},  # > 4
            {"recurrence": {"type": "weekly", "weekdays": [0], "every_weeks": 0}},
            {"recurrence": {"type": "weekly", "weekdays": [0], "every_weeks": "2"}},
            {"recurrence": {"type": "weekly", "weekdays": [0], "time": "25:00"}},  # invalid hour
            {"recurrence": {"type": "weekly", "weekdays": [0], "time": "08:60"}},  # invalid minute
            {"recurrence": {"type": "weekly", "weekdays": [0], "time": "8:00"}},  # not HH:MM
            {"recurrence": {"type": "weekly", "weekdays": [0], "time": 1800}},
            {"recurrence": {"type": "weekly", "weekdays": [0], "extra": 1}},  # unknown key
            {"recurrence": {"type": "weekly"}},  # weekdays required
        ]
        for override in invalid:
            with self.subTest(override=override), self.assertRaises(ValueError):
                model.build_task({**base, **override}, task_id="x", now=MONDAY)

    def test_anchor_is_the_monday_of_the_creation_week(self) -> None:
        task = model.build_task({"title": "Bins", "recurrence": weekly()}, task_id="x", now=MONDAY)
        self.assertEqual(task["anchor"], "2026-11-16")
        non_weekly = model.build_task({"title": "Once", "recurrence": {"type": "once"}}, task_id="y", now=MONDAY)
        self.assertIsNone(non_weekly["anchor"])


class NextOccurrenceTest(unittest.TestCase):
    def test_same_day_before_and_after_the_time(self) -> None:
        recurrence = weekly()
        anchor = "2026-11-16"
        before = model.next_weekly_occurrence(recurrence, anchor, MONDAY)  # 10:00, before 18:00
        self.assertEqual((before.month, before.day, before.hour, before.minute), (11, 16, 18, 0))
        after = model.next_weekly_occurrence(recurrence, anchor, datetime(2026, 11, 16, 20, 0, tzinfo=PARIS))
        self.assertEqual((after.month, after.day, after.hour, after.minute), (11, 23, 18, 0))

    def test_include_the_instant_itself_when_not_strict(self) -> None:
        recurrence = weekly()
        exact = datetime(2026, 11, 16, 18, 0, tzinfo=PARIS)
        self.assertEqual(model.next_weekly_occurrence(recurrence, "2026-11-16", exact), exact)
        self.assertGreater(model.next_weekly_occurrence(recurrence, "2026-11-16", exact, strict=True), exact)

    def test_multiple_weekdays(self) -> None:
        recurrence = weekly(weekdays=[0, 3], time="08:00")  # Monday and Thursday
        now = datetime(2026, 11, 16, 12, 0, tzinfo=PARIS)  # Monday after 08:00
        occurrence = model.next_weekly_occurrence(recurrence, "2026-11-16", now)
        self.assertEqual((occurrence.month, occurrence.day), (11, 19))  # Thursday

    def test_every_weeks_with_anchor(self) -> None:
        recurrence = weekly(weekdays=[1], every_weeks=2, time="07:30")  # Tuesday, every other week
        anchor = "2026-11-16"  # Monday of the reference week
        now = datetime(2026, 11, 16, 9, 0, tzinfo=PARIS)
        first = model.next_weekly_occurrence(recurrence, anchor, now)
        self.assertEqual((first.month, first.day, first.hour, first.minute), (11, 17, 7, 30))
        second = model.next_weekly_occurrence(recurrence, anchor, datetime(2026, 11, 17, 8, 0, tzinfo=PARIS), strict=True)
        self.assertEqual((second.month, second.day), (12, 1))

    def test_dst_summer_and_winter(self) -> None:
        recurrence = weekly(time="08:00")
        anchor = "2026-01-05"
        winter = model.next_weekly_occurrence(recurrence, anchor, datetime(2026, 1, 12, 9, 0, tzinfo=PARIS), strict=True)
        self.assertEqual(winter.utcoffset(), timedelta(hours=1))  # CET
        self.assertEqual(winter.hour, 8)
        summer = model.next_weekly_occurrence(recurrence, anchor, datetime(2026, 7, 13, 9, 0, tzinfo=PARIS), strict=True)
        self.assertEqual(summer.utcoffset(), timedelta(hours=2))  # CEST
        self.assertEqual(summer.hour, 8)


class CompletionTest(unittest.TestCase):
    def test_completion_in_advance_counts_for_the_current_week(self) -> None:
        sunday = datetime(2026, 11, 15, 12, 0, tzinfo=PARIS)
        task = model.build_task({"title": "Bins", "recurrence": weekly()}, task_id="x", now=sunday)
        done = model.apply_completion(task, now=sunday, user_id="u1")
        due = model.parse_datetime(done["due_at"]).astimezone(PARIS)
        self.assertEqual((due.month, due.day, due.hour, due.minute), (11, 23, 18, 0))

    def test_completion_on_time_moves_to_the_next_week(self) -> None:
        monday_evening = datetime(2026, 11, 16, 19, 0, tzinfo=PARIS)
        task = model.build_task(
            {
                "title": "Bins",
                "recurrence": weekly(),
                "due_at": model.iso(datetime(2026, 11, 16, 18, 0, tzinfo=PARIS)),
            },
            task_id="x",
            now=monday_evening,
        )
        done = model.apply_completion(task, now=monday_evening, user_id="u1")
        due = model.parse_datetime(done["due_at"]).astimezone(PARIS)
        self.assertEqual((due.month, due.day, due.hour), (11, 23, 18))

    def test_completion_after_several_missed_occurrences(self) -> None:
        now = datetime(2026, 11, 30, 10, 0, tzinfo=PARIS)  # Monday
        task = model.build_task(
            {
                "title": "Bins",
                "recurrence": weekly(),
                "due_at": model.iso(datetime(2026, 11, 9, 18, 0, tzinfo=PARIS)),  # three weeks ago
            },
            task_id="x",
            now=now,
        )
        done = model.apply_completion(task, now=now, user_id="u1")
        due = model.parse_datetime(done["due_at"]).astimezone(PARIS)
        self.assertEqual((due.month, due.day, due.hour, due.minute), (11, 30, 18, 0))

    def test_completion_records_history(self) -> None:
        task = model.build_task({"title": "Bins", "recurrence": weekly()}, task_id="x", now=MONDAY)
        done = model.apply_completion(task, now=MONDAY, user_id="u1", actual_minutes=6)
        self.assertEqual(done["history"][0]["user_id"], "u1")
        self.assertEqual(done["history"][0]["actual_minutes"], 6)


class CreationDefaultDueTest(unittest.TestCase):
    def test_default_due_is_the_next_occurrence(self) -> None:
        task = model.build_task({"title": "Bins", "recurrence": weekly()}, task_id="x", now=MONDAY)
        due = model.parse_datetime(task["due_at"]).astimezone(PARIS)
        self.assertEqual((due.month, due.day, due.hour, due.minute), (11, 16, 18, 0))

    def test_explicit_due_is_kept(self) -> None:
        task = model.build_task(
            {"title": "Bins", "recurrence": weekly(), "due_at": model.iso(datetime(2026, 12, 7, 9, 0, tzinfo=PARIS))},
            task_id="x",
            now=MONDAY,
        )
        due = model.parse_datetime(task["due_at"]).astimezone(PARIS)
        self.assertEqual((due.month, due.day, due.hour), (12, 7, 9))


class OrderingTest(unittest.TestCase):
    def test_weekly_period_orders_overdue_tasks(self) -> None:
        # A weekly task two weeks late has a period of 7 days: ratio 14/7 = 2.
        weekly_task = model.build_task(
            {"title": "Bins", "recurrence": weekly(), "due_at": model.iso(datetime(2026, 11, 2, 18, 0, tzinfo=PARIS))},
            task_id="weekly",
            now=MONDAY,
        )
        # An interval task 10 days late on a 365-day period: ratio 10/365.
        interval_task = model.build_task(
            {
                "title": "Boiler",
                "recurrence": {"type": "interval", "days": 365},
                "due_at": model.iso(MONDAY - timedelta(days=10)),
            },
            task_id="interval",
            now=MONDAY,
        )
        titles = [item["title"] for item in model.list_tasks([interval_task, weekly_task], now=MONDAY)]
        self.assertEqual(titles, ["Bins", "Boiler"])
        self.assertEqual(model.overdue_ratio(weekly_task, MONDAY), 2.0)


class WeeklyTemplateTest(unittest.TestCase):
    def test_catalog_accepts_a_weekly_template_without_weekdays(self) -> None:
        template = CATALOG.get("green-bin")
        self.assertEqual(template["defaults"]["recurrence"], {"type": "weekly"})
        self.assertIsNone(template["frequency"])

    def test_activation_requires_weekdays(self) -> None:
        template = CATALOG.get("green-bin")
        with self.assertRaises(ValueError):
            model.activate_template(template, {"template_id": "green-bin"}, task_id="x", now=MONDAY)
        task = model.activate_template(
            template,
            {"template_id": "green-bin", "recurrence": {"weekdays": [0], "time": "18:00"}},
            task_id="x",
            now=MONDAY,
        )
        self.assertEqual(task["recurrence"], {"type": "weekly", "weekdays": [0], "every_weeks": 1, "time": "18:00"})
        self.assertEqual(task["anchor"], "2026-11-16")
        due = model.parse_datetime(task["due_at"]).astimezone(PARIS)
        self.assertEqual((due.month, due.day, due.hour), (11, 16, 18))

    def test_activation_merges_template_defaults(self) -> None:
        template = CATALOG.get("green-bin")
        task = model.activate_template(
            template,
            {"template_id": "green-bin", "recurrence": {"weekdays": [2], "every_weeks": 2}},
            task_id="x",
            now=MONDAY,
        )
        self.assertEqual(task["recurrence"], {"type": "weekly", "weekdays": [2], "every_weeks": 2, "time": "08:00"})

    def test_recurrence_rejected_for_non_weekly_template(self) -> None:
        template = CATALOG.get("kitchen-hood-filter")
        with self.assertRaises(ValueError):
            model.activate_template(
                template,
                {"template_id": "kitchen-hood-filter", "recurrence": {"weekdays": [0]}},
                task_id="x",
                now=MONDAY,
            )

    def test_weekly_task_never_gets_a_frequency_proposal(self) -> None:
        template = CATALOG.get("green-bin")
        task = model.activate_template(
            template,
            {"template_id": "green-bin", "recurrence": {"weekdays": [0]}},
            task_id="x",
            now=MONDAY,
        )
        self.assertIsNone(model.frequency_proposal(task, template))


class AnchorBoundTest(unittest.TestCase):
    def test_anchor_year_is_bounded(self) -> None:
        recurrence = weekly()
        for bad_anchor in ("1999-12-31", "2101-01-01"):
            with self.subTest(anchor=bad_anchor), self.assertRaisesRegex(ValueError, "anchor year"):
                model.next_weekly_occurrence(recurrence, bad_anchor, MONDAY)
        for anchor in ("2000-01-03", "2100-12-27"):
            with self.subTest(anchor=anchor):
                model.next_weekly_occurrence(recurrence, anchor, MONDAY)

    def test_anchor_must_be_an_iso_date(self) -> None:
        for bad in ("not-a-date", 20261116, None):
            with self.subTest(anchor=bad), self.assertRaises(ValueError):
                model.next_weekly_occurrence(weekly(), bad, MONDAY)


class StoredTaskValidationTest(unittest.TestCase):
    def _task(self):
        return model.build_task({"title": "Bins", "recurrence": weekly()}, task_id="x", now=MONDAY)

    def test_valid_stored_tasks_pass(self) -> None:
        model.validate_stored_task(self._task())
        model.validate_stored_task(model.build_task({"title": "Once", "recurrence": {"type": "once"}}, task_id="o", now=MONDAY))

    def test_corrupted_stored_weekly_task_is_rejected(self) -> None:
        good = self._task()
        corrupt = [
            {**good, "recurrence": {"type": "weekly", "weekdays": [7], "every_weeks": 1, "time": "08:00"}},
            {**good, "recurrence": {"type": "weekly", "weekdays": [0], "every_weeks": 5, "time": "08:00"}},
            {**good, "recurrence": {"type": "weekly", "weekdays": [0], "every_weeks": 1, "time": "25:00"}},
            {**good, "anchor": "1999-11-15"},
            {**good, "anchor": "not-a-date"},
            {**good, "recurrence": {"type": "interval", "days": 0}},
            {**good, "recurrence": "weekly"},
            {"id": "x"},
        ]
        for bad in corrupt:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                model.validate_stored_task(bad)


class MigrateV3ToV4Test(unittest.TestCase):
    def test_no_op_preserves_the_data(self) -> None:
        v3 = {"tasks": [{"id": "a", "recurrence": {"type": "interval", "days": 30}}]}
        self.assertEqual(model.migrate_v3_to_v4(v3), v3)
        self.assertEqual(model.migrate_v3_to_v4(None), {"tasks": []})
        self.assertEqual(model.migrate_v3_to_v4({"tasks": []}), {"tasks": []})

    def test_rejects_invalid_container(self) -> None:
        for invalid in ({"tasks": "nope"}, [], "tasks"):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                model.migrate_v3_to_v4(invalid)


if __name__ == "__main__":
    unittest.main()

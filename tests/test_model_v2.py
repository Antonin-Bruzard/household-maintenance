"""Unit tests for the Home Assistant-free task model (store schema v2 behaviour, still valid in v3)."""
from __future__ import annotations

import importlib.util
import sys
import unittest
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MODEL_PATH = ROOT / "custom_components" / "household_maintenance" / "model.py"

# Load model.py directly: importing the package would import Home Assistant.
_spec = importlib.util.spec_from_file_location("household_maintenance_model", MODEL_PATH)
model = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = model
_spec.loader.exec_module(model)

NOW = datetime(2026, 11, 18, 12, 0, tzinfo=UTC)


def at(days: float = 0, hours: float = 0) -> str:
    return model.iso(NOW + timedelta(days=days, hours=hours))


def make(title: str = "Task", task_id: str | None = None, now: datetime = NOW, **payload):
    payload.setdefault("recurrence", {"type": "interval", "days": 30})
    if payload["recurrence"]["type"] == "interval":
        payload.setdefault("due_at", at(days=40))
    return model.build_task({"title": title, **payload}, task_id=task_id or title, now=now)


class ModelSourceTest(unittest.TestCase):
    def test_model_has_no_home_assistant_import(self) -> None:
        source = MODEL_PATH.read_text(encoding="utf-8")
        self.assertNotIn("homeassistant", source)

    def test_priority_is_gone_from_the_model(self) -> None:
        task = make()
        self.assertNotIn("priority", task)
        self.assertNotIn("priority", model.EDITABLE_FIELDS)
        self.assertNotIn("priority", model.SORTS)
        with self.assertRaisesRegex(ValueError, "priority"):
            model.build_task(
                {"title": "x", "recurrence": {"type": "once"}, "priority": "high"}, task_id="x", now=NOW
            )
        with self.assertRaisesRegex(ValueError, "priority"):
            model.apply_changes(task, {"priority": "critical"}, now=NOW)


class BuildTaskTest(unittest.TestCase):
    def test_defaults(self) -> None:
        task = model.build_task(
            {"title": "  Clean filter  ", "recurrence": {"type": "interval", "days": 14}, "due_at": "2026-11-20T09:00:00+01:00"},
            task_id="t1",
            now=NOW,
        )
        self.assertEqual(task["title"], "Clean filter")
        self.assertEqual(task["due_at"], "2026-11-20T08:00:00+00:00")
        self.assertEqual(task["recurrence"], {"type": "interval", "days": 14})
        self.assertIsNone(task["area_id"])
        self.assertIsNone(task["description"])
        self.assertEqual(task["advance_notice_days"], 7)
        self.assertIsNone(task["estimated_minutes"])
        self.assertEqual(task["effort"], "medium")
        self.assertEqual(task["assignees"], [])
        self.assertFalse(task["concrete_risk"])
        self.assertEqual(task["history"], [])
        self.assertIsNone(task["done_at"])
        self.assertEqual(task["created_at"], model.iso(NOW))

    def test_all_fields_and_known_references(self) -> None:
        task = model.build_task(
            {
                "title": "Descale kettle",
                "description": "Vinegar",
                "area_id": "kitchen",
                "recurrence": {"type": "once"},
                "estimated_minutes": 10,
                "effort": "low",
                "assignees": ["u1", "u2", "u1"],
                "concrete_risk": True,
                "advance_notice_days": 0,
            },
            task_id="t2",
            now=NOW,
            area_ids={"kitchen"},
            user_ids={"u1", "u2"},
        )
        self.assertEqual(task["area_id"], "kitchen")
        self.assertEqual(task["assignees"], ["u1", "u2"])
        self.assertIsNone(task["due_at"])
        self.assertTrue(task["concrete_risk"])

    def test_rejects_invalid_values(self) -> None:
        base = {"title": "x", "recurrence": {"type": "interval", "days": 7}, "due_at": at(1)}
        invalid = [
            {"title": " "},
            {"title": None},
            {"recurrence": None},
            {"recurrence": {"type": "weekly"}},
            {"recurrence": {"type": "interval", "days": 0}},
            {"recurrence": {"type": "interval", "days": True}},
            {"recurrence": {"type": "interval", "days": "7"}},
            {"recurrence": {"type": "once", "days": 3}},
            {"due_at": None},
            {"due_at": "not-a-date"},
            {"due_at": "2026-11-20T09:00:00"},
            {"due_at": 12},
            {"advance_notice_days": -1},
            {"advance_notice_days": 1.5},
            {"estimated_minutes": 0},
            {"estimated_minutes": 601},
            {"estimated_minutes": True},
            {"effort": "huge"},
            {"assignees": "u1"},
            {"assignees": [""]},
            {"assignees": [3]},
            {"concrete_risk": "yes"},
            {"description": 4},
            {"area_id": ""},
            {"area_id": 3},
            {"unknown_field": 1},
            {"recurrence": {"type": "triggered"}, "due_at": at(1)},
        ]
        for override in invalid:
            with self.subTest(override=override), self.assertRaises(ValueError):
                model.build_task({**base, **override}, task_id="x", now=NOW)
        with self.assertRaises(ValueError):
            model.build_task({"title": "x"}, task_id="x", now=NOW)
        with self.assertRaises(ValueError):
            model.build_task(base, task_id="x", now=datetime(2026, 11, 18))

    def test_rejects_unknown_area_and_assignee(self) -> None:
        base = {"title": "x", "recurrence": {"type": "once"}}
        with self.assertRaisesRegex(ValueError, "area"):
            model.build_task({**base, "area_id": "attic"}, task_id="x", now=NOW, area_ids={"kitchen"}, user_ids=set())
        with self.assertRaisesRegex(ValueError, "assignee"):
            model.build_task({**base, "assignees": ["ghost"]}, task_id="x", now=NOW, area_ids=set(), user_ids={"u1"})


class StatusTest(unittest.TestCase):
    def test_each_status(self) -> None:
        cases = {
            "overdue": make(due_at=at(days=-1)),
            "due_today": make(due_at=at(hours=-3)),
            "upcoming": make(due_at=at(days=7)),
            "scheduled": make(due_at=at(days=8)),
            "unscheduled": make(recurrence={"type": "once"}),
            "dormant": make(recurrence={"type": "triggered"}),
        }
        for expected, task in cases.items():
            with self.subTest(expected=expected):
                self.assertEqual(model.task_status(task, NOW), expected)
        done = model.apply_completion(make(recurrence={"type": "once"}), now=NOW, user_id="u1")
        self.assertEqual(model.task_status(done, NOW), "done")
        self.assertEqual(set(model.STATUSES), {*cases, "done", "due"})

    def test_due_today_uses_the_calendar_day_of_now(self) -> None:
        paris = timezone(timedelta(hours=1))
        local_now = datetime(2026, 11, 18, 23, 30, tzinfo=paris)
        task = make(due_at="2026-11-18T23:10:00+00:00", now=local_now)  # 00:10 on the 19th in Paris
        self.assertEqual(model.task_status(task, local_now), "upcoming")
        self.assertEqual(model.task_status(task, local_now.astimezone(UTC)), "due_today")

    def test_zero_advance_notice_never_upcoming(self) -> None:
        task = make(due_at=at(days=1), advance_notice_days=0)
        self.assertEqual(model.task_status(task, NOW), "scheduled")


class RecurrenceTest(unittest.TestCase):
    def test_interval_completion_moves_due_date_and_records_history(self) -> None:
        task = make(recurrence={"type": "interval", "days": 10}, due_at=at(days=-3))
        later = NOW + timedelta(hours=1)
        done = model.apply_completion(task, now=later, user_id="u1", actual_minutes=25)
        self.assertEqual(done["due_at"], model.iso(later + timedelta(days=10)))
        self.assertEqual(done["history"], [{"kind": "completed", "completed_at": model.iso(later), "actual_minutes": 25, "user_id": "u1", "member_id": None, "declared": False}])
        self.assertEqual(model.task_status(done, later), "scheduled")
        self.assertEqual(task["history"], [], "completion must not mutate its input")
        again = model.apply_completion(done, now=later, user_id=None)
        self.assertEqual(len(again["history"]), 2)
        self.assertIsNone(again["history"][1]["actual_minutes"])
        self.assertIsNone(again["history"][1]["user_id"])
        self.assertEqual(model.present(again, later)["last_completed_at"], model.iso(later))

    def test_once_completion_marks_done_and_keeps_history(self) -> None:
        task = make(recurrence={"type": "once"}, due_at=at(days=2))
        done = model.apply_completion(task, now=NOW, user_id="u2")
        self.assertEqual(done["done_at"], model.iso(NOW))
        self.assertEqual(done["due_at"], at(days=2))
        self.assertEqual(len(done["history"]), 1)
        with self.assertRaisesRegex(ValueError, "already done"):
            model.apply_completion(done, now=NOW, user_id="u2")

    def test_triggered_lifecycle(self) -> None:
        task = make(recurrence={"type": "triggered"})
        self.assertIsNone(task["due_at"])
        triggered = model.apply_trigger(task, now=NOW)
        self.assertEqual(triggered["due_at"], model.iso(NOW))
        self.assertEqual(model.task_status(triggered, NOW), "due_today")
        retriggered = model.apply_trigger(triggered, now=NOW + timedelta(days=2))
        self.assertEqual(retriggered["due_at"], model.iso(NOW), "re-trigger keeps original due date")
        self.assertEqual(model.task_status(retriggered, NOW + timedelta(days=2)), "overdue")
        done = model.apply_completion(retriggered, now=NOW + timedelta(days=2), user_id="u1")
        self.assertIsNone(done["due_at"])
        self.assertEqual(model.task_status(done, NOW), "dormant")
        self.assertEqual(len(done["history"]), 1)

    def test_only_triggered_tasks_can_be_triggered(self) -> None:
        for recurrence in ({"type": "interval", "days": 3}, {"type": "once"}):
            with self.subTest(recurrence=recurrence), self.assertRaises(ValueError):
                model.apply_trigger(make(recurrence=recurrence), now=NOW)

    def test_actual_minutes_validation(self) -> None:
        task = make()
        for value in (0, -5, 1441, "10", 2.5, True):
            with self.subTest(value=value), self.assertRaises(ValueError):
                model.apply_completion(task, now=NOW, user_id="u1", actual_minutes=value)


class ChangesTest(unittest.TestCase):
    def test_update_fields(self) -> None:
        task = make(due_at=at(days=3))
        later = NOW + timedelta(minutes=5)
        updated = model.apply_changes(task, {"title": "New", "effort": "high", "estimated_minutes": None}, now=later)
        self.assertEqual(updated["title"], "New")
        self.assertEqual(updated["effort"], "high")
        self.assertEqual(updated["updated_at"], model.iso(later))
        self.assertEqual(task["title"], "Task")

    def test_switching_to_triggered_makes_task_dormant(self) -> None:
        task = make(due_at=at(days=3))
        updated = model.apply_changes(task, {"recurrence": {"type": "triggered"}}, now=NOW)
        self.assertIsNone(updated["due_at"])
        self.assertEqual(model.task_status(updated, NOW), "dormant")

    def test_switching_to_interval_requires_due_date(self) -> None:
        task = make(recurrence={"type": "once"})
        with self.assertRaisesRegex(ValueError, "due_at"):
            model.apply_changes(task, {"recurrence": {"type": "interval", "days": 5}}, now=NOW)
        updated = model.apply_changes(task, {"recurrence": {"type": "interval", "days": 5}, "due_at": at(5)}, now=NOW)
        self.assertEqual(model.task_status(updated, NOW), "upcoming")

    def test_references_checked_only_when_changed(self) -> None:
        task = make(area_id="old-area", assignees=["gone"])
        updated = model.apply_changes(task, {"title": "Renamed"}, now=NOW, area_ids=set(), user_ids=set())
        self.assertEqual(updated["area_id"], "old-area")
        with self.assertRaises(ValueError):
            model.apply_changes(task, {"area_id": "attic"}, now=NOW, area_ids={"kitchen"}, user_ids=set())
        with self.assertRaises(ValueError):
            model.apply_changes(task, {"assignees": ["ghost"]}, now=NOW, area_ids=set(), user_ids={"u1"})

    def test_rejects_empty_or_unknown_changes(self) -> None:
        task = make()
        for changes in ({}, {"id": "other"}, {"history": []}, {"done_at": None}, "title"):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                model.apply_changes(task, changes, now=NOW)


class OrderingTest(unittest.TestCase):
    def titles(self, tasks, **kwargs):
        return [item["title"] for item in model.list_tasks(tasks, now=NOW, **kwargs)]

    def test_risky_overdue_beats_more_overdue_non_risky(self) -> None:
        tasks = [
            make("Very late", recurrence={"type": "interval", "days": 7}, due_at=at(days=-30)),
            make("Risky", recurrence={"type": "interval", "days": 365}, due_at=at(days=-1), concrete_risk=True),
        ]
        self.assertEqual(self.titles(tasks), ["Risky", "Very late"])

    def test_risky_due_today_beats_overdue(self) -> None:
        tasks = [
            make("Late", due_at=at(days=-5)),
            make("Risky today", due_at=at(hours=1), concrete_risk=True),
            make("Risky future", due_at=at(days=2), concrete_risk=True),
        ]
        self.assertEqual(self.titles(tasks), ["Risky today", "Late", "Risky future"])

    def test_overdue_ordered_relative_to_frequency(self) -> None:
        tasks = [
            # 10 days late on a yearly task: ratio 10/365.
            make("Yearly", recurrence={"type": "interval", "days": 365}, due_at=at(days=-10)),
            # 3 days late on a weekly task: ratio 3/7.
            make("Weekly", recurrence={"type": "interval", "days": 7}, due_at=at(days=-3)),
            # Triggered 2 days ago: ratio 2/7.
            make("Triggered", recurrence={"type": "triggered"}),
        ]
        tasks[2] = model.apply_trigger(tasks[2], now=NOW - timedelta(days=2))
        self.assertEqual(self.titles(tasks), ["Weekly", "Triggered", "Yearly"])

    def test_short_upcoming_before_long_upcoming(self) -> None:
        tasks = [
            make("Long", due_at=at(days=1), estimated_minutes=60),
            make("Short", due_at=at(days=5), estimated_minutes=10),
            make("Unknown length", due_at=at(days=2)),
        ]
        self.assertEqual(self.titles(tasks), ["Short", "Long", "Unknown length"])

    def test_full_computed_order(self) -> None:
        done = model.apply_completion(make("Done once", recurrence={"type": "once"}), now=NOW, user_id=None)
        tasks = [
            done,
            make("Dormant", recurrence={"type": "triggered"}),
            make("Unscheduled", recurrence={"type": "once"}),
            make("Scheduled", due_at=at(days=30)),
            make("Upcoming long", due_at=at(days=3), estimated_minutes=45),
            make("Upcoming short", due_at=at(days=6), estimated_minutes=5),
            make("Today", due_at=at(hours=2)),
            make("Overdue", due_at=at(days=-2)),
            make("Risk overdue", due_at=at(days=-1), concrete_risk=True),
        ]
        expected = [
            "Risk overdue",
            "Overdue",
            "Today",
            "Upcoming short",
            "Upcoming long",
            "Scheduled",
            "Unscheduled",
            "Dormant",
        ]
        self.assertEqual(self.titles(tasks), expected)
        self.assertEqual(self.titles(tasks, status="done"), ["Done once"])

    def test_ties_broken_by_casefolded_title(self) -> None:
        due = at(days=-2)
        tasks = [make("beta", due_at=due), make("Alpha", due_at=due), make("ALPHA 2", due_at=due)]
        self.assertEqual(self.titles(tasks), ["Alpha", "ALPHA 2", "beta"])

    def test_due_sort_and_status_filter(self) -> None:
        tasks = [
            make("Later", due_at=at(days=20)),
            make("Dormant", recurrence={"type": "triggered"}),
            make("Sooner", due_at=at(days=-1)),
            make("Risky", due_at=at(days=3), concrete_risk=True),
        ]
        self.assertEqual(self.titles(tasks, sort="due"), ["Sooner", "Risky", "Later", "Dormant"])
        self.assertEqual(self.titles(tasks, status="overdue"), ["Sooner"])
        self.assertEqual(self.titles(tasks, status="dormant"), ["Dormant"])
        self.assertEqual(self.titles(tasks, status="upcoming"), ["Risky"])
        with self.assertRaises(ValueError):
            model.list_tasks(tasks, now=NOW, sort="priority")
        with self.assertRaises(ValueError):
            model.list_tasks(tasks, now=NOW, status="critical")

    def test_all_excludes_done(self) -> None:
        done = model.apply_completion(make("Done", recurrence={"type": "once"}), now=NOW, user_id=None)
        self.assertEqual(self.titles([done, make("Open")]), ["Open"])
        self.assertEqual(model.list_tasks([done], now=NOW, status="done")[0]["status"], "done")


class MigrationTest(unittest.TestCase):
    V1 = {
        "data_version": 1,
        "tasks": [
            {
                "id": "a",
                "title": "Smoke detector",
                "description": "Kitchen",
                "priority": "critical",
                "due_at": "2026-12-01T09:00:00+00:00",
                "recurrence_days": 180,
                "advance_notice_days": 14,
                "completed_at": "2026-06-01T09:00:00+00:00",
                "created_at": "2026-01-01T00:00:00+00:00",
                "updated_at": "2026-06-01T09:00:00+00:00",
            },
            {
                "id": "b",
                "title": "Gutters",
                "description": None,
                "priority": "high",
                "due_at": "2026-11-10T09:00:00+00:00",
                "recurrence_days": 365,
                "advance_notice_days": 7,
                "completed_at": None,
                "created_at": "2026-01-02T00:00:00+00:00",
                "updated_at": "2026-01-02T00:00:00+00:00",
            },
            {
                "id": "c",
                "title": "Vacuum",
                "description": None,
                "priority": "normal",
                "due_at": "2026-11-19T09:00:00+00:00",
                "recurrence_days": 7,
                "advance_notice_days": 3,
                "completed_at": None,
                "created_at": "2026-01-03T00:00:00+00:00",
                "updated_at": "2026-01-03T00:00:00+00:00",
            },
            {
                "id": "d",
                "title": "Dust shelves",
                "description": None,
                "priority": "low",
                "due_at": "2027-02-01T09:00:00+00:00",
                "recurrence_days": 90,
                "advance_notice_days": 7,
                "completed_at": None,
                "created_at": "2026-01-04T00:00:00+00:00",
                "updated_at": "2026-01-04T00:00:00+00:00",
            },
        ],
    }

    def test_migrates_every_task(self) -> None:
        migrated = model.migrate_v1_to_v2(self.V1)
        self.assertEqual(set(migrated), {"tasks"})
        tasks = {task["id"]: task for task in migrated["tasks"]}
        self.assertEqual(list(tasks), ["a", "b", "c", "d"])
        for task in tasks.values():
            self.assertNotIn("priority", task)
            self.assertNotIn("recurrence_days", task)
            self.assertNotIn("completed_at", task)
            self.assertIsNone(task["area_id"])
            self.assertIsNone(task["estimated_minutes"])
            self.assertEqual(task["effort"], "medium")
            self.assertEqual(task["assignees"], [])
            self.assertIsNone(task["done_at"])
        self.assertEqual(tasks["a"]["recurrence"], {"type": "interval", "days": 180})
        self.assertEqual(tasks["a"]["advance_notice_days"], 14)
        self.assertEqual(tasks["a"]["description"], "Kitchen")
        self.assertEqual(
            tasks["a"]["history"],
            [{"completed_at": "2026-06-01T09:00:00+00:00", "actual_minutes": None, "user_id": None}],
        )
        self.assertEqual(tasks["b"]["history"], [])
        self.assertEqual([tasks[key]["concrete_risk"] for key in "abcd"], [True, True, False, False])
        self.assertEqual(tasks["a"]["created_at"], "2026-01-01T00:00:00+00:00")
        self.assertEqual(self.V1["tasks"][0]["priority"], "critical", "migration must not mutate input")

    def test_migrated_tasks_work_with_the_v2_model(self) -> None:
        tasks = model.migrate_v1_to_v2(self.V1)["tasks"]
        listed = model.list_tasks(tasks, now=NOW)
        self.assertEqual([item["title"] for item in listed], ["Gutters", "Vacuum", "Smoke detector", "Dust shelves"])
        self.assertEqual(listed[0]["status"], "overdue")
        self.assertEqual(listed[0]["last_completed_at"], None)
        self.assertEqual(listed[2]["last_completed_at"], "2026-06-01T09:00:00+00:00")
        completed = model.apply_completion(tasks[2], now=NOW, user_id="u1", actual_minutes=15)
        self.assertEqual(completed["due_at"], model.iso(NOW + timedelta(days=7)))
        updated = model.apply_changes(tasks[1], {"title": "Clean gutters"}, now=NOW)
        self.assertEqual(updated["title"], "Clean gutters")

    def test_empty_and_invalid_v1_data(self) -> None:
        self.assertEqual(model.migrate_v1_to_v2(None), {"tasks": []})
        self.assertEqual(model.migrate_v1_to_v2({"data_version": 1, "tasks": []}), {"tasks": []})
        with self.assertRaises(ValueError):
            model.migrate_v1_to_v2({"tasks": "nope"})
        with self.assertRaises(ValueError):
            model.migrate_v1_to_v2({"tasks": [{"title": "no id"}]})


if __name__ == "__main__":
    unittest.main()

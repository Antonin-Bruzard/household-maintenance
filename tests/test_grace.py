"""Unit tests for the ideal window (grace_days) and the "due" status (U8, no Home Assistant)."""
from __future__ import annotations

import importlib.util
import sys
import unittest
from copy import deepcopy
from datetime import UTC, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
COMPONENT = ROOT / "custom_components" / "household_maintenance"


def _load(name: str, filename: str):
    spec = importlib.util.spec_from_file_location(name, COMPONENT / filename)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


model = _load("household_maintenance_model_grace", "model.py")
catalog = _load("household_maintenance_catalog_grace", "catalog.py")

NOW = datetime(2026, 12, 2, 12, 0, tzinfo=UTC)
CATALOG = catalog.load_catalog(ROOT / "tests" / "fixtures" / "catalog")
FR = CATALOG.index("fr")


def at(days: float = 0, hours: float = 0) -> str:
    return model.iso(NOW + timedelta(days=days, hours=hours))


def make(title: str = "Task", **payload) -> dict:
    payload.setdefault("recurrence", {"type": "interval", "days": 30})
    if payload["recurrence"]["type"] == "interval":
        payload.setdefault("due_at", at(days=40))
    return model.build_task({"title": title, **payload}, task_id=title, now=NOW)


def activate(template_id: str = "kitchen-hood-filter", **item):
    return model.activate_template(
        FR.get(template_id), {"template_id": template_id, **item}, task_id=f"task-{template_id}", now=NOW
    )


class GraceDaysBoundsTest(unittest.TestCase):
    def test_valid_values(self) -> None:
        for value in (0, 1, 365):
            task = make(grace_days=value)
            self.assertEqual(task["grace_days"], value)

    def test_invalid_values(self) -> None:
        for value in (-1, 366, 1.5, "5", True):
            with self.subTest(value=value), self.assertRaises(ValueError):
                make(grace_days=value)

    def test_default_is_zero(self) -> None:
        self.assertEqual(make()["grace_days"], 0)

    def test_update_absent_keeps_value(self) -> None:
        task = make(grace_days=5)
        updated = model.apply_changes(task, {"title": "Renamed"}, now=NOW)
        self.assertEqual(updated["grace_days"], 5)
        changed = model.apply_changes(task, {"grace_days": 10}, now=NOW)
        self.assertEqual(changed["grace_days"], 10)


class StatusTransitionTest(unittest.TestCase):
    def test_grace_zero_keeps_current_behaviour(self) -> None:
        self.assertEqual(model.task_status(make(due_at=at(days=-1)), NOW), "overdue")
        self.assertEqual(model.task_status(make(due_at=at(hours=-3)), NOW), "due_today")
        self.assertEqual(model.task_status(make(due_at=at(days=7)), NOW), "upcoming")
        self.assertEqual(model.task_status(make(due_at=at(days=8)), NOW), "scheduled")

    def test_within_window_is_due(self) -> None:
        task = make(due_at=at(days=-3), grace_days=5)
        self.assertEqual(model.task_status(task, NOW), "due")

    def test_boundary_of_window_is_due(self) -> None:
        # due 5 days ago with 5 grace days: late_at is today -> still "due".
        task = make(due_at=at(days=-5), grace_days=5)
        self.assertEqual(model.task_status(task, NOW), "due")

    def test_past_window_is_overdue(self) -> None:
        task = make(due_at=at(days=-6), grace_days=5)
        self.assertEqual(model.task_status(task, NOW), "overdue")

    def test_due_today_is_not_due(self) -> None:
        task = make(due_at=at(hours=2), grace_days=5)
        self.assertEqual(model.task_status(task, NOW), "due_today")

    def test_days_overdue_counts_from_end_of_window(self) -> None:
        task = make(due_at=at(days=-6), grace_days=5)
        self.assertEqual(model.days_overdue(task, NOW), 1)
        self.assertEqual(model.days_overdue(make(due_at=at(days=-1)), NOW), 1)

    def test_late_at_projection(self) -> None:
        task = make(due_at=at(days=-3), grace_days=5)
        self.assertEqual(model.present(task, NOW)["late_at"], at(days=2))
        self.assertIsNone(model.present(make(recurrence={"type": "triggered"}), NOW)["late_at"])
        self.assertEqual(model.present(task, NOW)["grace_days"], 5)


class ActivationGraceTest(unittest.TestCase):
    def test_interval_default_from_template_frequency(self) -> None:
        # kitchen-hood-filter: max_days 60, days 45 -> grace 15.
        task = activate()
        self.assertEqual(task["grace_days"], 15)

    def test_interval_override(self) -> None:
        task = activate(grace_days=2)
        self.assertEqual(task["grace_days"], 2)

    def test_other_template_types_default_zero(self) -> None:
        self.assertEqual(activate("shower-seal-check")["grace_days"], 0)  # once
        self.assertEqual(activate("washing-machine-filter")["grace_days"], 0)  # triggered
        self.assertEqual(activate("green-bin", recurrence={"weekdays": [1]})["grace_days"], 0)  # weekly


class MigrationGraceTest(unittest.TestCase):
    def _v5_task(self, template_id=None, days=45):
        task = {
            "id": "t1",
            "title": "Filter",
            "recurrence": {"type": "interval", "days": days},
            "due_at": "2030-01-01T00:00:00+00:00",
            "history": [{"completed_at": "2029-01-01T00:00:00+00:00", "actual_minutes": None, "user_id": None, "declared": False}],
        }
        if template_id:
            task["template_id"] = template_id
        return {"tasks": [task]}

    def test_interval_with_template_backfills_grace(self) -> None:
        data = self._v5_task(template_id="kitchen-hood-filter", days=45)
        migrated = model.migrate_v5_to_v6(data, templates=FR)
        self.assertEqual(migrated["tasks"][0]["grace_days"], 15)

    def test_interval_without_template_is_zero(self) -> None:
        migrated = model.migrate_v5_to_v6(self._v5_task(template_id="kitchen-hood-filter", days=45))
        self.assertEqual(migrated["tasks"][0]["grace_days"], 0)

    def test_unknown_template_is_zero(self) -> None:
        migrated = model.migrate_v5_to_v6(self._v5_task(template_id="no-such"), templates=FR)
        self.assertEqual(migrated["tasks"][0]["grace_days"], 0)

    def test_non_interval_is_zero(self) -> None:
        task = {
            "id": "w",
            "title": "Weekly",
            "recurrence": {"type": "weekly", "weekdays": [0]},
            "history": [],
        }
        migrated = model.migrate_v5_to_v6({"tasks": [task]}, templates=FR)
        self.assertEqual(migrated["tasks"][0]["grace_days"], 0)

    def test_negative_window_clamped_to_zero(self) -> None:
        # max_days 30, days 45 -> max(0, -15) = 0.
        task = self._v5_task(template_id="kitchen-hood-filter", days=45)
        task["tasks"][0]["recurrence"] = {"type": "interval", "days": 45}
        migrated = model.migrate_v5_to_v6(task, templates={"kitchen-hood-filter": {"frequency": {"max_days": 30}}})
        self.assertEqual(migrated["tasks"][0]["grace_days"], 0)


class SensorCountTest(unittest.TestCase):
    def test_count_includes_due(self) -> None:
        tasks = [
            make("Overdue", due_at=at(days=-10)),
            make("Due", due_at=at(days=-3), grace_days=5),
            make("Today", due_at=at(hours=2)),
            make("Upcoming", due_at=at(days=3)),
        ]
        summary = model.due_summary(tasks, now=NOW)
        self.assertEqual(summary["count"], 3)
        statuses = [item["status"] for item in summary["tasks"]]
        self.assertEqual(statuses, ["overdue", "due_today", "due"])


class SortOrderTest(unittest.TestCase):
    def test_due_sorted_after_due_today_before_upcoming(self) -> None:
        tasks = [
            make("Upcoming short", due_at=at(days=2), estimated_minutes=5),
            make("Due", due_at=at(days=-3), grace_days=5),
            make("Overdue", due_at=at(days=-10)),
            make("Today", due_at=at(hours=2)),
        ]
        titles = [item["title"] for item in model.list_tasks(tasks, now=NOW)]
        self.assertEqual(titles, ["Overdue", "Today", "Due", "Upcoming short"])


if __name__ == "__main__":
    unittest.main()
# comment without effect (CI check)


class QaBreakTest(unittest.TestCase):
    def test_qa_break(self):
        self.assertEqual(1, 2, "QA intentional failure")

"""Unit tests for the due-tasks sensor projection (no Home Assistant needed)."""
from __future__ import annotations

import importlib.util
import sys
import unittest
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MODEL_PATH = ROOT / "custom_components" / "household_maintenance" / "model.py"

# Load model.py directly: importing the package would import Home Assistant.
_spec = importlib.util.spec_from_file_location("household_maintenance_model_sensor", MODEL_PATH)
model = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = model
_spec.loader.exec_module(model)

NOW = datetime(2026, 11, 18, 12, 0, tzinfo=UTC)
FIELDS = {"id", "title", "status", "due_at", "area_id", "estimated_minutes", "concrete_risk"}


def at(days: float = 0, hours: float = 0) -> str:
    return model.iso(NOW + timedelta(days=days, hours=hours))


def make(title: str, **payload):
    payload.setdefault("recurrence", {"type": "interval", "days": 30})
    if payload["recurrence"]["type"] == "interval":
        payload.setdefault("due_at", at(days=40))
    return model.build_task({"title": title, **payload}, task_id=title, now=NOW - timedelta(days=60))


def ids(summary) -> list[str]:
    return [task["id"] for task in summary["tasks"]]


class DueSummaryTest(unittest.TestCase):
    def test_empty_store(self) -> None:
        self.assertEqual(model.due_summary([], now=NOW), {"count": 0, "tasks": []})

    def test_count_includes_only_overdue_and_due_today(self) -> None:
        tasks = [
            make("Overdue", due_at=at(days=-3)),
            make("Today", due_at=at(hours=-2)),
            make("Upcoming", due_at=at(days=2)),
            make("Scheduled", due_at=at(days=40)),
            make("Unscheduled", recurrence={"type": "once"}),
            make("Dormant", recurrence={"type": "triggered"}),
        ]
        summary = model.due_summary(tasks, now=NOW)
        self.assertEqual(summary["count"], 2)
        self.assertEqual(ids(summary), ["Overdue", "Today", "Upcoming"])

    def test_attribute_follows_computed_order_and_is_limited_to_three(self) -> None:
        tasks = [
            make("Upcoming long", due_at=at(days=1), estimated_minutes=60),
            make("Upcoming short", due_at=at(days=3), estimated_minutes=5),
            make("Today", due_at=at()),
            make("Overdue a bit", due_at=at(days=-1), recurrence={"type": "interval", "days": 30}),
            make("Risky today", due_at=at(), concrete_risk=True),
        ]
        summary = model.due_summary(tasks, now=NOW)
        self.assertEqual(summary["count"], 3)
        self.assertEqual(ids(summary), ["Risky today", "Overdue a bit", "Today"])
        expected = [item["id"] for item in model.list_tasks(tasks, now=NOW)][:3]
        self.assertEqual(ids(summary), expected)

    def test_upcoming_tasks_fill_the_attribute_but_not_the_count(self) -> None:
        tasks = [
            make("Upcoming long", due_at=at(days=1), estimated_minutes=60),
            make("Upcoming short", due_at=at(days=3), estimated_minutes=5),
            make("Scheduled", due_at=at(days=20)),
        ]
        summary = model.due_summary(tasks, now=NOW)
        self.assertEqual(summary["count"], 0)
        self.assertEqual(ids(summary), ["Upcoming short", "Upcoming long"])

    def test_done_dormant_and_scheduled_tasks_are_excluded(self) -> None:
        once = make("Done", recurrence={"type": "once"}, due_at=at(days=-5))
        once = model.apply_completion(once, now=NOW, user_id=None)
        tasks = [once, make("Dormant", recurrence={"type": "triggered"}), make("Scheduled")]
        self.assertEqual(model.due_summary(tasks, now=NOW), {"count": 0, "tasks": []})

    def test_triggered_task_is_counted_once_triggered(self) -> None:
        task = make("Hang out laundry", recurrence={"type": "triggered"})
        self.assertEqual(model.due_summary([task], now=NOW)["count"], 0)
        triggered = model.apply_trigger(task, now=NOW)
        summary = model.due_summary([triggered], now=NOW)
        self.assertEqual(summary["count"], 1)
        self.assertEqual(summary["tasks"][0]["status"], "due_today")
        done = model.apply_completion(triggered, now=NOW, user_id=None)
        self.assertEqual(model.due_summary([done], now=NOW)["count"], 0)

    def test_tasks_are_reduced_to_the_public_fields(self) -> None:
        task = make(
            "Smoke detector",
            due_at=at(days=-2),
            area_id="kitchen",
            estimated_minutes=10,
            concrete_risk=True,
            description="Private details",
            assignees=["user-1"],
        )
        (item,) = model.due_summary([task], now=NOW)["tasks"]
        self.assertEqual(set(item), FIELDS)
        self.assertEqual(
            item,
            {
                "id": "Smoke detector",
                "title": "Smoke detector",
                "status": "overdue",
                "due_at": at(days=-2),
                "area_id": "kitchen",
                "estimated_minutes": 10,
                "concrete_risk": True,
            },
        )

    def test_custom_limit(self) -> None:
        tasks = [make(f"Task {index}", due_at=at(days=-index)) for index in range(1, 6)]
        self.assertEqual(model.due_summary(tasks, now=NOW)["count"], 5)
        self.assertEqual(len(model.due_summary(tasks, now=NOW)["tasks"]), 3)
        self.assertEqual(len(model.due_summary(tasks, now=NOW, limit=5)["tasks"]), 5)
        self.assertEqual(model.due_summary(tasks, now=NOW, limit=0)["tasks"], [])

    def test_status_uses_the_local_calendar_day(self) -> None:
        paris = timezone(timedelta(hours=1))
        # 23:30 UTC on 18 Nov is already 19 Nov in UTC+1.
        late_evening = datetime(2026, 11, 18, 23, 30, tzinfo=UTC)
        task = make("Bins", due_at="2026-11-19T07:00:00+00:00")
        self.assertEqual(model.due_summary([task], now=late_evening)["count"], 0)
        self.assertEqual(model.due_summary([task], now=late_evening.astimezone(paris))["count"], 1)

    def test_summary_does_not_mutate_stored_tasks(self) -> None:
        task = make("Overdue", due_at=at(days=-3))
        before = dict(task)
        model.due_summary([task], now=NOW)
        self.assertEqual(task, before)
        self.assertNotIn("status", task)


if __name__ == "__main__":
    unittest.main()

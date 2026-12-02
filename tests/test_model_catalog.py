"""Unit tests for catalog-linked tasks in the task model (store schema v3)."""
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


# Load the modules directly: importing the package would import Home Assistant.
model = _load("household_maintenance_model_catalog", "model.py")
catalog = _load("household_maintenance_catalog_model", "catalog.py")

NOW = datetime(2026, 11, 18, 12, 0, tzinfo=UTC)
CATALOG = catalog.load_catalog(ROOT / "tests" / "fixtures" / "catalog")
FR = CATALOG.index("fr")


def at(days: float = 0) -> str:
    return model.iso(NOW + timedelta(days=days))


def activate(template_id: str = "kitchen-hood-filter", templates=FR, **item):
    return model.activate_template(
        templates.get(template_id), {"template_id": template_id, **item}, task_id=f"task-{template_id}", now=NOW
    )


class ActivationTest(unittest.TestCase):
    def test_copies_template_defaults_and_link(self) -> None:
        task = activate()
        self.assertEqual(task["title"], "Nettoyer le filtre de la hotte")
        self.assertIsNone(task["description"])
        self.assertEqual(task["recurrence"], {"type": "interval", "days": 45})
        self.assertEqual(task["advance_notice_days"], 7)
        self.assertEqual(task["estimated_minutes"], 15)
        self.assertEqual(task["effort"], "low")
        self.assertFalse(task["concrete_risk"])
        self.assertIsNone(task["area_id"])
        self.assertEqual(task["assignees"], [])
        self.assertEqual(task["template_id"], "kitchen-hood-filter")
        self.assertEqual(task["template_revision_seen"], 2)
        self.assertEqual(task["history"], [])
        self.assertEqual(task["id"], "task-kitchen-hood-filter")

    def test_language_of_the_template_sets_the_title(self) -> None:
        self.assertEqual(activate(templates=CATALOG.index("en"))["title"], "Clean the cooker hood filter")

    def test_item_overrides(self) -> None:
        task = model.activate_template(
            FR["kitchen-hood-filter"],
            {
                "template_id": "kitchen-hood-filter",
                "area_id": "kitchen",
                "title": "Filtre de la hotte (bas)",
                "estimated_minutes": 30,
                "assignees": ["u1"],
                "recurrence_days": 60,
            },
            task_id="t",
            now=NOW,
            area_ids={"kitchen"},
            user_ids={"u1"},
        )
        self.assertEqual(task["area_id"], "kitchen")
        self.assertEqual(task["title"], "Filtre de la hotte (bas)")
        self.assertEqual(task["estimated_minutes"], 30)
        self.assertEqual(task["assignees"], ["u1"])
        self.assertEqual(task["recurrence"], {"type": "interval", "days": 60})
        self.assertEqual(task["due_at"], at(60))

    def test_default_due_date_c6(self) -> None:
        # (3) neither last_done_at nor concrete risk: now + days
        self.assertEqual(activate()["due_at"], at(45))
        # (2) concrete risk: due now
        self.assertEqual(activate("smoke-detector-test")["due_at"], at(0))
        # (1) last_done_at wins, even over concrete risk, and may be in the past
        self.assertEqual(activate(last_done_at=at(-10))["due_at"], at(35))
        self.assertEqual(activate("smoke-detector-test", last_done_at=at(-100))["due_at"], at(-72))
        self.assertEqual(model.task_status(activate(last_done_at=at(-100)), NOW), "overdue")
        # recurrence_days is used for the default
        self.assertEqual(activate(recurrence_days=10, last_done_at=at(-3))["due_at"], at(7))
        # an explicit due_at always wins
        self.assertEqual(activate(due_at=at(3), last_done_at=at(-100))["due_at"], at(3))
        self.assertEqual(activate("smoke-detector-test", due_at=None)["due_at"], at(0))

    def test_once_and_triggered_templates(self) -> None:
        once = activate("shower-seal-check")
        self.assertIsNone(once["due_at"])
        self.assertEqual(model.task_status(once, NOW), "unscheduled")
        self.assertEqual(activate("shower-seal-check", due_at=at(5))["due_at"], at(5))
        triggered = activate("washing-machine-filter", last_done_at=at(-2))
        self.assertIsNone(triggered["due_at"])
        self.assertEqual(model.task_status(triggered, NOW), "dormant")
        self.assertEqual(len(triggered["history"]), 1)
        with self.assertRaisesRegex(ValueError, "triggered"):
            activate("washing-machine-filter", due_at=at(1))
        with self.assertRaisesRegex(ValueError, "recurrence_days"):
            activate("shower-seal-check", recurrence_days=10)

    def test_last_done_at_creates_a_declared_entry(self) -> None:
        task = activate(last_done_at="2026-11-01T08:00:00+01:00")
        self.assertEqual(
            task["history"],
            [{"kind": "completed", "completed_at": "2026-11-01T07:00:00+00:00", "actual_minutes": None, "user_id": None, "member_id": None, "declared": True}],
        )

    def test_rejected_items(self) -> None:
        cases = {
            "unknown template": lambda: activate("no-such-template"),
            "retired": lambda: activate("light-bulb-dusting"),
            "future last_done_at": lambda: activate(last_done_at=at(1)),
            "bad last_done_at": lambda: activate(last_done_at="yesterday"),
            "null last_done_at": lambda: activate(last_done_at=None),
            "bad recurrence_days": lambda: activate(recurrence_days=0),
            "bad title": lambda: activate(title=" "),
            "bad minutes": lambda: activate(estimated_minutes=601),
            "unknown field": lambda: activate(effort="high"),
            "template mismatch": lambda: model.activate_template(
                FR["smoke-detector-test"], {"template_id": "kitchen-hood-filter"}, task_id="x", now=NOW
            ),
            "missing template_id": lambda: model.activate_template(FR["kitchen-hood-filter"], {}, task_id="x", now=NOW),
            "not an object": lambda: model.activate_template(FR["kitchen-hood-filter"], [], task_id="x", now=NOW),
            "unknown area": lambda: model.activate_template(
                FR["kitchen-hood-filter"], {"template_id": "kitchen-hood-filter", "area_id": "attic"},
                task_id="x", now=NOW, area_ids={"kitchen"},
            ),
        }
        for name, call in cases.items():
            with self.subTest(name), self.assertRaises(ValueError):
                call()

    def test_template_activations(self) -> None:
        plain = model.build_task({"title": "Plain", "recurrence": {"type": "once"}}, task_id="plain", now=NOW)
        first = activate()
        second = {**activate(area_id="garage"), "id": "second"}
        self.assertEqual(
            model.template_activations([plain, first, second]),
            {
                "kitchen-hood-filter": [
                    {"task_id": "task-kitchen-hood-filter", "area_id": None},
                    {"task_id": "second", "area_id": "garage"},
                ]
            },
        )
        self.assertIsNone(plain["template_id"])
        self.assertIsNone(plain["template_revision_seen"])


class DeclaredHistoryTest(unittest.TestCase):
    def interval_task(self):
        return model.build_task(
            {"title": "Gutters", "recurrence": {"type": "interval", "days": 30}, "due_at": at(10)}, task_id="g", now=NOW
        )

    def test_update_with_last_done_at_recomputes_interval_due(self) -> None:
        task = model.apply_changes(self.interval_task(), {"last_done_at": at(-5)}, now=NOW)
        self.assertEqual(task["due_at"], at(25))
        self.assertEqual(task["history"][0]["declared"], True)
        self.assertEqual(model.present(task, NOW)["last_completed_at"], at(-5))

    def test_explicit_due_and_new_recurrence_in_the_same_update(self) -> None:
        task = model.apply_changes(self.interval_task(), {"last_done_at": at(-5), "due_at": at(2)}, now=NOW)
        self.assertEqual(task["due_at"], at(2))
        task = model.apply_changes(
            self.interval_task(), {"last_done_at": at(-5), "recurrence": {"type": "interval", "days": 7}}, now=NOW
        )
        self.assertEqual(task["due_at"], at(2))

    def test_older_declared_date_keeps_the_latest_completion(self) -> None:
        task = model.apply_completion(self.interval_task(), now=NOW - timedelta(days=1), user_id="u1", actual_minutes=20)
        task = model.apply_changes(task, {"last_done_at": at(-40)}, now=NOW)
        self.assertEqual([entry["declared"] for entry in task["history"]], [True, False], "history stays chronological")
        self.assertEqual(task["due_at"], at(29))
        self.assertEqual(model.present(task, NOW)["last_completed_at"], at(-1))
        self.assertEqual(model.latest_completion(task), at(-1))

    def test_same_declared_date_is_not_duplicated(self) -> None:
        task = model.apply_changes(self.interval_task(), {"last_done_at": at(-5)}, now=NOW)
        task = model.apply_changes(task, {"last_done_at": at(-5)}, now=NOW)
        self.assertEqual(len(task["history"]), 1)

    def test_last_done_at_on_other_recurrences_only_adds_history(self) -> None:
        once = model.build_task({"title": "Once", "recurrence": {"type": "once"}}, task_id="o", now=NOW)
        updated = model.apply_changes(once, {"last_done_at": at(-1)}, now=NOW)
        self.assertIsNone(updated["due_at"])
        self.assertEqual(model.task_status(updated, NOW), "unscheduled")
        self.assertEqual(len(updated["history"]), 1)

    def test_update_rejects_invalid_last_done_at(self) -> None:
        for value in (at(1), "nope", None, "2026-11-01T08:00:00"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                model.apply_changes(self.interval_task(), {"last_done_at": value}, now=NOW)

    def test_measured_history_excludes_declared_entries(self) -> None:
        task = model.apply_changes(self.interval_task(), {"last_done_at": at(-40)}, now=NOW)
        task = model.apply_completion(task, now=NOW, user_id="u1", actual_minutes=12)
        measured = model.measured_history(task)
        self.assertEqual(len(task["history"]), 2)
        self.assertEqual(measured, [{"kind": "completed", "completed_at": at(0), "actual_minutes": 12, "user_id": "u1", "member_id": None, "declared": False}])

    def test_projection_exposes_declared_on_every_entry(self) -> None:
        legacy = self.interval_task()
        legacy["history"] = [{"completed_at": at(-3), "actual_minutes": None, "user_id": None}]
        item = model.present(legacy, NOW)
        self.assertEqual(item["history"][0]["declared"], False)
        self.assertIsNone(item["frequency_proposal"])
        self.assertIsNone(item["template_id"])


class FrequencyProposalTest(unittest.TestCase):
    def setUp(self) -> None:
        self.template = deepcopy(FR["kitchen-hood-filter"])  # revision 2, 45 days
        self.task = activate()
        self.templates = {"kitchen-hood-filter": self.template}

    def newer(self, days: int = 60, revision: int = 3):
        self.template["revision"] = revision
        self.template["defaults"]["recurrence"]["days"] = days

    def test_no_proposal_for_the_activated_revision(self) -> None:
        self.assertIsNone(model.frequency_proposal(self.task, self.template))

    def test_proposal_when_revision_is_newer_and_days_differ(self) -> None:
        self.newer()
        expected = {"template_revision": 3, "recommended_days": 60}
        self.assertEqual(model.frequency_proposal(self.task, self.template), expected)
        listed = model.list_tasks([self.task], now=NOW, templates=self.templates)
        self.assertEqual(listed[0]["frequency_proposal"], expected)
        self.assertIsNone(model.list_tasks([self.task], now=NOW)[0]["frequency_proposal"])

    def test_no_proposal_when_days_are_equal(self) -> None:
        self.newer(days=45)
        self.assertIsNone(model.frequency_proposal(self.task, self.template))

    def test_no_proposal_for_non_interval_tasks_or_templates(self) -> None:
        self.newer()
        once = model.apply_changes(self.task, {"recurrence": {"type": "once"}}, now=NOW)
        self.assertIsNone(model.frequency_proposal(once, self.template))
        self.template["defaults"]["recurrence"] = {"type": "once"}
        self.assertIsNone(model.frequency_proposal(self.task, self.template))
        self.assertIsNone(model.frequency_proposal(self.task, None))
        unlinked = {**self.task, "template_id": None}
        self.assertIsNone(model.frequency_proposal(unlinked, self.template))

    def test_retired_templates_still_propose(self) -> None:
        self.newer()
        self.template["retired"] = True
        self.assertIsNotNone(model.frequency_proposal(self.task, self.template))

    def test_dismiss_keeps_frequency_and_is_offered_once(self) -> None:
        self.newer()
        dismissed = model.apply_frequency_decision(self.task, self.template, accept=False, now=NOW)
        self.assertEqual(dismissed["recurrence"], {"type": "interval", "days": 45})
        self.assertEqual(dismissed["due_at"], self.task["due_at"])
        self.assertEqual(dismissed["template_revision_seen"], 3)
        self.assertIsNone(model.frequency_proposal(dismissed, self.template))
        with self.assertRaisesRegex(ValueError, "no frequency proposal"):
            model.apply_frequency_decision(dismissed, self.template, accept=True, now=NOW)
        self.newer(days=30, revision=4)
        self.assertEqual(model.frequency_proposal(dismissed, self.template), {"template_revision": 4, "recommended_days": 30})

    def test_accept_without_completion_keeps_due_date(self) -> None:
        self.newer()
        accepted = model.apply_frequency_decision(self.task, self.template, accept=True, now=NOW)
        self.assertEqual(accepted["recurrence"], {"type": "interval", "days": 60})
        self.assertEqual(accepted["due_at"], self.task["due_at"])
        self.assertEqual(accepted["template_revision_seen"], 3)
        self.assertIsNone(model.frequency_proposal(accepted, self.template))

    def test_accept_recomputes_due_from_latest_completion(self) -> None:
        self.newer()
        task = model.apply_changes(self.task, {"last_done_at": at(-10)}, now=NOW)
        accepted = model.apply_frequency_decision(task, self.template, accept=True, now=NOW)
        self.assertEqual(accepted["due_at"], at(50))

    def test_accept_must_be_boolean(self) -> None:
        self.newer()
        with self.assertRaises(ValueError):
            model.apply_frequency_decision(self.task, self.template, accept="yes", now=NOW)


class MigrationV3Test(unittest.TestCase):
    V2 = {
        "tasks": [
            {
                "id": "a",
                "title": "Smoke detector",
                "description": None,
                "area_id": "hall",
                "recurrence": {"type": "interval", "days": 180},
                "due_at": "2026-12-01T09:00:00+00:00",
                "advance_notice_days": 14,
                "estimated_minutes": 5,
                "effort": "low",
                "assignees": ["u1"],
                "concrete_risk": True,
                "history": [{"completed_at": "2026-06-01T09:00:00+00:00", "actual_minutes": 4, "user_id": "u1"}],
                "done_at": None,
                "created_at": "2026-01-01T00:00:00+00:00",
                "updated_at": "2026-06-01T09:00:00+00:00",
            },
            {
                "id": "b",
                "title": "Laundry",
                "description": None,
                "area_id": None,
                "recurrence": {"type": "triggered"},
                "due_at": None,
                "advance_notice_days": 7,
                "estimated_minutes": None,
                "effort": "medium",
                "assignees": [],
                "concrete_risk": False,
                "history": [],
                "done_at": None,
                "created_at": "2026-01-02T00:00:00+00:00",
                "updated_at": "2026-01-02T00:00:00+00:00",
            },
        ]
    }

    def test_adds_v3_defaults_and_keeps_everything_else(self) -> None:
        migrated = model.migrate_v2_to_v3(self.V2)
        self.assertEqual(set(migrated), {"tasks"})
        a, b = migrated["tasks"]
        for task, original in ((a, self.V2["tasks"][0]), (b, self.V2["tasks"][1])):
            self.assertIsNone(task["template_id"])
            self.assertIsNone(task["template_revision_seen"])
            for key, value in original.items():
                if key != "history":
                    self.assertEqual(task[key], value)
        self.assertEqual(
            a["history"],
            [{"completed_at": "2026-06-01T09:00:00+00:00", "actual_minutes": 4, "user_id": "u1", "declared": False}],
        )
        self.assertEqual(b["history"], [])
        self.assertNotIn("declared", self.V2["tasks"][0]["history"][0], "migration must not mutate input")

    def test_v1_to_v3_chain(self) -> None:
        v1 = {
            "data_version": 1,
            "tasks": [
                {
                    "id": "old",
                    "title": "Gutters",
                    "priority": "high",
                    "due_at": "2026-11-10T09:00:00+00:00",
                    "recurrence_days": 365,
                    "completed_at": "2025-11-10T09:00:00+00:00",
                }
            ],
        }
        task = model.migrate_v2_to_v3(model.migrate_v1_to_v2(v1))["tasks"][0]
        self.assertIsNone(task["template_id"])
        self.assertEqual(task["history"][0]["declared"], False)
        self.assertTrue(task["concrete_risk"])
        listed = model.list_tasks([task], now=NOW, templates=FR)
        self.assertEqual(listed[0]["last_completed_at"], "2025-11-10T09:00:00+00:00")

    def test_migrated_tasks_work_with_the_v3_model(self) -> None:
        tasks = model.migrate_v2_to_v3(self.V2)["tasks"]
        completed = model.apply_completion(tasks[0], now=NOW, user_id="u2")
        self.assertEqual(completed["history"][-1]["declared"], False)
        updated = model.apply_changes(tasks[0], {"last_done_at": at(-1)}, now=NOW)
        self.assertEqual(updated["due_at"], at(179))

    def test_empty_and_invalid_v2_data(self) -> None:
        self.assertEqual(model.migrate_v2_to_v3(None), {"tasks": []})
        self.assertEqual(model.migrate_v2_to_v3({"tasks": []}), {"tasks": []})
        for invalid in ({"tasks": "nope"}, {"tasks": [{"title": "no id"}]}, {"tasks": [{"id": "x", "history": "bad"}]}, []):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                model.migrate_v2_to_v3(invalid)


if __name__ == "__main__":
    unittest.main()

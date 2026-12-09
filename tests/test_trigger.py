"""Unit tests for the entity trigger of triggered tasks (no Home Assistant)."""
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


model = _load("household_maintenance_model_trigger", "model.py")
catalog = _load("household_maintenance_catalog_trigger", "catalog.py")

NOW = datetime(2026, 12, 2, 12, 0, tzinfo=UTC)


def at(minutes: float) -> datetime:
    return NOW + timedelta(minutes=minutes)


def state_trigger(**overrides):
    trigger = {"type": "state", "entity_id": "input_boolean.wake", "to": "on"}
    trigger.update(overrides)
    return trigger


def cycle_trigger(**overrides):
    trigger = {
        "type": "cycle_end",
        "entity_id": "sensor.washer_power",
        "start_above_w": 10,
        "start_for_min": 5,
        "end_below_w": 3,
        "end_for_min": 5,
    }
    trigger.update(overrides)
    return trigger


class StateTriggerTest(unittest.TestCase):
    def test_fires_only_on_a_transition_to_the_target_value(self) -> None:
        state = model.default_trigger_state()

        state, fired = model.advance_trigger(state_trigger(), state, "off", now=at(0))
        self.assertFalse(fired)
        self.assertEqual(state["last_value"], "off")

        state, fired = model.advance_trigger(state_trigger(), state, "on", now=at(1))
        self.assertTrue(fired)
        self.assertEqual(state["last_fired_at"], model.iso(at(1)))

        state, fired = model.advance_trigger(state_trigger(), state, "on", now=at(2))
        self.assertFalse(fired)

    def test_already_in_target_state_at_startup_does_not_fire(self) -> None:
        state = model.prime_trigger(state_trigger(), model.default_trigger_state(), "on", now=at(0))
        self.assertEqual(state["last_value"], "on")
        self.assertIsNone(state["last_fired_at"])
        state, fired = model.advance_trigger(state_trigger(), state, "on", now=at(1))
        self.assertFalse(fired)

    def test_unavailable_freezes_and_return_to_target_is_a_new_transition(self) -> None:
        state = {"last_value": "off", "unavailable": False}
        state, fired = model.advance_trigger(state_trigger(), state, None, now=at(0))
        self.assertFalse(fired)
        self.assertTrue(state["unavailable"])
        self.assertIsNone(state["last_value"])

        state, fired = model.advance_trigger(state_trigger(), state, "on", now=at(1))
        self.assertTrue(fired)
        self.assertFalse(state["unavailable"])


class CycleEndTriggerTest(unittest.TestCase):
    def test_false_start_shorter_than_the_start_duration(self) -> None:
        state = model.default_trigger_state()
        state, fired = model.advance_trigger(cycle_trigger(), state, 50, now=at(0))
        self.assertFalse(fired)
        self.assertEqual(state["phase"], "idle")

        state, fired = model.advance_trigger(cycle_trigger(), state, 0, now=at(2))
        self.assertFalse(fired)
        self.assertIsNone(state["pending_since"])

    def test_start_then_end_of_cycle(self) -> None:
        state = model.default_trigger_state()
        state, _ = model.advance_trigger(cycle_trigger(), state, 50, now=at(0))
        state, fired = model.advance_trigger(cycle_trigger(), state, 50, now=at(5))
        self.assertFalse(fired)
        self.assertEqual(state["phase"], "started")
        self.assertEqual(state["since"], model.iso(at(5)))

        state, fired = model.advance_trigger(cycle_trigger(), state, 1, now=at(6))
        self.assertFalse(fired)
        state, fired = model.advance_trigger(cycle_trigger(), state, 1, now=at(10))
        self.assertFalse(fired)
        state, fired = model.advance_trigger(cycle_trigger(), state, 1, now=at(11))
        self.assertTrue(fired)
        self.assertEqual(state["phase"], "idle")
        self.assertEqual(state["last_fired_at"], model.iso(at(11)))

    def test_deadline_shifts_while_unavailable(self) -> None:
        state = model.default_trigger_state()
        state, _ = model.advance_trigger(cycle_trigger(), state, 50, now=at(0))
        state, _ = model.advance_trigger(cycle_trigger(), state, 50, now=at(5))
        self.assertEqual(state["phase"], "started")

        state, _ = model.advance_trigger(cycle_trigger(), state, 1, now=at(6))
        self.assertEqual(state["pending_since"], model.iso(at(6)))
        state, fired = model.advance_trigger(cycle_trigger(), state, None, now=at(8))
        self.assertFalse(fired)
        self.assertTrue(state["unavailable"])
        # Still unavailable: the end timer must not progress.
        state, fired = model.advance_trigger(cycle_trigger(), state, None, now=at(30))
        self.assertFalse(fired)
        # Back at 8 minutes, the pending start is shifted by the 22 minute pause.
        state, fired = model.advance_trigger(cycle_trigger(), state, 1, now=at(30))
        self.assertFalse(fired)
        self.assertEqual(state["pending_since"], model.iso(at(28)))

    def test_resume_after_restart_keeps_the_started_phase(self) -> None:
        started = {
            **model.default_trigger_state(),
            "phase": "started",
            "since": model.iso(at(0)),
            "pending_since": model.iso(at(1)),
        }
        primed = model.prime_trigger(cycle_trigger(), started, 1, now=at(60))
        self.assertEqual(primed["phase"], "started")
        self.assertEqual(primed["pending_since"], model.iso(at(60)))

        state, fired = model.advance_trigger(cycle_trigger(), primed, 1, now=at(64))
        self.assertFalse(fired)
        state, fired = model.advance_trigger(cycle_trigger(), state, 1, now=at(65))
        self.assertTrue(fired)

    def test_zero_durations_start_and_fire_on_the_same_sample(self) -> None:
        trigger = cycle_trigger(start_for_min=0, end_for_min=0)
        state, fired = model.advance_trigger(trigger, model.default_trigger_state(), 50, now=at(0))
        self.assertFalse(fired)
        self.assertEqual(state["phase"], "started")
        state, fired = model.advance_trigger(trigger, state, 1, now=at(1))
        self.assertTrue(fired)
        self.assertEqual(state["phase"], "idle")

    def test_deadline_only_exists_for_a_pending_cycle(self) -> None:
        state = model.default_trigger_state()
        self.assertIsNone(model.trigger_next_deadline(cycle_trigger(), state))
        state, _ = model.advance_trigger(cycle_trigger(), state, 50, now=at(0))
        self.assertEqual(model.trigger_next_deadline(cycle_trigger(), state), at(5))


class ValidationTest(unittest.TestCase):
    def _task(self, **overrides):
        payload = {"title": "Dishwasher", "recurrence": {"type": "triggered"}}
        payload.update(overrides)
        return model.build_task(payload, task_id="t1", now=NOW)

    def test_accepts_valid_triggers(self) -> None:
        task = self._task(trigger=state_trigger())
        self.assertEqual(task["trigger"], state_trigger())
        task = self._task(trigger=cycle_trigger())
        self.assertEqual(task["trigger"], {**cycle_trigger(), "end_count": 1, "max_minutes": 0})

    def test_rejects_invalid_triggers(self) -> None:
        invalid = [
            {"type": "state", "entity_id": "not an entity", "to": "on"},
            {"type": "state", "entity_id": "input_boolean.wake", "to": ""},
            {"type": "state", "entity_id": "input_boolean.wake", "to": "x" * 65},
            state_trigger(entity_id="a" * 256 + ".b"),
            {"type": "state", "entity_id": "input_boolean.wake", "to": "on", "extra": 1},
            cycle_trigger(start_above_w=100001),
            cycle_trigger(end_below_w=10),
            cycle_trigger(start_for_min=241),
            cycle_trigger(end_below_w=-1),
            {"type": "unknown", "entity_id": "input_boolean.wake"},
        ]
        for trigger in invalid:
            with self.assertRaises(ValueError, msg=trigger):
                self._task(trigger=trigger)

    def test_trigger_is_refused_on_a_non_triggered_task(self) -> None:
        with self.assertRaises(ValueError):
            model.build_task(
                {"title": "Daily", "recurrence": {"type": "interval", "days": 7}, "due_at": model.iso(NOW), "trigger": state_trigger()},
                task_id="t1",
                now=NOW,
            )

    def test_unknown_entity_is_refused_when_the_registry_is_known(self) -> None:
        with self.assertRaises(ValueError):
            model.build_task(
                {"title": "Dishwasher", "recurrence": {"type": "triggered"}, "trigger": state_trigger()},
                task_id="t1",
                now=NOW,
                entity_ids={"input_boolean.other"},
            )

    def test_new_trigger_state_is_idle(self) -> None:
        task = self._task(trigger=state_trigger())
        self.assertEqual(task["trigger_state"]["phase"], "idle")
        self.assertFalse(task["trigger_state"]["unavailable"])


class MigrationTest(unittest.TestCase):
    def test_v4_store_migrates_to_v5_without_losing_tasks(self) -> None:
        data = {
            "tasks": [
                {
                    "id": "old",
                    "title": "Old task",
                    "description": None,
                    "area_id": None,
                    "recurrence": {"type": "interval", "days": 30},
                    "due_at": model.iso(NOW),
                    "advance_notice_days": 7,
                    "estimated_minutes": None,
                    "effort": "medium",
                    "assignees": [],
                    "concrete_risk": False,
                    "template_id": None,
                    "template_revision_seen": None,
                    "anchor": None,
                    "history": [],
                    "done_at": None,
                    "created_at": model.iso(NOW),
                    "updated_at": model.iso(NOW),
                }
            ]
        }
        migrated = model.migrate_v4_to_v5(data)
        task = migrated["tasks"][0]
        self.assertEqual(task["id"], "old")
        self.assertIsNone(task["trigger"])
        self.assertEqual(task["trigger_state"], model.default_trigger_state())
        self.assertNotIn("trigger", data["tasks"][0])
        # A migrated task stays valid for the load-time re-validation.
        model.validate_stored_task(task)


class CatalogTriggerHintTest(unittest.TestCase):
    def setUp(self) -> None:
        self.catalog = catalog.load_catalog(COMPONENT / "catalog")
        self.templates = {t["id"]: t for t in self.catalog.for_language("fr")[1]}

    def test_real_catalog_triggered_templates_carry_a_hint(self) -> None:
        for template_id in ("kitchen-dishwasher-empty", "laundry-hang", "laundry-dryer-lint"):
            template = self.templates[template_id]
            self.assertEqual(template["defaults"]["recurrence"]["type"], "triggered")
            self.assertEqual(template["trigger_hint"]["type"], "cycle_end")
            self.assertEqual(template["revision"], 2)

    def test_hint_has_no_entity_and_is_identical_in_both_languages(self) -> None:
        english = {t["id"]: t for t in self.catalog.for_language("en")[1]}
        for template_id in ("kitchen-dishwasher-empty", "laundry-hang", "laundry-dryer-lint"):
            hint = self.templates[template_id]["trigger_hint"]
            self.assertNotIn("entity_id", hint)
            self.assertEqual(hint, english[template_id]["trigger_hint"])

    def test_invalid_hint_is_rejected(self) -> None:
        template = deepcopy(self.templates["kitchen-dishwasher-empty"])
        template["trigger_hint"]["end_below_w"] = template["trigger_hint"]["start_above_w"]
        with self.assertRaises(catalog.CatalogError):
            catalog.validate_template(template)
        template = deepcopy(self.templates["kitchen-dishwasher-empty"])
        template["defaults"]["recurrence"] = {"type": "interval", "days": 7}
        with self.assertRaises(catalog.CatalogError):
            catalog.validate_template(template)


if __name__ == "__main__":
    unittest.main()

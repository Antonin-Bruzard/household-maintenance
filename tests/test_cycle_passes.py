"""``cycle_end`` with several passes and a maximum duration (no Home Assistant)."""
from __future__ import annotations

import importlib.util
import sys
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path

COMPONENT = Path(__file__).resolve().parents[1] / "custom_components" / "household_maintenance"
spec = importlib.util.spec_from_file_location("household_maintenance_model_passes", COMPONENT / "model.py")
model = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = model
spec.loader.exec_module(model)

NOW = datetime(2026, 12, 9, 12, 0, tzinfo=UTC)


def at(minutes: float) -> datetime:
    return NOW + timedelta(minutes=minutes)


def trigger(**overrides):
    value = {
        "type": "cycle_end",
        "entity_id": "sensor.dishwasher_power",
        "start_above_w": 30,
        "start_for_min": 1,
        "end_below_w": 10,
        "end_for_min": 5,
    }
    value.update(overrides)
    return model.validate_trigger(value)


def replay(config, samples, end_minute):
    """Feed ``(minute, watts)`` changes like Home Assistant does, timers included."""
    state = model.default_trigger_state()
    fired = []
    value = None
    for minute, power in [*samples, (end_minute, None)]:
        while True:
            deadline = model.trigger_next_deadline(config, state)
            if deadline is None or deadline > at(minute):
                break
            state, done = model.advance_trigger(config, state, value, now=deadline)
            if done:
                fired.append((deadline - NOW).total_seconds() / 60)
        if power is None:
            break
        value = power
        state, done = model.advance_trigger(config, state, value, now=at(minute))
        if done:
            fired.append(minute)
    return fired, state


def dishwasher_profile():
    """Eco programme: end of washing at 2 h 27, door opening one hour later."""
    samples = [(0, 35)]
    # Pre-wash pump, 20 to 40 W, with dips to 5-8 W shorter than 3 minutes.
    for start in range(4, 30, 6):
        samples += [(start, 6), (start + 2, 38), (start + 4, 22)]
    samples += [(30, 2000), (50, 35), (80, 7), (82, 30), (100, 2050), (118, 33)]
    # End of washing: small 18-20 W peaks for about 10 minutes.
    samples += [(147, 19), (149, 6), (151, 20), (153, 7), (155, 18), (157, 3.5)]
    # Drying plateau at 3-4 W for one hour, then the automatic door opening.
    samples += [(180, 4), (200, 3), (217, 14), (218, 25), (219, 17), (220, 4), (230, 0)]
    return samples


class DishwasherTest(unittest.TestCase):
    def test_two_passes_fire_after_the_door_opening(self) -> None:
        fired, state = replay(trigger(end_count=2), dishwasher_profile(), 300)
        self.assertEqual(fired, [225], "5 minutes after the door peak ends at 3 h 40")
        self.assertEqual(state["phase"], "idle")
        self.assertEqual(state["end_passes"], 0)

    def test_one_pass_would_fire_at_the_start_of_drying(self) -> None:
        fired, _state = replay(trigger(), dishwasher_profile(), 300)
        self.assertEqual(fired, [162], "5 minutes after drying starts at minute 157")

    def test_counter_is_exposed_during_the_drying(self) -> None:
        config = trigger(end_count=2)
        _fired, state = replay(config, [s for s in dishwasher_profile() if s[0] <= 200], 210)
        self.assertEqual(model.public_trigger_state(state)["end_passes"], 1)
        self.assertEqual(state["phase"], "started")


class PassTest(unittest.TestCase):
    def test_a_pass_needs_the_power_back_at_the_threshold(self) -> None:
        # 4 -> 3 -> 9.9 W stays below 10 W: a single pass however long it lasts.
        fired, state = replay(trigger(end_count=2), [(0, 50), (5, 4), (20, 3), (40, 9.9)], 90)
        self.assertEqual((fired, state["end_passes"]), ([], 1))
        # Exactly end_below_w re-arms.
        fired, _state = replay(trigger(end_count=2), [(0, 50), (5, 4), (20, 10), (21, 3)], 90)
        self.assertEqual(fired, [26])

    def test_unavailable_freezes_passes_and_maximum_duration(self) -> None:
        config = trigger(end_count=2, max_minutes=60)
        state = model.default_trigger_state()
        for minute, value in ((0, 50), (2, 50), (3, 4), (8, 4)):
            state, _ = model.advance_trigger(config, state, value, now=at(minute))
        state, _ = model.advance_trigger(config, state, None, now=at(10))
        self.assertIsNone(model.trigger_next_deadline(config, state))
        state, fired = model.advance_trigger(config, state, 4, now=at(110))
        self.assertFalse(fired)
        self.assertEqual((state["phase"], state["end_passes"]), ("started", 1))
        self.assertEqual(model.trigger_next_deadline(config, state), at(162))

    def test_restart_keeps_the_counter_and_does_not_count_the_same_dip_twice(self) -> None:
        config = trigger(end_count=2)
        _fired, state = replay(config, [(0, 50), (5, 4)], 30)
        state = model.prime_trigger(config, state, 3, now=at(40))
        self.assertEqual(state["end_passes"], 1)
        self.assertIsNone(state["pending_since"])
        state = model.prime_trigger(config, state, 20, now=at(41))
        self.assertTrue(state["armed"])


class LastCycleTest(unittest.TestCase):
    def test_the_result_stays_visible_until_the_next_start(self) -> None:
        config = trigger(end_count=2)
        samples = [(0, 50), (5, 4), (20, 50), (25, 4)]
        fired, state = replay(config, [*samples, (40, 0), (50, 12)], 60)
        self.assertEqual(fired, [30])
        self.assertEqual(
            model.public_trigger_state(state)["last_cycle"],
            {"ended_at": model.iso(at(30)), "end_passes": 2, "reason": "end"},
        )
        _fired, state = replay(config, [*samples, (60, 50)], 70)
        self.assertEqual(state["phase"], "started")
        self.assertIsNone(state["last_cycle"])

    def test_a_timeout_records_its_reason_and_passes(self) -> None:
        _fired, state = replay(trigger(end_count=2, max_minutes=30), [(0, 50), (5, 4), (20, 50)], 60)
        self.assertEqual((state["last_cycle"]["reason"], state["last_cycle"]["end_passes"]), ("max_minutes", 1))

    def test_stored_last_cycle_is_validated(self) -> None:
        task = model.build_task(
            {"title": "Dishwasher", "recurrence": {"type": "triggered"}, "trigger": trigger()},
            task_id="t1", now=NOW,
        )
        good = {"ended_at": model.iso(NOW), "end_passes": 1, "reason": "end"}
        task["trigger_state"]["last_cycle"] = good
        model.validate_stored_task(task)
        for bad in ({**good, "reason": "x"}, {**good, "end_passes": 11}, {"reason": "end"}, "end"):
            task["trigger_state"]["last_cycle"] = bad
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                model.validate_stored_task(task)


class MaxDurationTest(unittest.TestCase):
    def test_a_timeout_fires_exactly_once_and_returns_to_idle(self) -> None:
        config = trigger(end_count=2, max_minutes=30)
        fired, state = replay(config, [(0, 50), (5, 4), (20, 50), (40, 4)], 200)
        self.assertEqual(fired, [31], "started at minute 1, limit 30 minutes later")
        self.assertEqual((state["phase"], state["end_passes"], state["since"]), ("idle", 0, None))

    def test_timeout_is_told_apart_from_a_normal_end(self) -> None:
        config = trigger(max_minutes=30)
        state = {**model.default_trigger_state(), "phase": "started", "max_since": model.iso(at(0))}
        self.assertFalse(model.cycle_timed_out(config, state, at(29)))
        self.assertTrue(model.cycle_timed_out(config, state, at(30)))
        paused = {**state, "unavailable": True, "paused_since": model.iso(at(10))}
        self.assertFalse(model.cycle_timed_out(config, paused, at(100)))

    def test_a_pass_completing_at_the_limit_still_fires(self) -> None:
        # Started at minute 1; the end is held at minute 31, the limit too.
        fired, _state = replay(trigger(max_minutes=30), [(0, 50), (26, 4)], 100)
        self.assertEqual(fired, [31])

    def test_power_staying_high_after_a_timeout_does_not_trigger_twice(self) -> None:
        # Continuous high power for far more than twice the limit: one trigger.
        fired, state = replay(trigger(max_minutes=30), [(0, 50)], 200)
        self.assertEqual(fired, [31])
        self.assertEqual((state["phase"], state["start_locked"]), ("idle", True))

    def test_timeout_completion_then_still_high_then_real_end_triggers_once(self) -> None:
        fired, state = replay(trigger(max_minutes=30), [(0, 50), (45, 60), (100, 4)], 200)
        self.assertEqual(fired, [31])
        self.assertFalse(state["start_locked"], "a real end re-arms the start detector")

    def test_a_drop_then_a_new_rise_detects_a_new_cycle(self) -> None:
        config = trigger(max_minutes=30)
        fired, state = replay(config, [(0, 50), (60, 4), (70, 50)], 200)
        self.assertEqual(fired, [31, 101], "second cycle starts at 71 and times out at 101")
        self.assertTrue(state["start_locked"])

    def test_a_short_dip_does_not_unlock(self) -> None:
        # Below the end threshold for less than end_for_min, then high again.
        fired, state = replay(trigger(max_minutes=30), [(0, 50), (60, 4), (63, 50)], 200)
        self.assertEqual(fired, [31])
        self.assertTrue(state["start_locked"])

    def test_prime_follows_the_lock(self) -> None:
        config = trigger(max_minutes=30)
        locked = {**model.default_trigger_state(), "start_locked": True}
        high = model.prime_trigger(config, locked, 50, now=at(0))
        low = model.prime_trigger(config, locked, 4, now=at(0))
        self.assertIsNone(high["pending_since"])
        self.assertIsNotNone(low["pending_since"])

    def test_zero_disables_the_limit(self) -> None:
        fired, state = replay(trigger(), [(0, 50)], 5000)
        self.assertEqual((fired, state["phase"]), ([], "started"))


class BoundsTest(unittest.TestCase):
    def test_defaults_and_bounds(self) -> None:
        self.assertEqual((trigger()["end_count"], trigger()["max_minutes"]), (1, 0))
        for good in ({"end_count": 10}, {"max_minutes": 1440}):
            trigger(**good)
        for bad in (
            {"end_count": 0}, {"end_count": 11}, {"end_count": 1.5}, {"end_count": True},
            {"max_minutes": -1}, {"max_minutes": 1441}, {"max_minutes": None},
        ):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                trigger(**bad)

    def test_changing_only_the_defaults_does_not_reset_a_running_cycle(self) -> None:
        task = model.build_task(
            {"title": "Dishwasher", "recurrence": {"type": "triggered"}, "trigger": trigger()},
            task_id="t1", now=NOW,
        )
        task["trigger_state"]["phase"] = "started"
        legacy = {k: v for k, v in trigger().items() if k not in ("end_count", "max_minutes")}
        updated = model.apply_changes(task, {"trigger": legacy}, now=NOW)
        self.assertEqual(updated["trigger_state"]["phase"], "started")


if __name__ == "__main__":
    unittest.main()

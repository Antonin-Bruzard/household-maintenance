"""Pure notification rules and the v6 -> v7 migration (no Home Assistant)."""
from __future__ import annotations

import importlib.util
import sys
import unittest
from copy import deepcopy
from datetime import UTC, datetime, timedelta
from pathlib import Path

COMPONENT = Path(__file__).resolve().parents[1] / "custom_components" / "household_maintenance"
spec = importlib.util.spec_from_file_location("household_maintenance_model_notify", COMPONENT / "model.py")
model = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = model
spec.loader.exec_module(model)

NOW = datetime(2026, 12, 9, 12, 0, tzinfo=UTC)
LATER = NOW + timedelta(days=1, minutes=1)


def make(**fields):
    payload = {
        "title": "Descale the kettle",
        "recurrence": {"type": "triggered"},
        "notify": {"enabled": True},
        **fields,
    }
    return model.build_task(payload, task_id="t1", now=NOW)


def plan(before, after, now):
    """Run the planner and store the states back, as the store does."""
    states, send, clear = model.plan_notifications(
        {task["id"]: task for task in before}, after, now
    )
    for task in after:
        if task["id"] in states:
            task["notify_state"] = states[task["id"]]
            if task["id"] in send:
                task["notify_state"]["sent_to"] = ["phone1"]
    return send, clear


def triggered(task, now=NOW):
    result = model.apply_trigger(task, now=now)
    plan([task], [result], now)
    return result


class TransitionTest(unittest.TestCase):
    def test_completion_clears_and_undo_does_not_notify_again(self) -> None:
        task = triggered(make())
        done = model.apply_completion(task, now=LATER, user_id=None)
        self.assertEqual(plan([task], [done], LATER), ([], [("t1", ["phone1"])]))
        self.assertEqual(done["notify_state"]["sent_to"], [])
        restored = deepcopy(task)
        self.assertEqual(plan([done], [restored], LATER), ([], []))

    def test_trigger_notifies_once_and_again_on_the_next_cycle(self) -> None:
        task = make()
        first = model.apply_trigger(task, now=NOW)
        self.assertEqual(plan([task], [first], NOW), (["t1"], []))
        again = model.apply_trigger(first, now=NOW + timedelta(hours=1))
        self.assertEqual(plan([first], [again], NOW + timedelta(hours=1)), ([], []))
        done = model.apply_completion(again, now=NOW + timedelta(hours=2), user_id=None)
        self.assertEqual(plan([again], [done], NOW + timedelta(hours=2))[1], [("t1", ["phone1"])])
        second = model.apply_trigger(done, now=NOW + timedelta(hours=3))
        self.assertEqual(plan([done], [second], NOW + timedelta(hours=3)), (["t1"], []))

    def test_disabled_or_enabled_after_the_trigger_never_notifies(self) -> None:
        for notify in (None, {"enabled": False}):
            quiet = make(notify=notify)
            pending = model.apply_trigger(quiet, now=NOW)
            self.assertEqual(plan([quiet], [pending], NOW), ([], []))
            enabled = model.apply_changes(pending, {"notify": {"enabled": True}}, now=NOW)
            self.assertEqual(plan([pending], [enabled], NOW), ([], []))

    def test_dated_tasks_never_notify(self) -> None:
        task = make(recurrence={"type": "interval", "days": 30}, notify=None,
                    due_at=model.iso(NOW + timedelta(days=1)))
        task["notify"] = {"enabled": True}  # even if a stored task carried it
        self.assertEqual(plan([task], [task], LATER), ([], []))

    def test_delete_and_postpone_clear_without_notifying_again(self) -> None:
        task = triggered(make())
        self.assertEqual(plan([task], [], NOW), ([], [("t1", ["phone1"])]))
        later = model.apply_postpone(
            task, now=NOW, until=model.iso(NOW + timedelta(days=1)), member_id=None, user_id=None
        )
        self.assertEqual(plan([task], [later], NOW), ([], [("t1", ["phone1"])]))
        self.assertEqual(plan([later], [later], LATER), ([], []))


class WindowTest(unittest.TestCase):
    def check(self, hhmm: str, **options) -> bool:
        hour, minute = map(int, hhmm.split(":"))
        return model.in_notify_window(NOW.replace(hour=hour, minute=minute), model.validate_notify_options(options))

    def test_default_window(self) -> None:
        self.assertEqual(
            [self.check(t) for t in ("08:59", "09:00", "22:59", "23:00")], [False, True, True, False]
        )

    def test_window_past_midnight_and_disabled(self) -> None:
        night = {"notify_window_start": "22:00", "notify_window_end": "06:00"}
        self.assertEqual(
            [self.check(t, **night) for t in ("21:59", "22:00", "03:00", "06:00")], [False, True, True, False]
        )
        self.assertTrue(self.check("03:00", notify_window_enabled=False))


class ValidationTest(unittest.TestCase):
    def test_bounds(self) -> None:
        model.validate_notify({"enabled": True, "title": "t" * 100, "message": "m" * 500, "channel": "c" * 64})
        for bad in (
            {}, {"enabled": 1}, {"enabled": True, "title": "t" * 101}, {"enabled": True, "message": "m" * 501},
            {"enabled": True, "channel": "c" * 65}, {"enabled": True, "home_only": "yes"},
            {"enabled": True, "devices": "phone"}, {"enabled": True, "devices": [f"d{i}" for i in range(11)]},
            {"enabled": True, "devices": ["bad id"]}, {"enabled": True, "extra": 1},
            {"enabled": True, "message": "clear_notification"}, {"enabled": True, "message": "command_dnd"},
        ):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                model.validate_notify(bad)

    def test_notify_is_refused_on_dated_recurrences(self) -> None:
        for recurrence in ({"type": "once"}, {"type": "interval", "days": 3},
                           {"type": "weekly", "weekdays": [0], "every_weeks": 1, "time": "10:00"}):
            fields = {"recurrence": recurrence, "due_at": model.iso(LATER)}
            with self.subTest(recurrence=recurrence["type"]):
                for notify in ({"enabled": True}, {"enabled": False}):
                    with self.assertRaisesRegex(ValueError, "only on triggered"):
                        make(**fields, notify=notify)
                task = make(**fields, notify=None)
                with self.assertRaisesRegex(ValueError, "only on triggered"):
                    model.apply_changes(task, {"notify": {"enabled": True}}, now=NOW)

    def test_leaving_the_triggered_recurrence_drops_notify(self) -> None:
        updated = model.apply_changes(make(), {"recurrence": {"type": "once"}}, now=NOW)
        self.assertIsNone(updated["notify"])

    def test_empty_title_is_the_task_name(self) -> None:
        task = make(notify={"enabled": True, "title": "  ", "message": ""})
        payload = model.notification_payload(
            task, model.validate_notify_options({}), language="en", icon="mdi:broom"
        )
        self.assertEqual((payload["title"], payload["message"]), ("Descale the kettle", "Task due."))

    def test_unknown_device_refused_unless_already_chosen(self) -> None:
        with self.assertRaises(ValueError):
            model.build_task(
                {"title": "x", "recurrence": {"type": "triggered"}, "notify": {"enabled": True, "devices": ["gone"]}},
                task_id="t1", now=NOW, device_ids=set(),
            )
        task = make(notify={"enabled": True, "devices": ["gone"]})
        model.apply_changes(task, {"notify": {"enabled": False, "devices": ["gone"]}}, now=NOW, device_ids=set())

    def test_options_errors_name_the_field(self) -> None:
        for key, value in (
            ("notify_window_start", "25:00"), ("notify_channel", "c" * 65), ("notify_devices", ["a b"]),
        ):
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, key):
                model.validate_notify_options({key: value})
        self.assertEqual(
            model.validate_notify_options({"notify_window_start": "08:30:00"})["notify_window_start"], "08:30"
        )


class PayloadTest(unittest.TestCase):
    options = model.validate_notify_options({})

    def test_defaults_follow_the_language(self) -> None:
        payload = model.notification_payload(make(), self.options, language="fr", icon="mdi:kettle")
        self.assertEqual(payload["title"], "Descale the kettle")
        self.assertEqual(payload["message"], "Tâche à faire.")
        self.assertEqual(
            payload["data"],
            {"tag": "household_maintenance_t1", "channel": "Maintenance", "notification_icon": "mdi:kettle", "sticky": "true"},
        )
        english = model.notification_payload(make(), self.options, language="de", icon="mdi:broom")
        self.assertEqual(english["message"], "Task due.")
        self.assertEqual(model.clear_payload("t1"), {"message": "clear_notification", "data": {"tag": "household_maintenance_t1"}})

    def test_text_can_never_be_a_template(self) -> None:
        text = "{{ states('x') }} {% raw %} {# c #} {{{"
        task = make(notify={"enabled": True, "title": text, "message": text})
        payload = model.notification_payload(task, self.options, language="en", icon="mdi:broom")
        for value in (payload["title"], payload["message"]):
            for delimiter in ("{{", "{%", "{#"):
                self.assertNotIn(delimiter, value)
            self.assertEqual(value.replace("​", ""), text)


class MigrationTest(unittest.TestCase):
    def test_v6_to_v7(self) -> None:
        old = make()
        del old["notify"], old["notify_state"]
        old["trigger"] = {
            "type": "cycle_end", "entity_id": "sensor.p", "start_above_w": 10,
            "start_for_min": 1, "end_below_w": 3, "end_for_min": 5,
        }
        old["trigger_state"] = {"phase": "started", "since": model.iso(NOW)}
        data = {"tasks": [old], "members": [{"id": "m"}], "last_member_id": "m"}
        migrated = model.migrate_v6_to_v7(data)
        task = migrated["tasks"][0]
        self.assertIsNone(task["notify"])
        self.assertEqual(task["notify_state"], {"due_at": None, "sent_to": []})
        self.assertEqual((task["trigger"]["end_count"], task["trigger"]["max_minutes"]), (1, 0))
        self.assertEqual(task["trigger_state"]["max_since"], model.iso(NOW))
        self.assertEqual((migrated["members"], migrated["last_member_id"]), ([{"id": "m"}], "m"))
        self.assertNotIn("notify", old, "the input is not modified")
        model.validate_stored_task(task)
        self.assertNotIn("notify_state", model.present(task, NOW))

    def test_empty_and_invalid(self) -> None:
        self.assertEqual(model.migrate_v6_to_v7(None)["tasks"], [])
        with self.assertRaises(ValueError):
            model.migrate_v6_to_v7({"tasks": "no"})
        task = make()
        task["notify_state"] = {"due_at": None}
        with self.assertRaises(ValueError):
            model.validate_stored_task(task)


if __name__ == "__main__":
    unittest.main()

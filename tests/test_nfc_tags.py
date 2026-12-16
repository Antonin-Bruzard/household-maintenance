"""NFC tag tasks: model rules B1-B13 with a simulated clock (no Home Assistant)."""
from __future__ import annotations

import asyncio
import importlib.util
import sys
import types
import unittest
from copy import deepcopy
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
COMPONENT = ROOT / "custom_components" / "household_maintenance"
_spec = importlib.util.spec_from_file_location("household_maintenance_model_nfc", COMPONENT / "model.py")
model = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = model
_spec.loader.exec_module(model)

NOW = datetime(2026, 12, 16, 10, 0, tzinfo=UTC)
EVENING = datetime(2026, 12, 16, 20, 0, tzinfo=UTC)
OPTIONS = model.validate_notify_options({})


def iso(moment: datetime) -> str:
    return model.iso(moment)


def make(
    title: str = "Sortir les poubelles",
    *,
    task_id: str = "t1",
    days: int = 7,
    due: datetime | None = None,
    now: datetime = NOW,
    tags: list[str] | None = None,
    notify: dict | None = None,
    recurrence: dict | None = None,
):
    payload = {
        "title": title,
        "recurrence": recurrence or {"type": "interval", "days": days},
        "due_at": iso(due or now),
        "tags": tags if tags is not None else ["T1"],
        "notify": notify,
    }
    if recurrence is not None and recurrence.get("type") == "triggered":
        payload.pop("due_at")
    return model.build_task(payload, task_id=task_id, now=now)


class TagsFieldTest(unittest.TestCase):
    def test_defaults_to_empty_and_validates_known_tags(self) -> None:
        task = model.build_task(
            {"title": "Tâche", "recurrence": {"type": "once"}}, task_id="t", now=NOW
        )
        self.assertEqual(task["tags"], [])
        self.assertEqual(model.present(task, NOW)["tags"], [])
        self.assertEqual(model.validate_tags(["a", "b", "a"], {"a", "b"}), ["a", "b"])
        for bad in ("a", [1], [""], [" a"], ["x" * 129], ["a\x00b"]):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                model.validate_tags(bad)
        with self.assertRaisesRegex(ValueError, "known Home Assistant tag"):
            model.validate_tags(["missing"], {"known"})

    def test_notifications_allowed_on_tagged_dated_tasks_only(self) -> None:
        tagged = make(tags=["T1"], notify={"enabled": True})
        self.assertTrue(model.notify_enabled(tagged))
        with self.assertRaisesRegex(ValueError, "only on triggered tasks or tasks linked to tags"):
            make(tags=[], notify={"enabled": True})
        stripped = model.apply_changes(tagged, {"tags": []}, now=NOW)
        self.assertIsNone(stripped["notify"])
        kept = model.apply_changes(tagged, {"title": "Autre"}, now=NOW)
        self.assertEqual(kept["notify"], {"enabled": True, "devices": None, "title": None, "message": None, "channel": None, "home_only": None})
        triggered = make(recurrence={"type": "triggered"}, tags=[], notify={"enabled": True})
        self.assertTrue(model.notify_enabled(triggered))

    def test_v7_to_v8_migration_adds_empty_tags_without_touching_tasks(self) -> None:
        old_task = {
            "id": "t1",
            "title": "Tâche",
            "recurrence": {"type": "interval", "days": 3},
            "due_at": iso(NOW),
            "history": [],
        }
        data = {"tasks": [old_task], "members": [{"id": "m"}], "last_member_id": "m"}
        migrated = model.migrate_v7_to_v8(data)
        self.assertEqual(migrated["tasks"][0]["tags"], [])
        self.assertEqual(migrated["tasks"][0]["title"], "Tâche")
        self.assertEqual((migrated["members"], migrated["last_member_id"]), ([{"id": "m"}], "m"))
        self.assertNotIn("tags", old_task)
        self.assertEqual(model.migrate_v7_to_v8(None)["tasks"], [])
        with self.assertRaises(ValueError):
            model.migrate_v7_to_v8({"tasks": "bad"})
        corrupted = make()
        corrupted["tags"] = "T1"
        with self.assertRaises(ValueError):
            model.validate_stored_task(corrupted)


class ScanValidationTest(unittest.TestCase):
    def test_b5_scan_completes_due_task_with_phone_user_and_member(self) -> None:
        task = make(task_id="t1", tags=["T1"], due=NOW)
        selected = model.select_tasks_for_tag_scan([task], "T1", NOW)
        self.assertEqual([item["id"] for item in selected], ["t1"])
        done = model.apply_completion(
            selected[0], now=NOW, user_id="ha-user", actual_minutes=None, member_id="m1"
        )
        entry = done["history"][-1]
        self.assertEqual(entry["kind"], "completed")
        self.assertIsNone(entry["actual_minutes"])
        self.assertEqual(entry["user_id"], "ha-user")
        self.assertEqual(entry["member_id"], "m1")
        self.assertEqual(done["due_at"], iso(NOW + timedelta(days=7)))
        self.assertEqual(model.task_status(done, NOW), "upcoming")

    def test_b6_all_due_linked_tasks_or_nearest_early(self) -> None:
        overdue = make("Retard", task_id="late", due=NOW - timedelta(days=1), tags=["T1"])
        today = make("Aujourd'hui", task_id="today", due=NOW - timedelta(hours=1), tags=["T1"])
        other_tag = make("Autre tag", task_id="other", due=NOW - timedelta(days=2), tags=["T2"])
        selected = model.select_tasks_for_tag_scan([overdue, today, other_tag], "T1", NOW)
        self.assertEqual({item["id"] for item in selected}, {"late", "today"})

        soon = make("Bientôt", task_id="soon", due=NOW + timedelta(days=2), tags=["T1"])
        later = make("Plus tard", task_id="later", due=NOW + timedelta(days=5), tags=["T1"])
        selected = model.select_tasks_for_tag_scan([later, soon], "T1", NOW)
        self.assertEqual([item["id"] for item in selected], ["soon"], "validates the nearest due task early")

    def test_b6_dormant_and_done_tasks_are_ignored(self) -> None:
        dormant = make("Dormante", recurrence={"type": "triggered"}, tags=["T1"])
        self.assertEqual(model.select_tasks_for_tag_scan([dormant], "T1", NOW), [])
        done_once = make("Une fois", recurrence={"type": "once"}, due=NOW, tags=["T1"])
        done_once = model.apply_completion(done_once, now=NOW, user_id=None, member_id=None)
        self.assertEqual(model.select_tasks_for_tag_scan([done_once], "T1", NOW), [])

    def test_b7_scan_without_member_records_null_member(self) -> None:
        task = make(tags=["T1"], due=NOW)
        done = model.apply_completion(task, now=NOW, user_id=None, member_id=None)
        self.assertIsNone(done["history"][-1]["member_id"])
        self.assertIsNone(done["history"][-1]["user_id"])
        # Even when household members exist, a tag-scan completion never requires one.
        self.assertIsNone(model.resolve_member_id([{"id": "m1", "archived": False}], None, required=False))

    def test_b9_double_scan_guard_is_sixty_seconds(self) -> None:
        first = NOW
        self.assertFalse(model.scan_is_duplicate(None, NOW))
        self.assertTrue(model.scan_is_duplicate(first, first + timedelta(seconds=59, milliseconds=999)))
        self.assertFalse(model.scan_is_duplicate(first, first + timedelta(seconds=60)))
        self.assertTrue(model.scan_is_duplicate(iso(first), first + timedelta(seconds=10)))


class ConfirmationTest(unittest.TestCase):
    def test_b8_confirmation_reuses_reminder_tag_and_text(self) -> None:
        task = make(title="Vaisselle", task_id="t42", tags=["T1"])
        payload = model.scan_confirmation_payload(
            task, OPTIONS, language="fr", icon="mdi:dishwasher"
        )
        self.assertEqual(payload["title"], "Vaisselle")
        self.assertEqual(payload["message"], "✓ Vaisselle validée")
        self.assertEqual(payload["data"]["tag"], "household_maintenance_t42")
        self.assertEqual(payload["data"]["notification_icon"], "mdi:dishwasher")
        self.assertEqual(payload["data"]["tag"], model.notification_tag("t42"))
        english = model.scan_confirmation_payload(task, OPTIONS, language="en", icon="mdi:broom")
        self.assertEqual(english["message"], "✓ Vaisselle validated")
        hostile = make(title="{{ states('x') }}", tags=["T1"])
        safe = model.scan_confirmation_payload(hostile, OPTIONS, language="fr", icon="mdi:broom")
        self.assertNotIn("{{", safe["message"])


class ScanGuardTest(unittest.TestCase):
    def test_unknown_tags_are_not_remembered_and_stale_entries_are_purged(self) -> None:
        last_scans: dict = {}
        for index in range(500):
            self.assertFalse(
                model.record_tag_scan(last_scans, f"unknown-tag-{index}", linked=False, now=NOW)
            )
        self.assertEqual(last_scans, {}, "unknown tags must never grow the guard")
        self.assertTrue(model.record_tag_scan(last_scans, "T1", linked=True, now=NOW))
        self.assertEqual(last_scans, {"T1": NOW})
        self.assertFalse(
            model.record_tag_scan(last_scans, "T1", linked=True, now=NOW + timedelta(seconds=30))
        )
        self.assertEqual(last_scans["T1"], NOW, "a duplicate scan does not refresh the timestamp")
        later = NOW + timedelta(seconds=61)
        self.assertTrue(model.record_tag_scan(last_scans, "T2", linked=True, now=later))
        self.assertEqual(last_scans, {"T2": later}, "entries older than 60 s are purged")
        for index in range(200):
            model.record_tag_scan(last_scans, f"unknown-{index}", linked=False, now=later)
        self.assertEqual(last_scans, {"T2": later})


class ReminderTest(unittest.TestCase):
    def test_b12_reminder_time_option_defaults_to_2000(self) -> None:
        self.assertEqual(OPTIONS["notify_reminder_time"], "20:00")
        self.assertEqual(model.reminder_clock(OPTIONS), (20, 0))
        custom = model.validate_notify_options({"notify_reminder_time": "07:30:00"})
        self.assertEqual(custom["notify_reminder_time"], "07:30")
        self.assertEqual(model.reminder_clock(custom), (7, 30))
        alias = model.validate_notify_options({"reminder_time": "21:15"})
        self.assertEqual(model.reminder_clock(alias), (21, 15))
        with self.assertRaises(ValueError):
            model.validate_notify_options({"notify_reminder_time": "25:00"})

    def test_b10_reminder_plan_only_tagged_enabled_due_tasks(self) -> None:
        due_today = make("Aujourd'hui", task_id="due", due=EVENING, tags=["T1"], notify={"enabled": True})
        overdue = make("En retard", task_id="late", due=EVENING - timedelta(days=1), tags=["T1"], notify={"enabled": True})
        no_tag = make("Sans tag", task_id="notag", due=EVENING, tags=[], notify=None)
        disabled = make("Sans rappel", task_id="off", due=EVENING, tags=["T1"], notify={"enabled": False})
        future = make("Plus tard", task_id="future", due=EVENING + timedelta(days=2), tags=["T1"], notify={"enabled": True})
        planned = model.plan_tag_reminders(
            [due_today, overdue, no_tag, disabled, future], EVENING
        )
        self.assertEqual({task["id"] for task in planned}, {"due", "late"})
        payload = model.tag_reminder_payload(
            due_today, OPTIONS, language="fr", icon="mdi:trash-can"
        )
        self.assertEqual(payload["title"], "Aujourd'hui n'est pas faite")
        self.assertEqual(payload["message"], "Scannez le tag pour la valider.")
        self.assertEqual(payload["data"]["tag"], "household_maintenance_due")
        english = model.tag_reminder_payload(due_today, OPTIONS, language="en", icon="mdi:broom")
        self.assertEqual(english["title"], "Aujourd'hui is not done")

    def test_b11_reminder_repeats_while_late_and_stops_once_validated(self) -> None:
        task = make("Tâche", task_id="t1", due=NOW - timedelta(days=1), tags=["T1"], notify={"enabled": True})
        day1 = datetime(2026, 12, 16, 20, 0, tzinfo=UTC)
        day2 = day1 + timedelta(days=1)
        self.assertEqual([t["id"] for t in model.plan_tag_reminders([task], day1)], ["t1"])
        self.assertEqual([t["id"] for t in model.plan_tag_reminders([task], day2)], ["t1"], "repeats every evening")
        done_before = model.apply_completion(
            task, now=datetime(2026, 12, 17, 19, 0, tzinfo=UTC), user_id="u", member_id=None
        )
        self.assertEqual(model.plan_tag_reminders([done_before], day2), [])
        done_by_scan = model.apply_completion(task, now=day1, user_id=None, member_id=None)
        self.assertEqual(model.plan_tag_reminders([done_by_scan], day1), [])


class ReminderDeliveryTest(unittest.TestCase):
    """B10/B12 delivery layer: at-home filtering and no deferral with nobody home."""

    def load_notifications(self):
        test_dir = str(Path(__file__).parent)
        if test_dir not in sys.path:
            sys.path.insert(0, test_dir)
        from test_card_contract import _stub_home_assistant

        modules = _stub_home_assistant()
        package = "custom_components.household_maintenance"
        patcher = mock.patch.dict(sys.modules, modules)
        patcher.start()
        self.addCleanup(patcher.stop)
        for name in [name for name in sys.modules if name.startswith(package)]:
            del sys.modules[name]
        sys.path.insert(0, str(ROOT))
        self.addCleanup(lambda: sys.path.remove(str(ROOT)))
        notifications = __import__(f"{package}.notifications", fromlist=["notifications"])
        return notifications

    def manager(self, notifications, home_devices):
        hass = types.SimpleNamespace(
            config=types.SimpleNamespace(language="fr"),
            states=mock.MagicMock(),
        )
        store = types.SimpleNamespace()
        manager = notifications.NotificationManager.__new__(notifications.NotificationManager)
        manager._hass = hass
        manager._entry = mock.MagicMock()
        manager._entry.options = {}
        manager._store = store
        manager._stopped = False
        manager._send_lock = asyncio.Lock()
        return manager

    def test_b10_b12_only_devices_at_home_are_notified(self) -> None:
        notifications = self.load_notifications()
        manager = self.manager(notifications, {"phone_home"})
        with mock.patch.object(
            notifications, "_is_home", side_effect=lambda hass, device_id: device_id == "phone_home"
        ):
            task = make(tags=["T1"], notify={"enabled": True, "devices": ["phone_home", "phone_away"]})
            self.assertEqual(manager._reminder_recipients(task, EVENING), ["phone_home"])
            nobody_home = make(tags=["T1"], notify={"enabled": True, "devices": ["phone_away"]})
            self.assertEqual(manager._reminder_recipients(nobody_home, EVENING), [])

    def test_b12_nobody_home_sends_nothing_and_does_not_defer(self) -> None:
        notifications = self.load_notifications()
        manager = self.manager(notifications, set())
        sends = []

        class Store:
            operation_lock = asyncio.Lock()

            async def async_apply_reminders(self, now, recipients):
                return []

        manager._store = Store()
        asyncio.run(manager.async_run_reminders(EVENING))
        manager._entry.async_create_background_task.assert_not_called()


    def _states(self, values):
        class States:
            def __init__(self, items):
                self._items = {item.entity_id: item for item in items}

            def async_all(self, domain=None):
                items = list(self._items.values())
                if domain:
                    return [item for item in items if item.entity_id.startswith(f"{domain}.")]
                return items

            def get(self, entity_id):
                return self._items.get(entity_id)

        return States(values)

    def _home_env(self, notifications, people, tracker_home=True, user_id="u1"):
        state = lambda entity_id, state_value, attributes=None: types.SimpleNamespace(
            entity_id=entity_id, state=state_value, attributes=attributes or {}
        )
        tracker_state = "home" if tracker_home else "not_home"
        states = self._states(
            [
                *people,
                state("device_tracker.phone", tracker_state),
            ]
        )
        hass = types.SimpleNamespace(
            config=types.SimpleNamespace(language="fr"),
            states=states,
        )
        entry = types.SimpleNamespace(data={"user_id": user_id, "device_name": "Secret Phone"})
        tracker_entity = types.SimpleNamespace(domain="device_tracker", entity_id="device_tracker.phone")
        return hass, entry, tracker_entity

    def _with_device(self, notifications, entry, tracker_entity):
        return [
            mock.patch.object(notifications, "_mobile_app_devices", return_value={"dev-1": entry}),
            mock.patch.object(notifications.er, "async_get", return_value=object()),
            mock.patch.object(
                notifications.er, "async_entries_for_device", return_value=[tracker_entity]
            ),
        ]

    def test_home_only_person_absent_phone_present_is_not_home(self) -> None:
        notifications = self.load_notifications()
        person = types.SimpleNamespace(
            entity_id="person.alice", state="not_home", attributes={"user_id": "u1"}
        )
        hass, entry, tracker = self._home_env(notifications, [person], tracker_home=True)
        patches = self._with_device(notifications, entry, tracker)
        for item in patches:
            item.start()
            self.addCleanup(item.stop)
        self.assertFalse(notifications._is_home(hass, "dev-1"))

    def test_home_only_person_home_is_home(self) -> None:
        notifications = self.load_notifications()
        person = types.SimpleNamespace(
            entity_id="person.alice", state="home", attributes={"user_id": "u1"}
        )
        hass, entry, tracker = self._home_env(notifications, [person], tracker_home=False)
        patches = self._with_device(notifications, entry, tracker)
        for item in patches:
            item.start()
            self.addCleanup(item.stop)
        self.assertTrue(notifications._is_home(hass, "dev-1"))

    def test_home_only_falls_back_to_device_tracker_when_no_person_linked(self) -> None:
        notifications = self.load_notifications()
        hass, entry, tracker = self._home_env(notifications, [], tracker_home=True, user_id="u-no-person")
        patches = self._with_device(notifications, entry, tracker)
        for item in patches:
            item.start()
            self.addCleanup(item.stop)
        self.assertTrue(notifications._is_home(hass, "dev-1"))
        hass_away, entry_away, tracker_away = self._home_env(
            notifications, [], tracker_home=False, user_id="u-no-person"
        )
        with mock.patch.object(notifications, "_mobile_app_devices", return_value={"dev-1": entry_away}), \
                mock.patch.object(notifications.er, "async_get", return_value=object()), \
                mock.patch.object(notifications.er, "async_entries_for_device", return_value=[tracker_away]):
            self.assertFalse(notifications._is_home(hass_away, "dev-1"))

    def test_home_only_person_home_phone_not_home_is_notified(self) -> None:
        notifications = self.load_notifications()
        person = types.SimpleNamespace(
            entity_id="person.alice", state="home", attributes={"user_id": "u1"}
        )
        hass, entry, tracker = self._home_env(notifications, [person], tracker_home=False)
        patches = self._with_device(notifications, entry, tracker)
        for item in patches:
            item.start()
            self.addCleanup(item.stop)
        manager = self.manager(notifications, set())
        manager._hass = hass
        triggered = make(
            recurrence={"type": "triggered"},
            tags=[],
            notify={"enabled": True, "devices": ["dev-1"], "home_only": True},
        )
        self.assertEqual(manager._recipients(triggered, NOW), ["dev-1"])
        tagged = make(tags=["T1"], notify={"enabled": True, "devices": ["dev-1"]})
        self.assertEqual(manager._reminder_recipients(tagged, EVENING), ["dev-1"])

    def test_scan_confirmation_always_sent_to_scanning_phone(self) -> None:
        notifications = self.load_notifications()
        manager = self.manager(notifications, set())

        class Store:
            async def async_apply_notifications(self, before, recipients):
                return [], []

        manager._store = Store()
        manager._async_call = mock.MagicMock(return_value="background-task")
        task = model.present(make(title="Vaisselle", task_id="t1", tags=["T1"]), NOW)
        # Even when the person is away (and the phone is not at home), the
        # confirmation goes to the phone that scanned.
        with mock.patch.object(notifications, "_is_home", return_value=False) as is_home:
            asyncio.run(manager.async_sync({}, confirmations=[(task, "dev-away")]))
            is_home.assert_not_called()
        manager._entry.async_create_background_task.assert_called_once()
        calls = manager._async_call.call_args[0][0]
        self.assertEqual(len(calls), 1)
        task_id, device_id, payload = calls[0]
        self.assertEqual((task_id, device_id), ("t1", "dev-away"))
        self.assertEqual(payload["message"], "✓ Vaisselle validée")
        self.assertEqual(payload["data"]["tag"], "household_maintenance_t1")

    def test_home_only_also_filters_triggered_task_notifications(self) -> None:
        notifications = self.load_notifications()
        alice = types.SimpleNamespace(
            entity_id="person.alice", state="not_home", attributes={"user_id": "u1"}
        )
        bob = types.SimpleNamespace(
            entity_id="person.bob", state="home", attributes={"user_id": "u2"}
        )
        state = lambda entity_id, value, attrs=None: types.SimpleNamespace(
            entity_id=entity_id, state=value, attributes=attrs or {}
        )
        hass = types.SimpleNamespace(
            config=types.SimpleNamespace(language="fr"),
            states=self._states(
                [alice, bob, state("device_tracker.phone1", "home"), state("device_tracker.phone2", "not_home")]
            ),
        )
        entries = {
            "dev-1": types.SimpleNamespace(data={"user_id": "u1", "device_name": "Alice Phone"}),
            "dev-2": types.SimpleNamespace(data={"user_id": "u2", "device_name": "Bob Phone"}),
        }
        tracker = lambda entity_id: types.SimpleNamespace(domain="device_tracker", entity_id=entity_id)
        manager = self.manager(notifications, set())
        manager._hass = hass
        task = make(
            recurrence={"type": "triggered"},
            tags=[],
            notify={"enabled": True, "devices": ["dev-1", "dev-2"], "home_only": True},
        )
        with mock.patch.object(notifications, "_mobile_app_devices", return_value=entries), \
                mock.patch.object(notifications.er, "async_get", return_value=object()), \
                mock.patch.object(
                    notifications.er,
                    "async_entries_for_device",
                    side_effect=lambda registry, device_id: [tracker(f"device_tracker.phone{device_id[-1]}")],
                ):
            self.assertEqual(manager._recipients(task, NOW), ["dev-2"])

    def _services(self, present: bool, exc: Exception | None = None):
        calls = []

        class Services:
            def has_service(self, domain, service):
                return present

            async def async_call(self, domain, service, payload, blocking=False):
                calls.append((domain, service, payload))
                if exc is not None:
                    raise exc

        return Services(), calls

    def test_missing_notify_service_log_has_no_device_or_service_name(self) -> None:
        notifications = self.load_notifications()
        manager = self.manager(notifications, set())
        services, _ = self._services(present=False)
        manager._hass = types.SimpleNamespace(config=types.SimpleNamespace(language="fr"), services=services)
        with mock.patch.object(notifications, "_notify_service", return_value="mobile_app_secret_phone"):
            with self.assertLogs(notifications._LOGGER, level="WARNING") as captured:
                asyncio.run(
                    manager._async_call([("task-secret-id", "device-secret-42", {"message": "test"})])
                )
        log = "\n".join(captured.output)
        self.assertIn("task-secret-id", log)
        self.assertNotIn("device-secret-42", log)
        self.assertNotIn("mobile_app_secret_phone", log)

    def test_failed_notify_call_log_has_no_device_or_service_name(self) -> None:
        notifications = self.load_notifications()
        manager = self.manager(notifications, set())
        services, calls = self._services(present=True, exc=RuntimeError("boom device-secret-42"))
        manager._hass = types.SimpleNamespace(config=types.SimpleNamespace(language="fr"), services=services)
        with mock.patch.object(notifications, "_notify_service", return_value="mobile_app_secret_phone"):
            with self.assertLogs(notifications._LOGGER, level="WARNING") as captured:
                asyncio.run(
                    manager._async_call([("task-secret-id", "device-secret-42", {"message": "test"})])
                )
        log = "\n".join(captured.output)
        self.assertEqual(len(calls), 1)
        self.assertIn("task-secret-id", log)
        self.assertIn("RuntimeError", log)
        self.assertNotIn("device-secret-42", log)
        self.assertNotIn("mobile_app_secret_phone", log)
        self.assertNotIn("boom", log)


if __name__ == "__main__":
    unittest.main()

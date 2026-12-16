"""Real event-bus dispatch of ``tag_scanned`` through ``async_setup_entry``.

Regression for the QA finding where the listener was registered without
binding ``hass``: every real scan raised ``TypeError`` while direct unit tests
still passed. These tests fire the event on a fake Home Assistant bus whose
listeners are the ones actually registered by ``async_setup_entry``.
"""
from __future__ import annotations

import asyncio
import importlib
import inspect
import sys
import types
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
NOW = datetime(2026, 12, 16, 10, 0, tzinfo=UTC)


class FakeEvent:
    def __init__(self, event_type: str, data: dict) -> None:
        self.event_type = event_type
        self.data = data


class FakeBus:
    def __init__(self, hass) -> None:
        self._hass = hass
        self.listeners: dict[str, list] = {}

    def async_listen(self, event_type: str, callback):
        self.listeners.setdefault(event_type, []).append(callback)

        def unsubscribe() -> None:
            callbacks = self.listeners.get(event_type, [])
            if callback in callbacks:
                callbacks.remove(callback)

        return unsubscribe

    def async_fire(self, event_type: str, data: dict) -> None:
        event = FakeEvent(event_type, data)
        for callback in list(self.listeners.get(event_type, [])):
            result = callback(event)
            if inspect.isawaitable(result):
                self._hass.async_create_task(result)


class FakeHass:
    def __init__(self, store) -> None:
        self.data = {}
        self.bus = FakeBus(self)
        self.tasks: list[asyncio.Task] = []
        self.loop = None
        self.config = types.SimpleNamespace(language="fr")
        self.config_entries = types.SimpleNamespace(
            async_forward_entry_setups=mock.AsyncMock(return_value=True),
            async_unload_platforms=mock.AsyncMock(return_value=True),
        )
        self.states = types.SimpleNamespace(async_all=lambda domain=None: [])

    def async_create_task(self, coro):
        task = asyncio.ensure_future(coro)
        self.tasks.append(task)
        return task


class FakeEntry:
    def __init__(self) -> None:
        self.options: dict = {}
        self.unload_callbacks: list = []
        self.update_listeners: list = []

    def async_on_unload(self, callback):
        self.unload_callbacks.append(callback)

    def add_update_listener(self, callback):
        self.update_listeners.append(callback)

        def remove() -> None:
            if callback in self.update_listeners:
                self.update_listeners.remove(callback)

        return remove


class FakeStore:
    def __init__(self, model, tasks) -> None:
        self._model = model
        self.tasks = tasks
        self.operation_lock = asyncio.Lock()
        self.scans: list[tuple] = []
        self.members: list[dict] = []

    def notification_snapshot(self) -> dict:
        return {}

    def tag_is_linked(self, tag_id: str) -> bool:
        return any(tag_id in (task.get("tags") or []) for task in self.tasks)

    def list_members(self) -> list[dict]:
        return self.members

    async def async_tag_scan(self, tag_id: str, user_id, member_id) -> list[dict]:
        self.scans.append((tag_id, user_id, member_id))
        selected = self._model.select_tasks_for_tag_scan(self.tasks, tag_id, NOW)
        selected_ids = {task["id"] for task in selected}
        completed = []
        for index, task in enumerate(self.tasks):
            if task["id"] not in selected_ids:
                continue
            updated = self._model.apply_completion(
                task, now=NOW, user_id=user_id, actual_minutes=None, member_id=member_id
            )
            self.tasks[index] = updated
            completed.append(self._model.present(updated, NOW))
        return completed


class FakeNotificationManager:
    instances: list["FakeNotificationManager"] = []

    def __init__(self, hass, entry, store) -> None:
        self.hass = hass
        self.entry = entry
        self.store = store
        self.synced: list[tuple] = []
        self.reminder_runs = 0
        FakeNotificationManager.instances.append(self)

    async def async_sync(self, before, confirmations=None) -> None:
        self.synced.append((before, confirmations))

    async def async_run_reminders(self, now=None) -> None:
        self.reminder_runs += 1

    def async_shutdown(self) -> None:
        pass


def load_integration():
    test_dir = str(Path(__file__).parent)
    if test_dir not in sys.path:
        sys.path.insert(0, test_dir)
    from test_card_contract import _stub_home_assistant

    modules = _stub_home_assistant()
    package = "custom_components.household_maintenance"
    patcher = mock.patch.dict(sys.modules, modules)
    patcher.start()
    for name in [name for name in sys.modules if name.startswith(package)]:
        del sys.modules[name]
    sys.path.insert(0, str(ROOT))
    integration = importlib.import_module(package)
    return integration, patcher


class TagScannedBusTest(unittest.TestCase):
    def setUp(self) -> None:
        self.integration, self.module_patcher = load_integration()
        self.addCleanup(self.module_patcher.stop)
        self.addCleanup(lambda: sys.path.remove(str(ROOT)) if str(ROOT) in sys.path else None)
        FakeNotificationManager.instances.clear()

    def build_env(self, tasks):
        integration = self.integration
        store = FakeStore(integration.model, tasks)
        hass = FakeHass(store)
        hass.data[integration.DOMAIN] = {integration.DATA_STORE: store}
        entry = FakeEntry()
        reminder_calls: list[tuple] = []

        def fake_track(hass_arg, callback, *, hour, minute, second):
            reminder_calls.append((callback, hour, minute))
            return lambda: None

        self.patches = [
            mock.patch.object(integration, "_async_setup_runtime", mock.AsyncMock()),
            mock.patch.object(integration, "_async_register_panel", mock.AsyncMock()),
            mock.patch.object(integration, "_async_register_services", lambda hass_arg: None),
            mock.patch.object(integration, "_async_sync_trigger_listeners", mock.AsyncMock()),
            mock.patch.object(integration, "NotificationManager", FakeNotificationManager),
            mock.patch.object(integration, "async_track_time_change", side_effect=fake_track),
            mock.patch.object(integration.dt_util, "now", return_value=NOW),
        ]
        for patch in self.patches:
            patch.start()
            self.addCleanup(patch.stop)
        return hass, entry, store, reminder_calls

    def task(self, **fields):
        payload = {
            "title": "Tâche NFC",
            "recurrence": {"type": "interval", "days": 7},
            "due_at": self.integration.model.iso(NOW - timedelta(hours=1)),
            "tags": ["TAG-VALID"],
            **fields,
        }
        return self.integration.model.build_task(payload, task_id="t1", now=NOW)

    def test_real_bus_tag_scanned_validates_and_other_tracks_accept_ha_args(self) -> None:
        integration = self.integration

        async def scenario():
            hass, entry, store, reminder_calls = self.build_env([self.task()])
            hass.loop = asyncio.get_running_loop()
            self.assertTrue(await integration.async_setup_entry(hass, entry))
            # The listener actually registered by async_setup_entry takes one event.
            listeners = hass.bus.listeners.get("tag_scanned", [])
            self.assertEqual(len(listeners), 1)
            hass.bus.async_fire("tag_scanned", {"tag_id": "TAG-VALID", "device_id": None})
            await asyncio.gather(*hass.tasks)
            self.assertEqual(store.scans, [("TAG-VALID", None, None)])
            entry_history = store.tasks[0]["history"][-1]
            self.assertEqual(entry_history["kind"], "completed")
            self.assertIsNone(entry_history["actual_minutes"])
            self.assertIsNone(entry_history["member_id"])
            # The daily reminder callback accepts Home Assistant's (now) argument.
            self.assertEqual(len(reminder_calls), 1)
            callback, hour, minute = reminder_calls[0]
            self.assertEqual((hour, minute), (20, 0))
            callback(NOW)
            await asyncio.gather(*hass.tasks)
            self.assertEqual(FakeNotificationManager.instances[0].reminder_runs, 1)
            # The options update listener accepts Home Assistant's (hass, entry) arguments.
            self.assertEqual(len(entry.update_listeners), 1)
            await entry.update_listeners[0](hass, entry)
            self.assertEqual(len(reminder_calls), 2)

        asyncio.run(scenario())

    def test_real_bus_tag_scanned_resolves_scan_to_link_without_validating(self) -> None:
        integration = self.integration

        async def scenario():
            hass, entry, store, _ = self.build_env([self.task()])
            hass.loop = asyncio.get_running_loop()
            await integration.async_setup_entry(hass, entry)
            results = {}

            class Connection:
                class user:
                    id = "admin-1"
                    is_admin = True

                def send_result(self, msg_id, result):
                    results[msg_id] = result

                def send_error(self, msg_id, code, message):
                    results[msg_id] = {"error": code, "message": message}

            connection = Connection()
            scan_task = asyncio.create_task(
                integration.websocket_scan_tag(hass, connection, {"id": 42})
            )
            await asyncio.sleep(0)
            self.assertIn("scan_waiter", hass.data[integration.DOMAIN])
            hass.bus.async_fire("tag_scanned", {"tag_id": "TAG-LINK", "device_id": None})
            await asyncio.gather(*hass.tasks)
            await scan_task
            self.assertEqual(results[42], {"tag_id": "TAG-LINK"})
            self.assertEqual(store.scans, [], "a scan consumed to link must not validate tasks")
            self.assertNotIn("scan_waiter", hass.data[integration.DOMAIN])

        asyncio.run(scenario())


if __name__ == "__main__":
    unittest.main()

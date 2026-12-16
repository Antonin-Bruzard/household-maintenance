"""Local asynchronous task persistence for Household Maintenance."""
from __future__ import annotations

import asyncio
import secrets
from collections.abc import Collection
from copy import deepcopy
from typing import Any
from uuid import uuid4

from homeassistant.core import HomeAssistant
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from . import model
from .catalog import EMPTY_CATALOG, Catalog
from .const import STORAGE_KEY, STORAGE_VERSION


class _MaintenanceStorage(Store[dict[str, Any]]):
    """Home Assistant Store that migrates older task schemas on load."""

    def __init__(self, hass: HomeAssistant, version: int, key: str, catalog: Catalog) -> None:
        super().__init__(hass, version, key)
        self._catalog = catalog

    async def _async_migrate_func(
        self, old_major_version: int, old_minor_version: int, old_data: Any
    ) -> dict[str, Any]:
        if old_major_version > STORAGE_VERSION:
            raise NotImplementedError("Stored maintenance data comes from a newer version")
        data = old_data
        if old_major_version < 2:
            data = model.migrate_v1_to_v2(data)
        if old_major_version < 3:
            data = model.migrate_v2_to_v3(data)
        if old_major_version < 4:
            data = model.migrate_v3_to_v4(data)
        if old_major_version < 5:
            data = model.migrate_v4_to_v5(data)
        if old_major_version < 6:
            data = model.migrate_v5_to_v6(data, self._catalog.index())
        if old_major_version < 7:
            data = model.migrate_v6_to_v7(data)
        if old_major_version < 8:
            data = model.migrate_v7_to_v8(data)
        return data


class MaintenanceStore:
    """Single-writer Store-backed repository with an empty first-run state.

    ``catalog`` resolves the templates linked to tasks; it is only read here
    (templates are never written to the store).
    """

    def __init__(self, hass: HomeAssistant, catalog: Catalog = EMPTY_CATALOG) -> None:
        self._store = _MaintenanceStorage(hass, STORAGE_VERSION, STORAGE_KEY, catalog)
        self._hass = hass
        self._data: dict[str, Any] = {"tasks": [], "members": [], "last_member_id": None}
        self._lock = asyncio.Lock()
        # Held by ``_async_apply`` from the notification snapshot to the claim,
        # so two concurrent operations never hide a transition from each other.
        self.operation_lock = asyncio.Lock()
        self.catalog = catalog
        # In-memory undo snapshots (U4): not persisted, purged on use and lazily.
        self._undo = model.UndoRegistry()

    async def async_load(self) -> None:
        raw = await self._store.async_load()
        if raw is None:
            return
        if not isinstance(raw, dict) or not isinstance(raw.get("tasks", []), list):
            raise ValueError("Stored maintenance data is invalid")
        for task in raw.get("tasks", []):
            model.validate_stored_task(task)
        members = raw.get("members", [])
        if not isinstance(members, list):
            raise ValueError("Stored maintenance members are invalid")
        for member in members:
            model.validate_stored_member(member)
        self._data = {
            "tasks": raw.get("tasks", []),
            "members": members,
            "last_member_id": raw.get("last_member_id"),
        }

    async def _async_save(self) -> None:
        await self._store.async_save(self._data)

    def _templates(self) -> dict[str, dict[str, Any]]:
        # Proposals only use language-independent fields, so any language works.
        return self.catalog.index()

    def _area_icons(self) -> dict[str, str]:
        """Map ``area_id`` to the Home Assistant area icon (U2)."""
        registry = ar.async_get(self._hass)
        return {area.id: area.icon for area in registry.async_list_areas() if area.icon}

    def _present(self, task: dict[str, Any], now) -> dict[str, Any]:
        return model.present(task, now, self._templates(), self._area_icons())

    def _index(self, task_id: str) -> int:
        for index, task in enumerate(self._data["tasks"]):
            if task["id"] == task_id:
                return index
        raise KeyError(task_id)

    def _member_index(self, member_id: str) -> int:
        for index, member in enumerate(self._data["members"]):
            if member["id"] == member_id:
                return index
        raise KeyError(member_id)

    async def _async_replace(self, task_id: str, mutate) -> dict:
        async with self._lock:
            index = self._index(task_id)
            now = dt_util.now()
            updated = mutate(self._data["tasks"][index], now)
            self._data["tasks"][index] = updated
            await self._async_save()
            return self._present(updated, now)

    async def async_list(self, status: str = "all", sort: str = model.SORT_COMPUTED) -> list[dict]:
        return model.list_tasks(
            self._data["tasks"],
            now=dt_util.now(),
            status=status,
            sort=sort,
            templates=self._templates(),
            area_icons=self._area_icons(),
        )

    def due_summary(self) -> dict[str, Any]:
        """Return the due-tasks sensor projection at the current time."""
        return model.due_summary(self._data["tasks"], now=dt_util.now())

    def template_activations(self) -> dict[str, list[dict[str, Any]]]:
        """Existing tasks per template id (``{"task_id", "area_id"}`` each)."""
        return model.template_activations(self._data["tasks"])

    def list_members(self) -> list[dict[str, Any]]:
        """Return a copy of every member, archived included."""
        return [deepcopy(member) for member in self._data["members"]]

    def last_member_id(self) -> str | None:
        """The last member to complete a task, for popup pre-selection."""
        return self._data.get("last_member_id")

    async def async_create(
        self,
        payload: dict,
        *,
        area_ids: Collection[str] | None = None,
        user_ids: Collection[str] | None = None,
        entity_ids: Collection[str] | None = None,
        device_ids: Collection[str] | None = None,
        tag_ids: Collection[str] | None = None,
    ) -> dict:
        now = dt_util.now()
        task = model.build_task(
            payload,
            task_id=str(uuid4()),
            now=now,
            area_ids=area_ids,
            user_ids=user_ids,
            entity_ids=entity_ids,
            device_ids=device_ids,
            tag_ids=tag_ids,
        )
        async with self._lock:
            self._data["tasks"].append(task)
            await self._async_save()
        return self._present(task, now)

    async def async_activate(
        self,
        items: list[dict],
        *,
        language: Any = None,
        area_ids: Collection[str] | None = None,
        user_ids: Collection[str] | None = None,
        entity_ids: Collection[str] | None = None,
        device_ids: Collection[str] | None = None,
        tag_ids: Collection[str] | None = None,
    ) -> list[dict]:
        """Create one task per activation item, all or nothing.

        Every item is validated before any task is stored; an invalid item
        raises ``ValueError`` naming its index and nothing is created.
        """
        if not isinstance(items, list) or not 1 <= len(items) <= model.MAX_ACTIVATION_ITEMS:
            raise ValueError(f"items must contain 1 to {model.MAX_ACTIVATION_ITEMS} activation items")
        now = dt_util.now()
        templates = self.catalog.index(language)
        tasks = []
        for index, item in enumerate(items):
            template_id = item.get("template_id") if isinstance(item, dict) else None
            try:
                tasks.append(
                    model.activate_template(
                        templates.get(template_id) if isinstance(template_id, str) else None,
                        item,
                        task_id=str(uuid4()),
                        now=now,
                        area_ids=area_ids,
                        user_ids=user_ids,
                        entity_ids=entity_ids,
                        device_ids=device_ids,
                        tag_ids=tag_ids,
                    )
                )
            except ValueError as exc:
                raise ValueError(f"items[{index}]: {exc}") from exc
        async with self._lock:
            self._data["tasks"].extend(tasks)
            await self._async_save()
        return [self._present(task, now) for task in tasks]

    async def async_update(
        self,
        task_id: str,
        changes: dict,
        *,
        area_ids: Collection[str] | None = None,
        user_ids: Collection[str] | None = None,
        entity_ids: Collection[str] | None = None,
        device_ids: Collection[str] | None = None,
        tag_ids: Collection[str] | None = None,
    ) -> dict:
        return await self._async_replace(
            task_id,
            lambda task, now: model.apply_changes(
                task,
                changes,
                now=now,
                area_ids=area_ids,
                user_ids=user_ids,
                entity_ids=entity_ids,
                device_ids=device_ids,
                tag_ids=tag_ids,
            ),
        )

    async def async_frequency_decision(self, task_id: str, accept: Any) -> dict:
        templates = self._templates()
        return await self._async_replace(
            task_id,
            lambda task, now: model.apply_frequency_decision(
                task, templates.get(task.get("template_id") or ""), accept=accept, now=now
            ),
        )

    def _record_undo(self, task_before, task_after, user_id, now) -> str:
        token = secrets.token_urlsafe()
        snapshot = model.make_undo_snapshot(
            task_before,
            task_after,
            token=token,
            user_id=user_id,
            last_member_id_before=self._data.get("last_member_id"),
            now=now,
        )
        self._undo.record(snapshot)
        return token

    async def async_complete(
        self,
        task_id: str,
        user_id: str | None,
        actual_minutes: int | None = None,
        member_id: Any = None,
        *,
        require_member_id: bool = True,
    ) -> dict:
        async with self._lock:
            resolved = model.resolve_member_id(
                self._data["members"], member_id, required=require_member_id
            )
            index = self._index(task_id)
            now = dt_util.now()
            before = self._data["tasks"][index]
            updated = model.apply_completion(
                before, now=now, user_id=user_id, actual_minutes=actual_minutes, member_id=resolved
            )
            token = self._record_undo(before, updated, user_id, now)
            self._data["tasks"][index] = updated
            if resolved is not None:
                self._data["last_member_id"] = resolved
            await self._async_save()
            result = self._present(updated, now)
            result["undo_token"] = token
            return result

    async def async_postpone(
        self,
        task_id: str,
        until: Any,
        user_id: str | None,
        member_id: Any = None,
    ) -> dict:
        async with self._lock:
            resolved = model.resolve_member_id(self._data["members"], member_id, required=True)
            index = self._index(task_id)
            now = dt_util.now()
            before = self._data["tasks"][index]
            updated = model.apply_postpone(
                before, now=now, until=until, member_id=resolved, user_id=user_id
            )
            token = self._record_undo(before, updated, user_id, now)
            self._data["tasks"][index] = updated
            await self._async_save()
            result = self._present(updated, now)
            result["undo_token"] = token
            return result

    def undo_author(self, token: str) -> str | None:
        """Return the user who performed the action behind ``token`` (or raise KeyError)."""
        return self._undo.author(token)

    async def async_undo(self, token: str) -> dict:
        async with self._lock:
            now = dt_util.now()
            snapshot = self._undo.pop(token, now=now)
            try:
                index = self._index(snapshot["task_id"])
            except KeyError:
                raise ValueError("task changed since the action") from None
            restored = model.apply_undo(self._data["tasks"][index], snapshot, now=now)
            self._data["tasks"][index] = restored
            self._data["last_member_id"] = snapshot["last_member_id_before"]
            await self._async_save()
            return self._present(restored, now)

    async def async_trigger(self, task_id: str) -> dict:
        return await self._async_replace(task_id, lambda task, now: model.apply_trigger(task, now=now))

    async def async_create_member(self, payload: dict, *, person_entity_ids: Collection[str] | None = None) -> dict:
        member = model.build_member(
            payload,
            member_id=str(uuid4()),
            members=self._data["members"],
            person_entity_ids=person_entity_ids,
        )
        async with self._lock:
            self._data["members"].append(member)
            await self._async_save()
        return deepcopy(member)

    async def async_update_member(
        self, member_id: str, changes: dict, *, person_entity_ids: Collection[str] | None = None
    ) -> dict:
        async with self._lock:
            index = self._member_index(member_id)
            updated = model.apply_member_changes(
                self._data["members"][index],
                changes,
                members=self._data["members"],
                person_entity_ids=person_entity_ids,
            )
            self._data["members"][index] = updated
            await self._async_save()
            return deepcopy(updated)

    async def async_archive_member(self, member_id: str) -> dict:
        async with self._lock:
            index = self._member_index(member_id)
            updated = model.archive_member(self._data["members"][index])
            self._data["members"][index] = updated
            await self._async_save()
            return deepcopy(updated)

    async def async_tag_scan(
        self, tag_id: str, user_id: str | None, member_id: str | None
    ) -> list[dict]:
        """Complete the tasks selected by an NFC tag scan (B5-B7).

        No member is required: a scan from an unknown phone or a reader without
        a device records ``member_id: null`` even when the household has
        members. Returns the presented completed tasks (possibly empty).
        """
        async with self._lock:
            now = dt_util.now()
            selected = model.select_tasks_for_tag_scan(self._data["tasks"], tag_id, now)
            if not selected:
                return []
            selected_ids = {task["id"] for task in selected}
            completed: list[dict[str, Any]] = []
            for index, task in enumerate(self._data["tasks"]):
                if task["id"] not in selected_ids:
                    continue
                updated = model.apply_completion(
                    task,
                    now=now,
                    user_id=user_id,
                    actual_minutes=None,
                    member_id=member_id,
                )
                self._data["tasks"][index] = updated
                completed.append(updated)
            if member_id is not None:
                self._data["last_member_id"] = member_id
            await self._async_save()
            return [self._present(task, now) for task in completed]

    async def async_apply_reminders(self, now, recipients) -> list[tuple[dict[str, Any], list[str]]]:
        """Select the daily tag reminders and persist the phones they reached.

        ``recipients(task, now)`` returns the device ids to notify (at home
        only). Returns the presented tasks with the devices to notify now.
        """
        async with self._lock:
            tasks = model.plan_tag_reminders(self._data["tasks"], now)
            sends: list[tuple[dict[str, Any], list[str]]] = []
            changed = False
            for task in tasks:
                devices = recipients(task, now)
                if not devices:
                    continue
                state = task.get("notify_state") or model.default_notify_state()
                sent_to = list(dict.fromkeys([*state.get("sent_to", []), *devices]))
                task["notify_state"] = {**state, "due_at": state.get("due_at"), "sent_to": sent_to}
                sends.append((self._present(task, now), devices))
                changed = True
            if changed:
                await self._async_save()
            return sends

    def tag_is_linked(self, tag_id: str) -> bool:
        """Whether at least one stored task is linked to ``tag_id``."""
        return any(tag_id in (task.get("tags") or []) for task in self._data["tasks"])

    def get_task(self, task_id: str) -> dict | None:
        """Return a copy of one stored task, or ``None`` when it is unknown."""
        for task in self._data["tasks"]:
            if task["id"] == task_id:
                return task
        return None

    def trigger_tasks(self) -> list[dict[str, Any]]:
        """Return the stored tasks that are bound to an entity trigger."""
        return [task for task in self._data["tasks"] if task.get("trigger")]

    async def async_save_trigger_state(self, task_id: str, state: dict[str, Any]) -> bool:
        """Persist a trigger state, only rewriting the store when it changed.

        Returns ``True`` when the store was written (E2: no write per sample).
        """
        async with self._lock:
            index = self._index(task_id)
            task = self._data["tasks"][index]
            if task.get("trigger_state") == state:
                return False
            task["trigger_state"] = state
            await self._async_save()
            return True

    def notification_snapshot(self) -> dict[str, dict[str, Any]]:
        """The fields ``model.plan_notifications`` compares, per task id.

        Shallow on purpose: mutations replace these values, never edit them.
        """
        keys = ("id", "recurrence", "due_at", "done_at", "notify", "notify_state")
        return {task["id"]: {key: task.get(key) for key in keys} for task in self._data["tasks"]}

    async def async_apply_notifications(
        self, before: dict[str, dict[str, Any]], recipients
    ) -> tuple[list[tuple[dict[str, Any], list[str]]], list[tuple[str, list[str]]]]:
        """Claim the notifications to send and to clear, and persist the claim.

        ``recipients(task, now)`` returns the device ids to notify; it runs
        under the lock so a completion always knows which phones to clear.
        Returns ``(sends, clears)``: presented tasks with their devices, and
        task ids with their devices.
        """
        async with self._lock:
            now = dt_util.now()
            states, send, clear = model.plan_notifications(before, self._data["tasks"], now)
            sends = []
            for task in self._data["tasks"]:
                state = states.get(task["id"])
                if state is None:
                    continue
                if task["id"] in send:
                    devices = recipients(task, now)
                    state = {**state, "sent_to": devices}
                    if devices:
                        sends.append((self._present(task, now), devices))
                task["notify_state"] = state
            if states:
                await self._async_save()
            return sends, clear

    async def async_delete(self, task_id: str) -> None:
        async with self._lock:
            index = self._index(task_id)
            del self._data["tasks"][index]
            await self._async_save()

"""Local asynchronous task persistence for Household Maintenance."""
from __future__ import annotations

import asyncio
from collections.abc import Collection
from typing import Any
from uuid import uuid4

from homeassistant.core import HomeAssistant
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from . import model
from .catalog import EMPTY_CATALOG, Catalog
from .const import STORAGE_KEY, STORAGE_VERSION


class _MaintenanceStorage(Store[dict[str, Any]]):
    """Home Assistant Store that migrates older task schemas on load."""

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
        return data


class MaintenanceStore:
    """Single-writer Store-backed repository with an empty first-run state.

    ``catalog`` resolves the templates linked to tasks; it is only read here
    (templates are never written to the store).
    """

    def __init__(self, hass: HomeAssistant, catalog: Catalog = EMPTY_CATALOG) -> None:
        self._store = _MaintenanceStorage(hass, STORAGE_VERSION, STORAGE_KEY)
        self._data: dict[str, Any] = {"tasks": []}
        self._lock = asyncio.Lock()
        self.catalog = catalog

    async def async_load(self) -> None:
        raw = await self._store.async_load()
        if raw is None:
            return
        if not isinstance(raw, dict) or not isinstance(raw.get("tasks", []), list):
            raise ValueError("Stored maintenance data is invalid")
        for task in raw.get("tasks", []):
            model.validate_stored_task(task)
        self._data = {"tasks": raw.get("tasks", [])}

    async def _async_save(self) -> None:
        await self._store.async_save(self._data)

    def _templates(self) -> dict[str, dict[str, Any]]:
        # Proposals only use language-independent fields, so any language works.
        return self.catalog.index()

    def _present(self, task: dict[str, Any], now) -> dict[str, Any]:
        return model.present(task, now, self._templates())

    def _index(self, task_id: str) -> int:
        for index, task in enumerate(self._data["tasks"]):
            if task["id"] == task_id:
                return index
        raise KeyError(task_id)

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
            self._data["tasks"], now=dt_util.now(), status=status, sort=sort, templates=self._templates()
        )

    def due_summary(self) -> dict[str, Any]:
        """Return the due-tasks sensor projection at the current time."""
        return model.due_summary(self._data["tasks"], now=dt_util.now())

    def template_activations(self) -> dict[str, list[dict[str, Any]]]:
        """Existing tasks per template id (``{"task_id", "area_id"}`` each)."""
        return model.template_activations(self._data["tasks"])

    async def async_create(
        self,
        payload: dict,
        *,
        area_ids: Collection[str] | None = None,
        user_ids: Collection[str] | None = None,
        entity_ids: Collection[str] | None = None,
    ) -> dict:
        now = dt_util.now()
        task = model.build_task(
            payload,
            task_id=str(uuid4()),
            now=now,
            area_ids=area_ids,
            user_ids=user_ids,
            entity_ids=entity_ids,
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
    ) -> dict:
        return await self._async_replace(
            task_id,
            lambda task, now: model.apply_changes(
                task, changes, now=now, area_ids=area_ids, user_ids=user_ids, entity_ids=entity_ids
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

    async def async_complete(self, task_id: str, user_id: str | None, actual_minutes: int | None = None) -> dict:
        return await self._async_replace(
            task_id,
            lambda task, now: model.apply_completion(task, now=now, user_id=user_id, actual_minutes=actual_minutes),
        )

    async def async_trigger(self, task_id: str) -> dict:
        return await self._async_replace(task_id, lambda task, now: model.apply_trigger(task, now=now))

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

    async def async_delete(self, task_id: str) -> None:
        async with self._lock:
            index = self._index(task_id)
            del self._data["tasks"][index]
            await self._async_save()

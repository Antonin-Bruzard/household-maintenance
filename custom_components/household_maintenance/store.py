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
from .const import STORAGE_KEY, STORAGE_VERSION


class _MaintenanceStorage(Store[dict[str, Any]]):
    """Home Assistant Store that migrates older task schemas on load."""

    async def _async_migrate_func(
        self, old_major_version: int, old_minor_version: int, old_data: Any
    ) -> dict[str, Any]:
        data = old_data
        if old_major_version < 2:
            data = model.migrate_v1_to_v2(data)
        elif old_major_version > STORAGE_VERSION:
            raise NotImplementedError("Stored maintenance data comes from a newer version")
        return data


class MaintenanceStore:
    """Single-writer Store-backed repository with an empty first-run state."""

    def __init__(self, hass: HomeAssistant) -> None:
        self._store = _MaintenanceStorage(hass, STORAGE_VERSION, STORAGE_KEY)
        self._data: dict[str, Any] = {"tasks": []}
        self._lock = asyncio.Lock()

    async def async_load(self) -> None:
        raw = await self._store.async_load()
        if raw is None:
            return
        if not isinstance(raw, dict) or not isinstance(raw.get("tasks", []), list):
            raise ValueError("Stored maintenance data is invalid")
        self._data = {"tasks": raw.get("tasks", [])}

    async def _async_save(self) -> None:
        await self._store.async_save(self._data)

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
            return model.present(updated, now)

    async def async_list(self, status: str = "all", sort: str = model.SORT_COMPUTED) -> list[dict]:
        return model.list_tasks(self._data["tasks"], now=dt_util.now(), status=status, sort=sort)

    def due_summary(self) -> dict[str, Any]:
        """Return the due-tasks sensor projection at the current time."""
        return model.due_summary(self._data["tasks"], now=dt_util.now())

    async def async_create(
        self,
        payload: dict,
        *,
        area_ids: Collection[str] | None = None,
        user_ids: Collection[str] | None = None,
    ) -> dict:
        now = dt_util.now()
        task = model.build_task(payload, task_id=str(uuid4()), now=now, area_ids=area_ids, user_ids=user_ids)
        async with self._lock:
            self._data["tasks"].append(task)
            await self._async_save()
        return model.present(task, now)

    async def async_update(
        self,
        task_id: str,
        changes: dict,
        *,
        area_ids: Collection[str] | None = None,
        user_ids: Collection[str] | None = None,
    ) -> dict:
        return await self._async_replace(
            task_id,
            lambda task, now: model.apply_changes(task, changes, now=now, area_ids=area_ids, user_ids=user_ids),
        )

    async def async_complete(self, task_id: str, user_id: str | None, actual_minutes: int | None = None) -> dict:
        return await self._async_replace(
            task_id,
            lambda task, now: model.apply_completion(task, now=now, user_id=user_id, actual_minutes=actual_minutes),
        )

    async def async_trigger(self, task_id: str) -> dict:
        return await self._async_replace(task_id, lambda task, now: model.apply_trigger(task, now=now))

    async def async_delete(self, task_id: str) -> None:
        async with self._lock:
            index = self._index(task_id)
            del self._data["tasks"][index]
            await self._async_save()

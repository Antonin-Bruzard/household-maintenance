"""Mobile app notifications for tasks that become due.

Decisions (what to send, when, with which text) are pure functions of
``model.py``; this module only reads Home Assistant registries, calls the
internal ``notify.mobile_app_*`` services and keeps one timer on the next due
date. The integration opens no network connection itself (S11).
"""
from __future__ import annotations

import asyncio
import logging
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.event import async_track_point_in_time
from homeassistant.util import slugify

from . import model
from .store import MaintenanceStore

_LOGGER = logging.getLogger(__name__)

_MOBILE_APP = "mobile_app"


def mobile_app_device_ids(hass: HomeAssistant) -> set[str]:
    """Ids of the devices registered by the Home Assistant companion apps."""
    return {
        device.id
        for device in dr.async_get(hass).devices.values()
        if any(identifier[0] == _MOBILE_APP for identifier in device.identifiers)
    }


def _notify_service(hass: HomeAssistant, device_id: str) -> str | None:
    """``mobile_app_<name>``, named by the app registration, not by a rename in HA."""
    device = dr.async_get(hass).async_get(device_id)
    if device is None:
        return None
    for entry_id in device.config_entries:
        entry = hass.config_entries.async_get_entry(entry_id)
        if entry is not None and entry.domain == _MOBILE_APP and entry.data.get("device_name"):
            return f"{_MOBILE_APP}_{slugify(entry.data['device_name'])}"
    return None


def _is_home(hass: HomeAssistant, device_id: str) -> bool:
    for entity in er.async_entries_for_device(er.async_get(hass), device_id):
        if entity.domain != "device_tracker":
            continue
        state = hass.states.get(entity.entity_id)
        if state is not None and state.state == "home":
            return True
    return False


class NotificationManager:
    """Send and clear task notifications for one config entry."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry, store: MaintenanceStore) -> None:
        self._hass = hass
        self._entry = entry
        self._store = store
        self._cancel_timer = None
        self._stopped = False
        # One batch at a time, so a clear never overtakes its notification.
        self._send_lock = asyncio.Lock()

    def _options(self) -> dict[str, Any]:
        try:
            return model.validate_notify_options(self._entry.options)
        except ValueError as exc:
            _LOGGER.warning("Invalid notification option %s; defaults are used", exc)
            return model.validate_notify_options({})

    def _recipients(self, task: dict[str, Any], now) -> list[str]:
        options = self._options()
        # Outside the window the notification is dropped, never deferred.
        if not model.notification_allowed(task["due_at"], now, options):
            return []
        notify = task["notify"]
        devices = notify.get("devices") or options["notify_devices"]
        home_only = notify.get("home_only")
        if home_only is None:
            home_only = options["notify_home_only"]
        return [device for device in devices if not home_only or _is_home(self._hass, device)]

    async def async_sync(self, before: dict[str, dict[str, Any]] | None = None) -> None:
        """Notify what became due, clear what no longer is, and re-arm the timer.

        ``before`` is ``store.notification_snapshot()`` taken before a change;
        without it (timer, start-up) the current tasks are used.
        """
        if self._stopped:
            return
        if before is None:
            before = self._store.notification_snapshot()
        sends, clears = await self._store.async_apply_notifications(before, self._recipients)
        calls: list[tuple[str, str, dict[str, Any]]] = [
            (task_id, device_id, model.clear_payload(task_id))
            for task_id, devices in clears
            for device_id in devices
        ]
        if sends:
            options = self._options()
            for task, devices in sends:
                payload = model.notification_payload(
                    task, options, language=self._hass.config.language, icon=task["display_icon"]
                )
                calls.extend((task["id"], device_id, payload) for device_id in devices)
        if calls:
            # In the background: a slow push service must not delay the change.
            self._entry.async_create_background_task(
                self._hass, self._async_call(calls), "household_maintenance_notify"
            )
        self._async_schedule()

    async def _async_call(self, calls: list[tuple[str, str, dict[str, Any]]]) -> None:
        async with self._send_lock:
            for task_id, device_id, payload in calls:
                service = _notify_service(self._hass, device_id)
                if service is None or not self._hass.services.has_service("notify", service):
                    _LOGGER.warning("No notify service for device %s (task %s)", device_id, task_id)
                    continue
                try:
                    await self._hass.services.async_call("notify", service, payload, blocking=True)
                except Exception as exc:  # noqa: BLE001 - a notify failure is only logged
                    # The exception type only: its message may repeat the task text.
                    _LOGGER.warning(
                        "Notification of task %s through notify.%s failed (%s)",
                        task_id,
                        service,
                        type(exc).__name__,
                    )

    @callback
    def _async_schedule(self) -> None:
        self._async_cancel_timer()
        if self._stopped:
            return
        deadline = self._store.next_notification_at()
        if deadline is None:
            return

        @callback
        def _wake(_now: Any) -> None:
            self._cancel_timer = None
            self._hass.async_create_task(self.async_sync())

        self._cancel_timer = async_track_point_in_time(self._hass, _wake, deadline)

    @callback
    def _async_cancel_timer(self) -> None:
        if self._cancel_timer is not None:
            self._cancel_timer()
            self._cancel_timer = None

    @callback
    def async_shutdown(self) -> None:
        """Cancel the pending timer (A16)."""
        self._stopped = True
        self._async_cancel_timer()

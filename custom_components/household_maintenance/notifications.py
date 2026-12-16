"""Mobile app notifications for tasks that become due.

Decisions (what to send, when, with which text) are pure functions of
``model.py``; this module only reads Home Assistant registries, calls the
internal ``notify.mobile_app_*`` services. Only triggered tasks notify, when
they are triggered. The integration opens no network connection itself (S11).
"""
from __future__ import annotations

import asyncio
import logging
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util
from homeassistant.util import slugify

from . import model
from .store import MaintenanceStore

_LOGGER = logging.getLogger(__name__)

_MOBILE_APP = "mobile_app"


def _mobile_app_devices(hass: HomeAssistant) -> dict[str, ConfigEntry]:
    """Device id to config entry for the Home Assistant companion apps.

    Walks the ``mobile_app`` config entries: this works on every supported
    version without the deprecated ``devices`` mapping or
    ``DeviceEntry.config_entries``.
    """
    registry = dr.async_get(hass)
    return {
        device.id: entry
        for entry in hass.config_entries.async_entries(_MOBILE_APP)
        for device in dr.async_entries_for_config_entry(registry, entry.entry_id)
    }


def mobile_app_device_ids(hass: HomeAssistant) -> set[str]:
    """Ids of the devices registered by the Home Assistant companion apps."""
    return set(_mobile_app_devices(hass))


def _notify_service(hass: HomeAssistant, device_id: str) -> str | None:
    """``mobile_app_<name>``, named by the app registration, not by a rename in HA."""
    entry = _mobile_app_devices(hass).get(device_id)
    if entry is None or not entry.data.get("device_name"):
        return None
    return f"{_MOBILE_APP}_{slugify(entry.data['device_name'])}"


def mobile_app_user_id(hass: HomeAssistant, device_id: str) -> str | None:
    """Home Assistant user id of a companion app device, from its config entry."""
    entry = _mobile_app_devices(hass).get(device_id)
    if entry is None:
        return None
    user_id = entry.data.get("user_id")
    return user_id if isinstance(user_id, str) and user_id else None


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
        if not model.in_notify_window(now, options):
            return []
        notify = task["notify"]
        devices = notify.get("devices") or options["notify_devices"]
        home_only = notify.get("home_only")
        if home_only is None:
            home_only = options["notify_home_only"]
        return [device for device in devices if not home_only or _is_home(self._hass, device)]

    def _reminder_recipients(self, task: dict[str, Any], now) -> list[str]:
        """Phones to notify at the daily reminder: task/global devices, at home only."""
        options = self._options()
        notify = task.get("notify") or {}
        devices = notify.get("devices") or options["notify_devices"]
        return [device for device in devices if _is_home(self._hass, device)]

    async def async_run_reminders(self, now=None) -> None:
        """Send the daily reminders of tagged tasks due today or late (B10-B12)."""
        if self._stopped:
            return
        moment = now or dt_util.now()
        async with self._store.operation_lock:
            sends = await self._store.async_apply_reminders(moment, self._reminder_recipients)
        if not sends:
            return
        options = self._options()
        calls: list[tuple[str, str, dict[str, Any]]] = []
        for task, devices in sends:
            payload = model.tag_reminder_payload(
                task, options, language=self._hass.config.language, icon=task["display_icon"]
            )
            calls.extend((task["id"], device_id, payload) for device_id in devices)
        if calls:
            self._entry.async_create_background_task(
                self._hass, self._async_call(calls), "household_maintenance_reminder"
            )

    async def async_sync(
        self,
        before: dict[str, dict[str, Any]],
        confirmations: list[tuple[dict[str, Any], str]] | None = None,
    ) -> None:
        """Notify what was just triggered and clear what is no longer due.

        ``before`` is ``store.notification_snapshot()`` taken before the change.
        ``confirmations`` carries ``(task, device_id)`` pairs for tag-scan
        confirmations, queued after the clears so they replace any reminder.
        """
        if self._stopped:
            return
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
        if confirmations:
            options = self._options()
            for task, device_id in confirmations:
                if not device_id:
                    continue
                payload = model.scan_confirmation_payload(
                    task, options, language=self._hass.config.language, icon=task["display_icon"]
                )
                calls.append((task["id"], device_id, payload))
        if calls:
            # In the background: a slow push service must not delay the change.
            self._entry.async_create_background_task(
                self._hass, self._async_call(calls), "household_maintenance_notify"
            )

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
    def async_shutdown(self) -> None:
        """Stop sending once the entry is unloaded (background tasks are cancelled by HA)."""
        self._stopped = True

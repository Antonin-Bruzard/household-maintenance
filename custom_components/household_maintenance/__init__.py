"""Home Assistant entry point for the local Household Maintenance integration."""
from __future__ import annotations

import asyncio
import json
import logging
from pathlib import Path
from typing import Any

import voluptuous as vol
from homeassistant.components import frontend, panel_custom, websocket_api
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import Event, HomeAssistant, ServiceCall, callback
from homeassistant.exceptions import ServiceValidationError, Unauthorized, UnknownUser
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.event import (
    async_track_point_in_time,
    async_track_state_change_event,
    async_track_time_change,
)
from homeassistant.loader import async_get_integration
from homeassistant.util import dt as dt_util

from . import catalog as catalog_module
from . import model
from .const import (
    ATTR_ACTUAL_MINUTES,
    ATTR_MEMBER_ID,
    ATTR_TASK_ID,
    CARD_URL,
    CATALOG_DIRECTORY,
    CONF_SIDEBAR_ICON,
    CONF_SIDEBAR_TITLE,
    DATA_STORE,
    DEFAULT_REMINDER_TIME,
    DOMAIN,
    EVENT_TAG_SCANNED,
    EVENT_UPDATED,
    PANEL_COMPONENT,
    PANEL_ICON,
    PANEL_PATH,
    PANEL_TITLE,
    PANEL_URL,
    SERVICE_COMPLETE,
    SERVICE_TRIGGER,
)
from .notifications import NotificationManager, mobile_app_device_ids, mobile_app_user_id
from .store import MaintenanceStore
from .tags import known_tag_ids, tag_items

_LOGGER = logging.getLogger(__name__)

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)
PLATFORMS = [Platform.SENSOR]

# Value checks are done by model.py so every invalid value is reported as
# ``invalid_task``; the schemas only fix which keys each command accepts.
_TASK_FIELDS = {vol.Optional(field): object for field in sorted(model.EDITABLE_FIELDS)}
_LIST_SCHEMA = {
    vol.Required("type"): f"{DOMAIN}/list",
    vol.Optional("status", default="all"): vol.In(model.LIST_STATUSES),
    vol.Optional("sort", default=model.SORT_COMPUTED): vol.In(model.SORTS),
}
_SUBSCRIBE_SCHEMA = {vol.Required("type"): f"{DOMAIN}/subscribe"}
_CREATE_SCHEMA = {vol.Required("type"): f"{DOMAIN}/create", **_TASK_FIELDS}
_UPDATE_SCHEMA = {vol.Required("type"): f"{DOMAIN}/update", vol.Required("task_id"): str, vol.Required("changes"): dict}
_CATALOG_SCHEMA = {vol.Required("type"): f"{DOMAIN}/catalog", vol.Optional("language"): str}
_ACTIVATION_ITEM = {
    vol.Required("template_id"): str,
    **{vol.Optional(field): object for field in sorted(model.ACTIVATION_FIELDS - {"template_id"})},
}
_ACTIVATE_SCHEMA = {
    vol.Required("type"): f"{DOMAIN}/activate",
    vol.Optional("language"): str,
    vol.Required("items"): vol.All([_ACTIVATION_ITEM], vol.Length(min=1, max=model.MAX_ACTIVATION_ITEMS)),
}
_FREQUENCY_PROPOSAL_SCHEMA = {
    vol.Required("type"): f"{DOMAIN}/frequency_proposal",
    vol.Required("task_id"): str,
    vol.Required("accept"): bool,
}
_COMPLETE_SCHEMA = {
    vol.Required("type"): f"{DOMAIN}/complete",
    vol.Required("task_id"): str,
    vol.Optional("actual_minutes"): object,
    vol.Optional(ATTR_MEMBER_ID): object,
}
_TRIGGER_SCHEMA = {vol.Required("type"): f"{DOMAIN}/trigger", vol.Required("task_id"): str}
_DELETE_SCHEMA = {vol.Required("type"): f"{DOMAIN}/delete", vol.Required("task_id"): str}
_MEMBERS_SCHEMA = {vol.Required("type"): f"{DOMAIN}/members"}
_MEMBER_CREATE_SCHEMA = {
    vol.Required("type"): f"{DOMAIN}/member_create",
    vol.Required("name"): str,
    vol.Optional("icon"): object,
    vol.Optional("color"): object,
    vol.Optional("person_entity_id"): object,
}
_MEMBER_UPDATE_SCHEMA = {
    vol.Required("type"): f"{DOMAIN}/member_update",
    vol.Required("member_id"): str,
    vol.Required("changes"): dict,
}
_MEMBER_ARCHIVE_SCHEMA = {
    vol.Required("type"): f"{DOMAIN}/member_archive",
    vol.Required("member_id"): str,
}
_POSTPONE_SCHEMA = {
    vol.Required("type"): f"{DOMAIN}/postpone",
    vol.Required("task_id"): str,
    vol.Required("until"): str,
    vol.Optional(ATTR_MEMBER_ID): object,
}
_UNDO_SCHEMA = {vol.Required("type"): f"{DOMAIN}/undo", vol.Required("undo_token"): str}
_TAGS_SCHEMA = {vol.Required("type"): f"{DOMAIN}/tags"}
_SCAN_TAG_SCHEMA = {vol.Required("type"): f"{DOMAIN}/scan_tag"}
_SCAN_TAG_CANCEL_SCHEMA = {vol.Required("type"): f"{DOMAIN}/scan_tag_cancel"}

# Home Assistant actions (services) for automations, scripts, NFC tags and buttons.
_TRIGGER_SERVICE_SCHEMA = vol.Schema({vol.Required(ATTR_TASK_ID): cv.string})
_COMPLETE_SERVICE_SCHEMA = vol.Schema(
    {
        vol.Required(ATTR_TASK_ID): cv.string,
        vol.Optional(ATTR_ACTUAL_MINUTES): vol.Any(
            None, vol.All(vol.Coerce(int), vol.Range(*model.ACTUAL_MINUTES_RANGE))
        ),
        vol.Optional(ATTR_MEMBER_ID): cv.string,
    }
)


def _store(hass: HomeAssistant) -> MaintenanceStore:
    return hass.data[DOMAIN][DATA_STORE]


def _runtime_is_available(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict) -> bool:
    if DOMAIN in hass.data:
        return True
    connection.send_error(msg["id"], "not_loaded", "Household Maintenance is not configured")
    return False


def _require_admin(connection: websocket_api.ActiveConnection, msg: dict) -> bool:
    if connection.user.is_admin:
        return True
    connection.send_error(msg["id"], "unauthorized", "Administrator permission is required")
    return False


def _send_exception(connection: websocket_api.ActiveConnection, msg: dict, exc: Exception) -> None:
    code = "not_found" if isinstance(exc, KeyError) else "invalid_task"
    connection.send_error(msg["id"], code, str(exc).strip("'"))


async def _known_references(hass: HomeAssistant) -> dict[str, set[str]]:
    """Ids that ``area_id``, ``assignees``, a trigger and ``notify`` may reference.

    These are exactly the keyword arguments accepted by ``async_create``,
    ``async_update`` and ``async_activate``. Person entity ids are not part of
    this dict: member operations resolve them separately (see
    ``_person_entity_ids``) so a call never receives a keyword it does not
    accept.
    """
    areas = {area.id for area in ar.async_get(hass).async_list_areas()}
    users = {user.id for user in await hass.auth.async_get_users() if user.is_active and not user.system_generated}
    return {
        "area_ids": areas,
        "user_ids": users,
        "entity_ids": set(hass.states.async_entity_ids()),
        "device_ids": mobile_app_device_ids(hass),
        "tag_ids": known_tag_ids(hass),
    }


def _person_entity_ids(hass: HomeAssistant) -> set[str]:
    """Ids of the existing ``person.*`` entities, for member validation."""
    return set(hass.states.async_entity_ids("person"))


@websocket_api.websocket_command(_SUBSCRIBE_SCHEMA)
@callback
def websocket_subscribe(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict) -> None:
    """Forward task updates to any authenticated user.

    Home Assistant only lets administrators ``subscribe_events`` to custom
    events, so household members' panels and cards use this command instead.
    Cancel it with the standard ``unsubscribe_events`` command.
    """
    if not _runtime_is_available(hass, connection, msg):
        return

    @callback
    def forward(event: Event) -> None:
        connection.send_message(
            websocket_api.event_message(msg["id"], {"event_type": EVENT_UPDATED, "data": dict(event.data)})
        )

    connection.subscriptions[msg["id"]] = hass.bus.async_listen(EVENT_UPDATED, forward)
    connection.send_result(msg["id"])


@websocket_api.websocket_command(_LIST_SCHEMA)
@websocket_api.async_response
async def websocket_list(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict) -> None:
    """Return the task projection for panels and Lovelace cards."""
    # Any authenticated Home Assistant user may read the household task list.
    if not _runtime_is_available(hass, connection, msg):
        return
    try:
        connection.send_result(msg["id"], {"tasks": await _store(hass).async_list(msg["status"], msg["sort"]), "panel_path": PANEL_PATH})
    except ValueError as exc:
        _send_exception(connection, msg, exc)


def _language(hass: HomeAssistant, data: dict) -> str:
    """Catalog language: the requested one, else the server language (``fr`` or ``en``)."""
    return catalog_module.resolve_language(data.get("language") or hass.config.language)


@websocket_api.websocket_command(_CATALOG_SCHEMA)
@callback
def websocket_catalog(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict) -> None:
    """Return every catalog template (retired included, sources excluded) to any user.

    Each template carries ``active``: the existing tasks linked to it.
    """
    if not _runtime_is_available(hass, connection, msg):
        return
    store = _store(hass)
    language, templates = store.catalog.for_language(_language(hass, msg))
    active = store.template_activations()
    connection.send_result(
        msg["id"],
        {
            "language": language,
            "schema_version": catalog_module.SCHEMA_VERSION,
            "templates": [
                {**catalog_module.public_template(template), "active": active.get(template["id"], [])}
                for template in templates
            ],
        },
    )


def _trigger_value(trigger: dict[str, Any], state: Any) -> Any:
    """Extract the value the trigger state machine expects from a HA state."""
    if state is None:
        return None
    if state.state in ("unavailable", "unknown"):
        return None
    if trigger["type"] == model.TRIGGER_TYPE_STATE:
        return state.state
    try:
        return float(state.state)
    except (TypeError, ValueError):
        return None


def _cancel_trigger_timer(data: dict[str, Any], task_id: str) -> None:
    timers = data.get("trigger_timers")
    if not timers:
        return
    cancel = timers.pop(task_id, None)
    if cancel is not None:
        cancel()


def _schedule_trigger_timer(
    hass: HomeAssistant, task_id: str, trigger: dict[str, Any], state: dict[str, Any]
) -> None:
    """Schedule one wake-up at the next cycle deadline, if any (E2)."""
    data = hass.data.get(DOMAIN)
    if data is None:
        return
    _cancel_trigger_timer(data, task_id)
    deadline = model.trigger_next_deadline(trigger, state)
    if deadline is None:
        return

    @callback
    def _wake(_now: Any) -> None:
        hass.async_create_task(_async_process_trigger(hass, task_id))

    data.setdefault("trigger_timers", {})[task_id] = async_track_point_in_time(hass, _wake, deadline)


async def _async_process_trigger(hass: HomeAssistant, task_id: str) -> None:
    """Advance one task trigger from the entity's current value."""
    data = hass.data.get(DOMAIN)
    if data is None:
        return
    store = _store(hass)
    task = store.get_task(task_id)
    if task is None or not task.get("trigger"):
        return
    trigger = task["trigger"]
    value = _trigger_value(trigger, hass.states.get(trigger["entity_id"]))
    now = dt_util.now()
    timed_out = model.cycle_timed_out(trigger, task.get("trigger_state"), now)
    state, fired = model.advance_trigger(trigger, task.get("trigger_state"), value, now=now)
    await store.async_save_trigger_state(task_id, state)
    if fired and timed_out:
        # The task id only: no title, entity or measured value.
        _LOGGER.info(
            "Cycle of task %s reached %s minutes; the task is triggered",
            task_id,
            trigger["max_minutes"],
        )
    if fired:
        try:
            await _async_apply(hass, "trigger", {"task_id": task_id}, None)
        except (KeyError, ValueError):
            pass
        current = store.get_task(task_id)
        if current is not None and current.get("trigger"):
            _schedule_trigger_timer(hass, task_id, current["trigger"], current.get("trigger_state") or state)
        return
    _schedule_trigger_timer(hass, task_id, trigger, state)


async def _async_prime_trigger(hass: HomeAssistant, task: dict[str, Any]) -> None:
    """Set the baseline of a newly subscribed trigger without firing (E2)."""
    data = hass.data.get(DOMAIN)
    if data is None:
        return
    trigger = task["trigger"]
    value = _trigger_value(trigger, hass.states.get(trigger["entity_id"]))
    state = model.prime_trigger(trigger, task.get("trigger_state"), value, now=dt_util.now())
    await _store(hass).async_save_trigger_state(task["id"], state)
    _schedule_trigger_timer(hass, task["id"], trigger, state)


async def _async_sync_trigger_listeners(hass: HomeAssistant) -> None:
    """Subscribe to the entities of every task trigger (A16, E1).

    Existing subscriptions are kept unless the trigger changed, so an
    unrelated task mutation does not reset a running cycle.
    """
    data = hass.data.get(DOMAIN)
    if data is None:
        return
    store = _store(hass)
    wanted = {
        task["id"]: (task, json.dumps(task["trigger"], sort_keys=True))
        for task in store.trigger_tasks()
    }
    listeners: dict[str, tuple[str, Any]] = data.setdefault("trigger_listeners", {})
    for task_id in list(listeners):
        signature = listeners[task_id][0]
        if task_id not in wanted or wanted[task_id][1] != signature:
            _cancel_trigger_timer(data, task_id)
            listeners.pop(task_id)[1]()

    for task_id, (task, signature) in wanted.items():
        if task_id in listeners:
            continue

        def _make_callback(bound_task_id: str):
            async def _on_state_change(_event: Event) -> None:
                await _async_process_trigger(hass, bound_task_id)

            return _on_state_change

        entity_id = task["trigger"]["entity_id"]
        listeners[task_id] = (
            signature,
            async_track_state_change_event(hass, [entity_id], _make_callback(task_id)),
        )
        await _async_prime_trigger(hass, task)


def _async_remove_trigger_listeners(hass: HomeAssistant) -> None:
    """Cancel every trigger subscription and pending timer (A16)."""
    data = hass.data.get(DOMAIN)
    if data is None:
        return
    for _signature, cancel in data.get("trigger_listeners", {}).values():
        cancel()
    data["trigger_listeners"] = {}
    for cancel in data.get("trigger_timers", {}).values():
        cancel()
    data["trigger_timers"] = {}


def _resolve_scan_waiter(data: dict[str, Any], tag_id: str | None) -> bool:
    """Resolve the pending "scan to link" WebSocket command, if any."""
    waiter = data.pop("scan_waiter", None)
    if waiter is None:
        return False
    future, timer = waiter
    timer.cancel()
    if not future.done():
        future.set_result(tag_id)
    return True


def _member_for_user(hass: HomeAssistant, store: MaintenanceStore, user_id: str | None) -> str | None:
    """Household member whose person entity belongs to the HA user, if any."""
    if not user_id:
        return None
    person_ids = {
        state.entity_id
        for state in hass.states.async_all("person")
        if (state.attributes or {}).get("user_id") == user_id
    }
    if not person_ids:
        return None
    for member in store.list_members():
        if not member.get("archived") and member.get("person_entity_id") in person_ids:
            return member["id"]
    return None


async def _async_handle_tag_scanned(hass: HomeAssistant, event: Event) -> None:
    """React to a Home Assistant ``tag_scanned`` event (B2, B5-B9).

    A pending "scan to link" command consumes the event first. Otherwise the
    tag scan completes the linked due tasks (or the nearest one early), after
    the 60-second double-scan guard. The scanning phone is resolved through its
    ``mobile_app`` config entry to a Home Assistant user, then to a household
    member through the person entity linked to that user.
    """
    data = hass.data.get(DOMAIN)
    if data is None:
        return
    tag_id = event.data.get("tag_id")
    if not isinstance(tag_id, str) or not tag_id or len(tag_id) > model.TAG_ID_MAX_LENGTH:
        return
    if _resolve_scan_waiter(data, tag_id):
        return
    device_id = event.data.get("device_id")
    if not isinstance(device_id, str) or len(device_id) > 64:
        device_id = None
    now = dt_util.now()
    store = _store(hass)
    last_scans: dict[str, Any] = data.setdefault("tag_last_scan", {})
    if not model.record_tag_scan(last_scans, tag_id, linked=store.tag_is_linked(tag_id), now=now):
        return
    user_id = mobile_app_user_id(hass, device_id) if device_id else None
    member_id = _member_for_user(hass, store, user_id)
    try:
        await _async_apply(
            hass,
            "tag_scan",
            {"tag_id": tag_id, "device_id": device_id, "member_id": member_id},
            user_id,
        )
    except (KeyError, ValueError):
        pass


@callback
def _async_schedule_reminders(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """(Re)schedule the daily tag reminder at the configured HA local time."""
    data = hass.data.get(DOMAIN)
    if data is None:
        return
    previous = data.pop("reminder_unsub", None)
    if previous is not None:
        previous()
    try:
        options = model.validate_notify_options(entry.options)
        hour, minute = model.reminder_clock(options)
    except ValueError:
        hour, minute = (int(part) for part in DEFAULT_REMINDER_TIME.split(":"))

    @callback
    def _run(_now: Any) -> None:
        notifications = hass.data.get(DOMAIN, {}).get("notifications")
        if notifications is None:
            return
        hass.async_create_task(notifications.async_run_reminders())

    data["reminder_unsub"] = async_track_time_change(
        hass, _run, hour=hour, minute=minute, second=0
    )


async def _async_apply(
    hass: HomeAssistant,
    operation: str,
    data: dict,
    user_id: str | None,
    *,
    require_member_id: bool = False,
) -> dict[str, Any]:
    """Run one task operation and announce it on the event bus.

    Shared by the WebSocket commands and the Home Assistant actions; callers
    check permissions first. Raises ``KeyError`` for an unknown task or member
    and ``ValueError`` for an invalid value or operation.

    Operations run one at a time from the notification snapshot to the
    notification claim: a completion can no longer slip between a trigger and
    its planning. Only the claim is under the lock; the notify service calls
    run in the background.
    """
    async with _store(hass).operation_lock:
        return await _async_apply_locked(
            hass, operation, data, user_id, require_member_id=require_member_id
        )


async def _async_apply_locked(
    hass: HomeAssistant,
    operation: str,
    data: dict,
    user_id: str | None,
    *,
    require_member_id: bool = False,
) -> dict[str, Any]:
    store = _store(hass)
    notifications: NotificationManager | None = hass.data[DOMAIN].get("notifications")
    before = store.notification_snapshot()
    result: dict[str, Any]
    if operation == "create":
        payload = {key: value for key, value in data.items() if key not in ("id", "type")}
        result = await store.async_create(payload, **await _known_references(hass))
    elif operation == "activate":
        tasks = await store.async_activate(
            data["items"], language=_language(hass, data), **await _known_references(hass)
        )
        await _async_sync_trigger_listeners(hass)
        if notifications is not None:
            await notifications.async_sync(before)
        hass.bus.async_fire(EVENT_UPDATED, {"action": operation, "task_ids": [task["id"] for task in tasks]})
        return {"tasks": tasks}
    elif operation == "update":
        result = await store.async_update(data["task_id"], data["changes"], **await _known_references(hass))
    elif operation == "frequency_proposal":
        result = await store.async_frequency_decision(data["task_id"], data["accept"])
    elif operation == "complete":
        result = await store.async_complete(
            data["task_id"],
            user_id,
            data.get("actual_minutes"),
            data.get(ATTR_MEMBER_ID),
            require_member_id=require_member_id,
        )
    elif operation == "postpone":
        result = await store.async_postpone(
            data["task_id"], data["until"], user_id, data.get(ATTR_MEMBER_ID)
        )
    elif operation == "undo":
        result = await store.async_undo(data["undo_token"])
    elif operation == "tag_scan":
        tasks = await store.async_tag_scan(data["tag_id"], user_id, data.get("member_id"))
        if not tasks:
            return {"tasks": []}
        await _async_sync_trigger_listeners(hass)
        if notifications is not None:
            device_id = data.get("device_id")
            is_phone = bool(device_id) and device_id in mobile_app_device_ids(hass)
            confirmations = [(task, device_id) for task in tasks] if is_phone else []
            await notifications.async_sync(before, confirmations=confirmations)
        hass.bus.async_fire(
            EVENT_UPDATED, {"action": operation, "task_ids": [task["id"] for task in tasks]}
        )
        return {"tasks": tasks}
    elif operation == "member_create":
        payload = {key: value for key, value in data.items() if key not in ("id", "type")}
        result = await store.async_create_member(payload, person_entity_ids=_person_entity_ids(hass))
    elif operation == "member_update":
        result = await store.async_update_member(
            data["member_id"], data["changes"], person_entity_ids=_person_entity_ids(hass)
        )
    elif operation == "member_archive":
        result = await store.async_archive_member(data["member_id"])
    elif operation == "trigger":
        result = await store.async_trigger(data["task_id"])
    else:
        await store.async_delete(data["task_id"])
        result = {"task_id": data["task_id"]}
    await _async_sync_trigger_listeners(hass)
    if notifications is not None:
        await notifications.async_sync(before)
    hass.bus.async_fire(EVENT_UPDATED, {"action": operation, "task_id": result.get("id", data.get("task_id"))})
    return result


async def _mutate(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict,
    operation: str,
    *,
    admin_only: bool = True,
    require_member_id: bool = False,
) -> None:
    if not _runtime_is_available(hass, connection, msg):
        return
    if admin_only and not _require_admin(connection, msg):
        return
    try:
        connection.send_result(
            msg["id"], await _async_apply(hass, operation, msg, connection.user.id, require_member_id=require_member_id)
        )
    except (KeyError, ValueError) as exc:
        _send_exception(connection, msg, exc)


@websocket_api.websocket_command(_CREATE_SCHEMA)
@websocket_api.async_response
async def websocket_create(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict) -> None:
    await _mutate(hass, connection, msg, "create")


@websocket_api.websocket_command(_UPDATE_SCHEMA)
@websocket_api.async_response
async def websocket_update(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict) -> None:
    await _mutate(hass, connection, msg, "update")


@websocket_api.websocket_command(_ACTIVATE_SCHEMA)
@websocket_api.async_response
async def websocket_activate(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict) -> None:
    await _mutate(hass, connection, msg, "activate")


@websocket_api.websocket_command(_FREQUENCY_PROPOSAL_SCHEMA)
@websocket_api.async_response
async def websocket_frequency_proposal(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict
) -> None:
    await _mutate(hass, connection, msg, "frequency_proposal")


@websocket_api.websocket_command(_COMPLETE_SCHEMA)
@websocket_api.async_response
async def websocket_complete(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict) -> None:
    # Any authenticated user may mark any task done, even one assigned to
    # someone else; the history entry records who did it.
    await _mutate(hass, connection, msg, "complete", admin_only=False, require_member_id=True)


@websocket_api.websocket_command(_POSTPONE_SCHEMA)
@websocket_api.async_response
async def websocket_postpone(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict) -> None:
    # Any authenticated user may postpone a task; the history entry records who.
    await _mutate(hass, connection, msg, "postpone", admin_only=False, require_member_id=True)


@websocket_api.websocket_command(_UNDO_SCHEMA)
@websocket_api.async_response
async def websocket_undo(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict) -> None:
    """Undo a completion or a postpone made within the last 60 seconds.

    Only the author of the action or an administrator may undo it (A10, S14).
    """
    if not _runtime_is_available(hass, connection, msg):
        return
    store = _store(hass)
    try:
        author = store.undo_author(msg["undo_token"])
    except KeyError:
        connection.send_error(msg["id"], "invalid_task", "undo token is unknown or already used")
        return
    if author != connection.user.id and not connection.user.is_admin:
        connection.send_error(msg["id"], "unauthorized", "Only the author or an administrator can undo this action")
        return
    try:
        connection.send_result(msg["id"], await _async_apply(hass, "undo", msg, connection.user.id))
    except (KeyError, ValueError) as exc:
        _send_exception(connection, msg, exc)


@websocket_api.websocket_command(_MEMBERS_SCHEMA)
@callback
def websocket_members(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict) -> None:
    """Return every member (archived included) and the last completing member."""
    if not _runtime_is_available(hass, connection, msg):
        return
    store = _store(hass)
    connection.send_result(
        msg["id"], {"members": store.list_members(), "last_member_id": store.last_member_id()}
    )


@websocket_api.websocket_command(_MEMBER_CREATE_SCHEMA)
@websocket_api.async_response
async def websocket_member_create(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict) -> None:
    await _mutate(hass, connection, msg, "member_create")


@websocket_api.websocket_command(_MEMBER_UPDATE_SCHEMA)
@websocket_api.async_response
async def websocket_member_update(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict) -> None:
    await _mutate(hass, connection, msg, "member_update")


@websocket_api.websocket_command(_MEMBER_ARCHIVE_SCHEMA)
@websocket_api.async_response
async def websocket_member_archive(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict) -> None:
    await _mutate(hass, connection, msg, "member_archive")


@websocket_api.websocket_command(_TRIGGER_SCHEMA)
@websocket_api.async_response
async def websocket_trigger(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict) -> None:
    await _mutate(hass, connection, msg, "trigger")


@websocket_api.websocket_command(_DELETE_SCHEMA)
@websocket_api.async_response
async def websocket_delete(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict) -> None:
    await _mutate(hass, connection, msg, "delete")


@websocket_api.websocket_command(_TAGS_SCHEMA)
@callback
def websocket_tags(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict) -> None:
    """Return known Home Assistant NFC tags (id and name) to any authenticated user."""
    if not _runtime_is_available(hass, connection, msg):
        return
    connection.send_result(msg["id"], {"tags": tag_items(hass)})


@websocket_api.websocket_command(_SCAN_TAG_SCHEMA)
@websocket_api.async_response
async def websocket_scan_tag(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict
) -> None:
    """Wait up to 60 s for the next tag scan and return its tag id (B2)."""
    if not _runtime_is_available(hass, connection, msg):
        return
    if not _require_admin(connection, msg):
        return
    data = hass.data[DOMAIN]
    _resolve_scan_waiter(data, None)
    future = hass.loop.create_future()

    def _timeout() -> None:
        if not future.done():
            future.set_result(None)
        waiter = data.get("scan_waiter")
        if waiter and waiter[0] is future:
            data.pop("scan_waiter", None)

    timer = hass.loop.call_later(model.SCAN_TIMEOUT_SECONDS, _timeout)
    data["scan_waiter"] = (future, timer)
    try:
        tag_id = await future
    finally:
        timer.cancel()
        waiter = data.get("scan_waiter")
        if waiter and waiter[0] is future:
            data.pop("scan_waiter", None)
    connection.send_result(msg["id"], {"tag_id": tag_id})


@websocket_api.websocket_command(_SCAN_TAG_CANCEL_SCHEMA)
@callback
def websocket_scan_tag_cancel(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict
) -> None:
    """Cancel a pending "scan to link" command."""
    if not _runtime_is_available(hass, connection, msg):
        return
    if not _require_admin(connection, msg):
        return
    _resolve_scan_waiter(hass.data[DOMAIN], None)
    connection.send_result(msg["id"], {"cancelled": True})


async def _async_frontend_version(hass: HomeAssistant) -> str:
    """Return the integration version, read through the async loader (A11)."""
    integration = await async_get_integration(hass, DOMAIN)
    version = integration.version
    return str(version) if version is not None else "0"


async def _async_setup_runtime(hass: HomeAssistant) -> None:
    if DOMAIN in hass.data:
        return
    version = await _async_frontend_version(hass)
    root = Path(__file__).parent / "frontend"
    # The static path stays the bare URL; only the frontend URLs carry the
    # version query string so browser and service-worker caches bust on update.
    await hass.http.async_register_static_paths([
        frontend.StaticPathConfig(PANEL_URL, str(root / "panel.js"), cache_headers=False),
        frontend.StaticPathConfig(CARD_URL, str(root / "household-maintenance-card.js"), cache_headers=False),
    ])
    # Load the Lovelace card on every dashboard, in storage and YAML mode alike,
    # so no manual Lovelace resource is needed. A leftover manual resource is
    # harmless: the card script only defines its elements once.
    frontend.add_extra_js_url(hass, f"{CARD_URL}?v={version}")
    # The catalog is read from disk in the executor; a missing catalog is empty
    # and an invalid one is logged and ignored, so tasks keep working.
    catalog = await hass.async_add_executor_job(
        catalog_module.load_catalog_or_empty, Path(__file__).parent / CATALOG_DIRECTORY, _LOGGER
    )
    store = MaintenanceStore(hass, catalog)
    await store.async_load()
    hass.data[DOMAIN] = {DATA_STORE: store}
    websocket_api.async_register_command(hass, websocket_subscribe)
    websocket_api.async_register_command(hass, websocket_list)
    websocket_api.async_register_command(hass, websocket_catalog)
    websocket_api.async_register_command(hass, websocket_activate)
    websocket_api.async_register_command(hass, websocket_frequency_proposal)
    websocket_api.async_register_command(hass, websocket_create)
    websocket_api.async_register_command(hass, websocket_update)
    websocket_api.async_register_command(hass, websocket_complete)
    websocket_api.async_register_command(hass, websocket_postpone)
    websocket_api.async_register_command(hass, websocket_undo)
    websocket_api.async_register_command(hass, websocket_members)
    websocket_api.async_register_command(hass, websocket_member_create)
    websocket_api.async_register_command(hass, websocket_member_update)
    websocket_api.async_register_command(hass, websocket_member_archive)
    websocket_api.async_register_command(hass, websocket_trigger)
    websocket_api.async_register_command(hass, websocket_delete)
    websocket_api.async_register_command(hass, websocket_tags)
    websocket_api.async_register_command(hass, websocket_scan_tag)
    websocket_api.async_register_command(hass, websocket_scan_tag_cancel)


async def _async_register_panel(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """(Re)register the sidebar panel with the saved title and icon.

    Removing and re-adding only the panel keeps the options change live without
    reloading the whole entry, whose reload is broken today (AUD-02). The panel
    URL never changes, so the frontend link stays valid.
    """
    title = entry.options.get(CONF_SIDEBAR_TITLE, PANEL_TITLE)
    icon = entry.options.get(CONF_SIDEBAR_ICON, PANEL_ICON)
    version = await _async_frontend_version(hass)
    frontend.async_remove_panel(hass, PANEL_PATH, warn_if_unknown=False)
    await panel_custom.async_register_panel(
        hass,
        frontend_url_path=PANEL_PATH,
        webcomponent_name=PANEL_COMPONENT,
        module_url=f"{PANEL_URL}?v={version}",
        sidebar_title=title,
        sidebar_icon=icon,
        require_admin=False,
        config={"domain": DOMAIN},
    )


async def _async_options_update_listener(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Re-register the panel and the reminder schedule when options change."""
    await _async_register_panel(hass, entry)
    _async_schedule_reminders(hass, entry)


async def _async_require_admin_or_automation(hass: HomeAssistant, call: ServiceCall) -> None:
    """Refuse an action called by a non-admin user.

    Calls without a user (automations, scripts started by the system, NFC
    tags, physical buttons) are allowed.
    """
    user_id = call.context.user_id
    if user_id is None:
        return
    user = await hass.auth.async_get_user(user_id)
    if user is None:
        raise UnknownUser(context=call.context)
    if not user.is_admin:
        raise Unauthorized(context=call.context)


async def _async_call_action(hass: HomeAssistant, call: ServiceCall, operation: str) -> None:
    task_id = call.data[ATTR_TASK_ID]
    try:
        await _async_apply(hass, operation, dict(call.data), call.context.user_id)
    except KeyError as exc:
        raise ServiceValidationError(
            f"Unknown household task: {task_id}",
            translation_domain=DOMAIN,
            translation_key="task_not_found",
            translation_placeholders={"task_id": task_id},
        ) from exc
    except ValueError as exc:
        raise ServiceValidationError(
            f"Invalid operation on household task {task_id}: {exc}",
            translation_domain=DOMAIN,
            translation_key="invalid_operation",
            translation_placeholders={"task_id": task_id, "error": str(exc)},
        ) from exc


@callback
def _async_register_services(hass: HomeAssistant) -> None:
    async def handle_trigger(call: ServiceCall) -> None:
        # Triggering stays an administrator operation for people; automations may do it.
        await _async_require_admin_or_automation(hass, call)
        await _async_call_action(hass, call, "trigger")

    async def handle_complete(call: ServiceCall) -> None:
        # Anyone may complete a task. The history records the calling user, or
        # null when the call comes from an automation, an NFC tag or a button.
        await _async_call_action(hass, call, "complete")

    hass.services.async_register(DOMAIN, SERVICE_TRIGGER, handle_trigger, schema=_TRIGGER_SERVICE_SCHEMA)
    hass.services.async_register(DOMAIN, SERVICE_COMPLETE, handle_complete, schema=_COMPLETE_SERVICE_SCHEMA)


async def async_setup(hass: HomeAssistant, config: dict) -> bool:
    """Declare configuration validation for the config-entry integration."""
    return True


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Configure the single local task store through the UI integration flow."""
    await _async_setup_runtime(hass)
    await _async_register_panel(hass, entry)
    entry.async_on_unload(entry.add_update_listener(_async_options_update_listener))
    _async_register_services(hass)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    notifications = NotificationManager(hass, entry, _store(hass))
    hass.data[DOMAIN]["notifications"] = notifications

    async def _on_tag_scanned(event: Event) -> None:
        await _async_handle_tag_scanned(hass, event)

    entry.async_on_unload(hass.bus.async_listen(EVENT_TAG_SCANNED, _on_tag_scanned))
    _async_schedule_reminders(hass, entry)
    await _async_sync_trigger_listeners(hass)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload the due sensor and the actions, then release the task store."""
    if not await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        return False
    _async_remove_trigger_listeners(hass)
    data = hass.data.get(DOMAIN, {})
    if reminder_unsub := data.pop("reminder_unsub", None):
        reminder_unsub()
    _resolve_scan_waiter(data, None)
    if notifications := data.get("notifications"):
        notifications.async_shutdown()
    for service in (SERVICE_TRIGGER, SERVICE_COMPLETE):
        hass.services.async_remove(DOMAIN, service)
    frontend.async_remove_panel(hass, PANEL_PATH, warn_if_unknown=False)
    hass.data.pop(DOMAIN, None)
    return True

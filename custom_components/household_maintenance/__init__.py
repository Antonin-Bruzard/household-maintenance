"""Home Assistant entry point for the local Household Maintenance integration."""
from __future__ import annotations

from pathlib import Path
from typing import Any

import voluptuous as vol
from homeassistant.components import frontend, panel_custom, websocket_api
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import config_validation as cv

from . import model
from .const import (
    CARD_URL,
    DATA_STORE,
    DOMAIN,
    EVENT_UPDATED,
    PANEL_COMPONENT,
    PANEL_ICON,
    PANEL_PATH,
    PANEL_TITLE,
    PANEL_URL,
)
from .store import MaintenanceStore

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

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
_COMPLETE_SCHEMA = {vol.Required("type"): f"{DOMAIN}/complete", vol.Required("task_id"): str, vol.Optional("actual_minutes"): object}
_TRIGGER_SCHEMA = {vol.Required("type"): f"{DOMAIN}/trigger", vol.Required("task_id"): str}
_DELETE_SCHEMA = {vol.Required("type"): f"{DOMAIN}/delete", vol.Required("task_id"): str}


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
    """Ids that ``area_id`` and ``assignees`` may reference."""
    areas = {area.id for area in ar.async_get(hass).async_list_areas()}
    users = {user.id for user in await hass.auth.async_get_users() if user.is_active and not user.system_generated}
    return {"area_ids": areas, "user_ids": users}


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


async def _mutate(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict,
    operation: str,
    *,
    admin_only: bool = True,
) -> None:
    if not _runtime_is_available(hass, connection, msg):
        return
    if admin_only and not _require_admin(connection, msg):
        return
    try:
        store = _store(hass)
        result: dict[str, Any]
        if operation == "create":
            payload = {key: value for key, value in msg.items() if key not in ("id", "type")}
            result = await store.async_create(payload, **await _known_references(hass))
        elif operation == "update":
            result = await store.async_update(msg["task_id"], msg["changes"], **await _known_references(hass))
        elif operation == "complete":
            result = await store.async_complete(msg["task_id"], connection.user.id, msg.get("actual_minutes"))
        elif operation == "trigger":
            result = await store.async_trigger(msg["task_id"])
        else:
            await store.async_delete(msg["task_id"])
            result = {"task_id": msg["task_id"]}
        hass.bus.async_fire(EVENT_UPDATED, {"action": operation, "task_id": result.get("id", msg.get("task_id"))})
        connection.send_result(msg["id"], result)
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


@websocket_api.websocket_command(_COMPLETE_SCHEMA)
@websocket_api.async_response
async def websocket_complete(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict) -> None:
    # Any authenticated user may mark any task done, even one assigned to
    # someone else; the history entry records who did it.
    await _mutate(hass, connection, msg, "complete", admin_only=False)


@websocket_api.websocket_command(_TRIGGER_SCHEMA)
@websocket_api.async_response
async def websocket_trigger(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict) -> None:
    await _mutate(hass, connection, msg, "trigger")


@websocket_api.websocket_command(_DELETE_SCHEMA)
@websocket_api.async_response
async def websocket_delete(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict) -> None:
    await _mutate(hass, connection, msg, "delete")


async def _async_setup_runtime(hass: HomeAssistant) -> None:
    if DOMAIN in hass.data:
        return
    root = Path(__file__).parent / "frontend"
    await hass.http.async_register_static_paths([
        frontend.StaticPathConfig(PANEL_URL, str(root / "panel.js"), cache_headers=False),
        frontend.StaticPathConfig(CARD_URL, str(root / "household-maintenance-card.js"), cache_headers=False),
    ])
    # Every household member sees the panel; mutations are still checked per command.
    await panel_custom.async_register_panel(hass, frontend_url_path=PANEL_PATH, webcomponent_name=PANEL_COMPONENT, module_url=PANEL_URL, sidebar_title=PANEL_TITLE, sidebar_icon=PANEL_ICON, require_admin=False, config={"domain": DOMAIN})
    store = MaintenanceStore(hass)
    await store.async_load()
    hass.data[DOMAIN] = {DATA_STORE: store}
    websocket_api.async_register_command(hass, websocket_subscribe)
    websocket_api.async_register_command(hass, websocket_list)
    websocket_api.async_register_command(hass, websocket_create)
    websocket_api.async_register_command(hass, websocket_update)
    websocket_api.async_register_command(hass, websocket_complete)
    websocket_api.async_register_command(hass, websocket_trigger)
    websocket_api.async_register_command(hass, websocket_delete)


async def async_setup(hass: HomeAssistant, config: dict) -> bool:
    """Declare configuration validation for the config-entry integration."""
    return True


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Configure the single local task store through the UI integration flow."""
    await _async_setup_runtime(hass)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    hass.data.pop(DOMAIN, None)
    return True

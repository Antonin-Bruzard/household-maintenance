#!/usr/bin/env python3
"""Exercise Household Maintenance against a disposable Home Assistant Core.

Usage:
  verify_ha_runtime.py --seed-v1-store   # before the container starts
  verify_ha_runtime.py                   # once the container is running

The workflow starts an isolated container with this repository copied to
/config/custom_components. ``--seed-v1-store`` first writes a non-empty
version 1 task store so the run proves the v1 -> v2 Store migration. It also
writes two throwaway automations that call the ``household_maintenance``
actions when a CI event fires, so the run proves the user-less automation
path of the actions.

The main run onboards a local administrator, creates a local non-admin
household member, and uses Home Assistant's authenticated WebSocket API to
check the v2 task contract, the permission split (any user may list and
complete; only administrators create, update, trigger and delete), and that
tasks and completion history survive a container restart. It also checks
the ``household_maintenance.trigger`` / ``household_maintenance.complete``
actions (registration, permissions through ``call_service``, history, the
automation path with a null user) and the ``sensor.household_maintenance_due``
state and ``tasks`` attribute. It deliberately prints no bearer token. All
credentials are throwaway CI values.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, NoReturn

import websocket  # type: ignore[import-not-found]

BASE_URL = os.environ.get("HA_URL", "http://127.0.0.1:8123")
WS_URL = BASE_URL.replace("http://", "ws://", 1).replace("https://", "wss://", 1) + "/api/websocket"
CLIENT_ID = f"{BASE_URL}/"
CONFIG_DIR = Path(os.environ.get("HA_CONFIG", ".ha-config"))
CONTAINER = os.environ.get("HA_CONTAINER", "household-maintenance-ci")
STORE_FILE = CONFIG_DIR / ".storage" / "household_maintenance.tasks"
DOMAIN = "household_maintenance"
EVENT_UPDATED = f"{DOMAIN}_updated"
SENSOR_ENTITY = f"sensor.{DOMAIN}_due"
SENSOR_TASK_FIELDS = ("id", "title", "status", "due_at", "area_id", "estimated_minutes", "concrete_risk")
CI_TRIGGER_EVENT = f"{DOMAIN}_ci_trigger"
CI_COMPLETE_EVENT = f"{DOMAIN}_ci_complete"
CONFIGURATION_FILE = CONFIG_DIR / "configuration.yaml"
AUTOMATIONS_FILE = CONFIG_DIR / "automations.yaml"
# Classic automation syntax, accepted by Home Assistant 2024.7 and later.
CI_AUTOMATIONS = f"""- id: household_maintenance_ci_trigger
  alias: CI trigger a household task
  mode: queued
  trigger:
    - platform: event
      event_type: {CI_TRIGGER_EVENT}
  action:
    - service: {DOMAIN}.trigger
      data:
        task_id: "{{{{ trigger.event.data.task_id }}}}"
- id: household_maintenance_ci_complete
  alias: CI complete a household task
  mode: queued
  trigger:
    - platform: event
      event_type: {CI_COMPLETE_EVENT}
  action:
    - service: {DOMAIN}.complete
      data:
        task_id: "{{{{ trigger.event.data.task_id }}}}"
"""
MEMBER_USERNAME = "ci-member"
MEMBER_PASSWORD = "ci-only-member-password-not-a-secret"

# A non-empty store as written by the version 1 integration (priority,
# recurrence_days, single completed_at).
V1_STORE = {
    "version": 1,
    "minor_version": 1,
    "key": f"{DOMAIN}.tasks",
    "data": {
        "data_version": 1,
        "tasks": [
            {
                "id": "v1-smoke-detector",
                "title": "Test smoke detectors",
                "description": "Seeded v1 task",
                "priority": "critical",
                "due_at": "2030-03-01T09:00:00+00:00",
                "recurrence_days": 180,
                "advance_notice_days": 14,
                "completed_at": "2029-09-01T09:00:00+00:00",
                "created_at": "2029-01-01T00:00:00+00:00",
                "updated_at": "2029-09-01T09:00:00+00:00",
            },
            {
                "id": "v1-dust-shelves",
                "title": "Dust shelves",
                "description": None,
                "priority": "low",
                "due_at": "2030-04-01T09:00:00+00:00",
                "recurrence_days": 30,
                "advance_notice_days": 7,
                "completed_at": None,
                "created_at": "2029-01-02T00:00:00+00:00",
                "updated_at": "2029-01-02T00:00:00+00:00",
            },
        ],
    },
}


def fail(message: str) -> NoReturn:
    raise AssertionError(message)


def request_json(path: str, payload: dict[str, Any] | None = None, token: str | None = None) -> dict[str, Any]:
    body = None
    headers = {"Accept": "application/json"}
    if payload is not None:
        body = json.dumps(payload).encode()
        headers["Content-Type"] = "application/json"
    if token:
        headers["Authorization"] = f"Bearer {token}"
    request = urllib.request.Request(f"{BASE_URL}{path}", data=body, headers=headers, method="POST" if payload is not None else "GET")
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            return json.loads(response.read().decode())
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode(errors="replace")
        fail(f"HTTP {exc.code} for {path}: {detail}")


def request_form(path: str, values: dict[str, str]) -> dict[str, Any]:
    request = urllib.request.Request(
        f"{BASE_URL}{path}",
        data=urllib.parse.urlencode(values).encode(),
        headers={"Content-Type": "application/x-www-form-urlencoded", "Accept": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            return json.loads(response.read().decode())
    except urllib.error.HTTPError as exc:
        fail(f"Token exchange failed: HTTP {exc.code}: {exc.read().decode(errors='replace')}")


def get_text(path: str, token: str) -> str:
    request = urllib.request.Request(f"{BASE_URL}{path}", headers={"Authorization": f"Bearer {token}"})
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            if response.status != 200:
                fail(f"Unexpected status {response.status} for {path}")
            return response.read().decode()
    except urllib.error.HTTPError as exc:
        fail(f"Static resource unavailable at {path}: HTTP {exc.code}")


def wait_for_home_assistant() -> None:
    deadline = time.monotonic() + 300
    while time.monotonic() < deadline:
        try:
            request = urllib.request.Request(f"{BASE_URL}/api/onboarding")
            with urllib.request.urlopen(request, timeout=5) as response:
                if response.status == 200:
                    print("Home Assistant API is ready.")
                    return
        except (OSError, urllib.error.URLError, TimeoutError):
            time.sleep(2)
    fail("Home Assistant did not become ready within five minutes")


def onboard_admin() -> str:
    user = request_json(
        "/api/onboarding/users",
        {
            "client_id": CLIENT_ID,
            "name": "CI Administrator",
            "username": "ci-admin",
            "password": "ci-only-password-not-a-secret",
            "language": "en",
        },
    )
    auth_code = user.get("auth_code")
    if not isinstance(auth_code, str) or not auth_code:
        fail("Onboarding did not return an authorization code")
    token_response = request_form(
        "/auth/token",
        {"client_id": CLIENT_ID, "grant_type": "authorization_code", "code": auth_code},
    )
    token = token_response.get("access_token")
    if not isinstance(token, str) or not token:
        fail("Onboarding token exchange did not return an access token")
    # Complete the core-config onboarding stage so this is a normal initialized
    # Core instance, while deliberately leaving all optional cloud features off.
    request_json("/api/onboarding/core_config", {}, token)
    print("Created a local disposable Home Assistant administrator.")
    return token


class HomeAssistantWebSocket:
    def __init__(self, token: str) -> None:
        self._socket = websocket.create_connection(WS_URL, timeout=20)
        greeting = self._recv()
        if greeting.get("type") != "auth_required":
            fail(f"Expected auth_required, got {greeting}")
        self._send({"type": "auth", "access_token": token})
        authenticated = self._recv()
        if authenticated.get("type") != "auth_ok":
            fail(f"WebSocket authentication failed: {authenticated}")
        self._next_id = 1
        self.events: list[dict[str, Any]] = []

    def close(self) -> None:
        self._socket.close()

    def _send(self, payload: dict[str, Any]) -> None:
        self._socket.send(json.dumps(payload))

    def _recv(self) -> dict[str, Any]:
        return json.loads(self._socket.recv())

    def call(self, command: dict[str, Any], allow_error: bool = False) -> dict[str, Any]:
        request_id = self._next_id
        self._next_id += 1
        self._send({"id": request_id, **command})
        while True:
            message = self._recv()
            if message.get("type") == "event":
                self.events.append(message)
                continue
            if message.get("id") != request_id:
                continue
            if not message.get("success"):
                if allow_error:
                    return {"_error": message.get("error", {})}
                fail(f"WebSocket command {command['type']} failed: {message}")
            return message.get("result", {})

    def wait_for_event(self, event_type: str = EVENT_UPDATED, timeout: float = 10) -> dict[str, Any]:
        """Consume and return the first buffered or incoming event of a type."""
        deadline = time.monotonic() + timeout
        try:
            while time.monotonic() < deadline:
                for index, event in enumerate(self.events):
                    if event.get("event", {}).get("event_type") == event_type:
                        return self.events.pop(index)
                self._socket.settimeout(max(0.1, deadline - time.monotonic()))
                try:
                    message = self._recv()
                except websocket.WebSocketTimeoutException:
                    break
                if message.get("type") == "event":
                    self.events.append(message)
        finally:
            self._socket.settimeout(20)
        fail(f"Did not receive {event_type} after mutation")

    def expect_error(self, command: dict[str, Any], code: str) -> None:
        error = self.call(command, allow_error=True).get("_error")
        if not error or error.get("code") != code:
            fail(f"{command['type']} should fail with {code}, got {error or 'success'}")


def wait_for_integration(ws: HomeAssistantWebSocket) -> None:
    deadline = time.monotonic() + 90
    while time.monotonic() < deadline:
        request_id = ws._next_id
        ws._next_id += 1
        ws._send({"id": request_id, "type": "household_maintenance/list", "status": "all", "sort": "computed"})
        while True:
            message = ws._recv()
            if message.get("type") == "event":
                ws.events.append(message)
                continue
            if message.get("id") != request_id:
                continue
            if message.get("success"):
                print("Integration loaded and WebSocket commands are available.")
                return
            error_code = message.get("error", {}).get("code")
            if error_code in {"not_loaded", "unknown_command"}:
                time.sleep(1)
                break
            fail(f"Integration failed while setting up: {message}")
    fail("Integration did not load after its config flow completed")


def configure_integration(token: str, ws: HomeAssistantWebSocket) -> None:
    deadline = time.monotonic() + 90
    while time.monotonic() < deadline:
        try:
            result = request_json(
                "/api/config/config_entries/flow",
                {"handler": "household_maintenance", "show_advanced_options": False},
                token,
            )
        except AssertionError as exc:
            if "HTTP 404" in str(exc):
                # The local config API is still loading from default_config.
                time.sleep(1)
                continue
            raise
        if result.get("type") == "create_entry":
            wait_for_integration(ws)
            return
        if result.get("type") == "form":
            fail(f"Unexpected interactive form in local config flow: {result}")
        if result.get("reason") == "already_configured":
            wait_for_integration(ws)
            return
        if not result:
            time.sleep(1)
            continue
        fail(f"Config flow did not create the local entry: {result}")
    fail("Home Assistant did not register the local config-entry API")


def assert_static_assets(token: str) -> None:
    panel = get_text("/household_maintenance/panel.js", token)
    card = get_text("/household_maintenance/household-maintenance-card.js", token)
    if "customElements.define(\"household-maintenance-panel\"" not in panel:
        fail("Management panel resource is not the expected web component")
    if "window.customCards" not in card or "household-maintenance-card" not in card:
        fail("Lovelace card resource is not declared as a custom card")
    print("Panel and Lovelace card resources are served by Home Assistant.")




def seed_v1_store() -> None:
    """Write a non-empty version 1 store and the CI automations before Home Assistant starts."""
    STORE_FILE.parent.mkdir(parents=True, exist_ok=True)
    STORE_FILE.write_text(json.dumps(V1_STORE, indent=2) + "\n", encoding="utf-8")
    print(f"Seeded a version 1 store with {len(V1_STORE['data']['tasks'])} tasks.")
    configuration = CONFIGURATION_FILE.read_text(encoding="utf-8") if CONFIGURATION_FILE.is_file() else "default_config:\n"
    if "automation:" not in configuration:
        configuration = configuration.rstrip("\n") + "\nautomation: !include automations.yaml\n"
    CONFIGURATION_FILE.write_text(configuration, encoding="utf-8")
    AUTOMATIONS_FILE.write_text(CI_AUTOMATIONS, encoding="utf-8")
    print("Seeded two event-driven automations that call the household_maintenance actions.")


def read_store_file() -> dict[str, Any]:
    deadline = time.monotonic() + 30
    while not STORE_FILE.is_file() and time.monotonic() < deadline:
        time.sleep(1)
    try:
        text = STORE_FILE.read_text(encoding="utf-8")
    except PermissionError:
        # Files written by the container's root user may not be readable by the runner.
        text = subprocess.run(
            ["docker", "exec", CONTAINER, "cat", f"/config/.storage/{STORE_FILE.name}"],
            check=True,
            capture_output=True,
            text=True,
        ).stdout
    except FileNotFoundError:
        fail("Home Assistant Store file was not written")
    return json.loads(text)


def login_member() -> str:
    """Obtain an access token for the non-admin user through the login flow."""
    flow = request_json(
        "/auth/login_flow",
        {"client_id": CLIENT_ID, "handler": ["homeassistant", None], "redirect_uri": CLIENT_ID},
    )
    flow_id = flow.get("flow_id")
    if not isinstance(flow_id, str):
        fail(f"Login flow did not start: {flow}")
    step = request_json(
        f"/auth/login_flow/{flow_id}",
        {"client_id": CLIENT_ID, "username": MEMBER_USERNAME, "password": MEMBER_PASSWORD},
    )
    if step.get("type") != "create_entry" or not isinstance(step.get("result"), str):
        fail(f"Non-admin login did not succeed: {step.get('type')} {step.get('errors')}")
    token = request_form(
        "/auth/token",
        {"client_id": CLIENT_ID, "grant_type": "authorization_code", "code": step["result"]},
    ).get("access_token")
    if not isinstance(token, str) or not token:
        fail("Non-admin token exchange did not return an access token")
    return token


def create_member(admin: HomeAssistantWebSocket) -> tuple[str, str]:
    """Create a local non-admin household member; return (user_id, token)."""
    user = admin.call({"type": "config/auth/create", "name": "CI Household Member", "group_ids": ["system-users"]}).get("user", {})
    user_id = user.get("id")
    if not isinstance(user_id, str) or user.get("is_admin"):
        fail(f"Could not create a non-admin user: {user}")
    admin.call(
        {
            "type": "config/auth_provider/homeassistant/create",
            "user_id": user_id,
            "username": MEMBER_USERNAME,
            "password": MEMBER_PASSWORD,
        }
    )
    token = login_member()
    print("Created a local non-admin household member and obtained its token.")
    return user_id, token


def list_tasks(ws: HomeAssistantWebSocket, status: str = "all", sort: str = "computed") -> list[dict[str, Any]]:
    return ws.call({"type": f"{DOMAIN}/list", "status": status, "sort": sort}).get("tasks", [])


def by_id(tasks: list[dict[str, Any]], task_id: str) -> dict[str, Any]:
    matching = [task for task in tasks if task.get("id") == task_id]
    if len(matching) != 1:
        fail(f"Expected task {task_id} once in {tasks}")
    return matching[0]


def assert_v1_migration(admin: HomeAssistantWebSocket) -> None:
    tasks = list_tasks(admin)
    smoke = by_id(tasks, "v1-smoke-detector")
    dust = by_id(tasks, "v1-dust-shelves")
    for task in (smoke, dust):
        for legacy in ("priority", "recurrence_days", "completed_at"):
            if legacy in task:
                fail(f"Migrated task still has v1 field {legacy}: {task}")
        if task.get("effort") != "medium" or task.get("assignees") != [] or task.get("area_id") is not None:
            fail(f"Migrated task lacks v2 defaults: {task}")
    if smoke.get("recurrence") != {"type": "interval", "days": 180} or smoke.get("concrete_risk") is not True:
        fail(f"Critical v1 task was not migrated to an at-risk interval task: {smoke}")
    if smoke.get("history") != [{"completed_at": "2029-09-01T09:00:00+00:00", "actual_minutes": None, "user_id": None}]:
        fail(f"v1 completed_at was not migrated to history: {smoke}")
    if dust.get("recurrence") != {"type": "interval", "days": 30} or dust.get("concrete_risk") is not False or dust.get("history") != []:
        fail(f"Low-priority v1 task was not migrated correctly: {dust}")
    stored = read_store_file()
    if stored.get("version") != 2:
        fail(f"Store file was not rewritten as version 2: version={stored.get('version')}")
    if any("priority" in task for task in stored.get("data", {}).get("tasks", [])):
        fail("Store file still contains priority after migration")
    print("Version 1 store was migrated to version 2 on load.")


def exercise_admin_contract(admin: HomeAssistantWebSocket, member_id: str, area_id: str) -> dict[str, str]:
    """Create v2 tasks as administrator and check validation; return their ids."""
    valid = {"type": f"{DOMAIN}/create", "title": "Invalid", "recurrence": {"type": "interval", "days": 7}, "due_at": "2030-01-01T09:00:00+00:00"}
    admin.expect_error({**valid, "due_at": "not-a-date"}, "invalid_task")
    admin.expect_error({**valid, "area_id": "no-such-area"}, "invalid_task")
    admin.expect_error({**valid, "assignees": ["no-such-user"]}, "invalid_task")
    admin.expect_error({**valid, "estimated_minutes": 601}, "invalid_task")
    admin.expect_error({**valid, "recurrence": {"type": "weekly"}}, "invalid_task")
    admin.expect_error({**valid, "priority": "high"}, "invalid_format")
    admin.expect_error({"type": f"{DOMAIN}/list", "sort": "priority"}, "invalid_format")

    admin.events.clear()
    interval = admin.call(
        {
            "type": f"{DOMAIN}/create",
            "title": "Replace kitchen smoke detector battery",
            "description": "CI runtime proof",
            "area_id": area_id,
            "recurrence": {"type": "interval", "days": 365},
            "due_at": "2030-01-02T09:30:00+00:00",
            "advance_notice_days": 14,
            "estimated_minutes": 10,
            "effort": "low",
            "assignees": [member_id],
            "concrete_risk": True,
        }
    )
    if not isinstance(interval.get("id"), str) or "priority" in interval:
        fail(f"Create response is not a v2 task: {interval}")
    if interval.get("area_id") != area_id or interval.get("assignees") != [member_id] or interval.get("history") != []:
        fail(f"Create did not keep v2 fields: {interval}")
    admin.wait_for_event()

    updated = admin.call(
        {"type": f"{DOMAIN}/update", "task_id": interval["id"], "changes": {"title": "Replace smoke detector battery", "effort": "medium"}}
    )
    if updated.get("title") != "Replace smoke detector battery" or updated.get("effort") != "medium":
        fail(f"Update did not persist expected fields: {updated}")
    admin.expect_error({"type": f"{DOMAIN}/update", "task_id": interval["id"], "changes": {"priority": "critical"}}, "invalid_task")
    admin.wait_for_event()

    triggered = admin.call({"type": f"{DOMAIN}/create", "title": "Clean dehumidifier filter", "recurrence": {"type": "triggered"}})
    if triggered.get("status") != "dormant" or triggered.get("due_at") is not None:
        fail(f"New triggered task is not dormant: {triggered}")
    fired = admin.call({"type": f"{DOMAIN}/trigger", "task_id": triggered["id"]})
    if fired.get("status") != "due_today" or not fired.get("due_at"):
        fail(f"Trigger did not make the task due: {fired}")
    admin.expect_error({"type": f"{DOMAIN}/trigger", "task_id": interval["id"]}, "invalid_task")

    once = admin.call({"type": f"{DOMAIN}/create", "title": "Fix wardrobe hinge", "recurrence": {"type": "once"}})
    if once.get("status") != "unscheduled":
        fail(f"New one-off task without due date is not unscheduled: {once}")
    print("Administrator create/update/trigger and v2 validation succeeded.")
    return {"interval": interval["id"], "triggered": triggered["id"], "once": once["id"]}


def exercise_member_permissions(member_token: str, member_id: str, ids: dict[str, str]) -> None:
    member = HomeAssistantWebSocket(member_token)
    try:
        tasks = list_tasks(member)
        by_id(tasks, ids["interval"])
        member.call({"type": f"{DOMAIN}/subscribe"})

        completed = member.call({"type": f"{DOMAIN}/complete", "task_id": ids["interval"], "actual_minutes": 12})
        last = (completed.get("history") or [{}])[-1]
        if last.get("user_id") != member_id or last.get("actual_minutes") != 12 or not last.get("completed_at"):
            fail(f"Member completion was not recorded in history: {completed}")
        if completed.get("status") != "scheduled":
            fail(f"Interval completion did not reschedule the task: {completed}")
        event = member.wait_for_event()
        if event.get("event", {}).get("data", {}).get("action") != "complete":
            fail(f"Subscription did not forward the completion event: {event}")

        triggered = member.call({"type": f"{DOMAIN}/complete", "task_id": ids["triggered"]})
        if triggered.get("status") != "dormant" or triggered.get("history", [{}])[-1].get("actual_minutes") is not None:
            fail(f"Triggered completion did not return the task to dormant: {triggered}")
        once = member.call({"type": f"{DOMAIN}/complete", "task_id": ids["once"]})
        if once.get("status") != "done":
            fail(f"One-off completion did not mark the task done: {once}")
        if any(task.get("id") == ids["once"] for task in list_tasks(member)):
            fail("Done task is still listed by default")
        by_id(list_tasks(member, status="done"), ids["once"])

        member.expect_error({"type": f"{DOMAIN}/complete", "task_id": ids["interval"], "actual_minutes": 0}, "invalid_task")
        member.expect_error(
            {"type": f"{DOMAIN}/create", "title": "Not allowed", "recurrence": {"type": "once"}}, "unauthorized"
        )
        member.expect_error(
            {"type": f"{DOMAIN}/update", "task_id": ids["interval"], "changes": {"title": "Not allowed"}}, "unauthorized"
        )
        member.expect_error({"type": f"{DOMAIN}/delete", "task_id": ids["interval"]}, "unauthorized")
        member.expect_error({"type": f"{DOMAIN}/trigger", "task_id": ids["triggered"]}, "unauthorized")
    finally:
        member.close()
    print("Non-admin member can list and complete, and is refused create/update/delete/trigger.")


def call_action(ws: HomeAssistantWebSocket, service: str, data: dict[str, Any]) -> dict[str, Any]:
    """Call a household_maintenance action; return the result or {"_error": ...}."""
    return ws.call({"type": "call_service", "domain": DOMAIN, "service": service, "service_data": data}, allow_error=True)


def is_unauthorized(error: dict[str, Any] | None) -> bool:
    # Home Assistant 2024.7 reports Unauthorized raised by an action as
    # home_assistant_error "Unauthorized"; later versions may use unauthorized.
    if not error:
        return False
    if error.get("code") == "unauthorized":
        return True
    return error.get("code") == "home_assistant_error" and "unauthorized" in str(error.get("message", "")).lower()


def expected_sensor(ws: HomeAssistantWebSocket) -> tuple[str, list[dict[str, Any]]]:
    """Sensor state and ``tasks`` attribute derived from the list command."""
    tasks = list_tasks(ws)
    count = sum(1 for task in tasks if task.get("status") in ("overdue", "due_today"))
    top = [
        {field: task.get(field) for field in SENSOR_TASK_FIELDS}
        for task in tasks
        if task.get("status") in ("overdue", "due_today", "upcoming")
    ][:3]
    return str(count), top


def sensor_state(ws: HomeAssistantWebSocket) -> dict[str, Any] | None:
    for state in ws.call({"type": "get_states"}):
        if state.get("entity_id") == SENSOR_ENTITY:
            return state
    return None


def sensor_task_ids(state: dict[str, Any]) -> list[str]:
    return [task.get("id") for task in state.get("attributes", {}).get("tasks", [])]


def wait_for_sensor(ws: HomeAssistantWebSocket, description: str, condition=None, timeout: float = 15) -> dict[str, Any]:
    """Wait until the sensor matches the task list (and an optional condition)."""
    deadline = time.monotonic() + timeout
    state: dict[str, Any] | None = None
    expected: tuple[str, list[dict[str, Any]]] = ("", [])
    while time.monotonic() < deadline:
        state = sensor_state(ws)
        expected = expected_sensor(ws)
        if (
            state is not None
            and state.get("state") == expected[0]
            and state.get("attributes", {}).get("tasks") == expected[1]
            and (condition is None or condition(state))
        ):
            return state
        time.sleep(0.5)
    fail(f"{SENSOR_ENTITY} does not reflect {description}: got {state}, expected state/tasks {expected}")


def wait_for_task(ws: HomeAssistantWebSocket, task_id: str, condition, description: str, timeout: float = 15) -> dict[str, Any]:
    deadline = time.monotonic() + timeout
    task: dict[str, Any] = {}
    while time.monotonic() < deadline:
        task = by_id(list_tasks(ws), task_id)
        if condition(task):
            return task
        time.sleep(0.5)
    fail(f"Task {task_id} did not reach {description}: {task}")


def assert_event(ws: HomeAssistantWebSocket, action: str, task_id: str) -> None:
    data = ws.wait_for_event().get("event", {}).get("data", {})
    if data != {"action": action, "task_id": task_id}:
        fail(f"Expected {EVENT_UPDATED} {{action: {action}, task_id: {task_id}}}, got {data}")


def exercise_actions_and_sensor(token: str, member_token: str, member_id: str) -> str:
    """Check the trigger/complete actions and the due sensor; return the laundry task id."""
    admin = HomeAssistantWebSocket(token)
    member = HomeAssistantWebSocket(member_token)
    try:
        admin.call({"type": "subscribe_events", "event_type": EVENT_UPDATED})
        services = admin.call({"type": "get_services"}).get(DOMAIN, {})
        for name in ("trigger", "complete"):
            if name not in services:
                fail(f"Action {DOMAIN}.{name} is not registered: {sorted(services)}")
        if "actual_minutes" not in services["complete"].get("fields", {}):
            fail(f"complete action does not describe actual_minutes: {services['complete']}")
        print("Actions household_maintenance.trigger and household_maintenance.complete are registered.")

        initial = wait_for_sensor(admin, "the initial task list")
        if initial.get("attributes", {}).get("icon") != "mdi:broom":
            fail(f"Due sensor has an unexpected icon: {initial}")

        laundry = admin.call(
            {"type": f"{DOMAIN}/create", "title": "Hang out the laundry", "recurrence": {"type": "triggered"}, "estimated_minutes": 10}
        )
        laundry_id = laundry["id"]
        assert_event(admin, "create", laundry_id)
        baseline = wait_for_sensor(admin, "a new dormant task", lambda state: laundry_id not in sensor_task_ids(state))
        base_count = int(baseline["state"])

        # Non-admin users may not trigger, even through call_service.
        error = call_action(member, "trigger", {"task_id": laundry_id}).get("_error")
        if not is_unauthorized(error):
            fail(f"Non-admin trigger action should be unauthorized, got {error or 'success'}")
        if by_id(list_tasks(admin), laundry_id).get("status") != "dormant":
            fail("Refused trigger action still changed the task")

        error = call_action(admin, "trigger", {"task_id": "no-such-task"}).get("_error")
        if not error or error.get("code") != "service_validation_error":
            fail(f"Unknown task_id should be a service validation error, got {error or 'success'}")
        error = call_action(admin, "trigger", {"task_id": "v1-smoke-detector"}).get("_error")
        if not error or error.get("code") != "service_validation_error":
            fail(f"Triggering an interval task should be a service validation error, got {error or 'success'}")
        error = call_action(member, "complete", {"task_id": laundry_id, "actual_minutes": 0}).get("_error")
        if not error or error.get("code") not in ("invalid_format", "service_validation_error"):
            fail(f"actual_minutes 0 should be refused by the action schema, got {error or 'success'}")
        print("Actions refuse a non-admin trigger, unknown task ids and invalid values.")

        # An automation (no user in its context) may trigger.
        admin.call({"type": "fire_event", "event_type": CI_TRIGGER_EVENT, "event_data": {"task_id": laundry_id}})
        assert_event(admin, "trigger", laundry_id)
        fired = wait_for_task(admin, laundry_id, lambda task: task.get("status") == "due_today", "due_today after the automation")
        wait_for_sensor(
            admin,
            "a triggered task",
            lambda state: laundry_id in sensor_task_ids(state) and int(state["state"]) == base_count + 1,
        )

        # An administrator may trigger through call_service; a pending task keeps its due date.
        result = call_action(admin, "trigger", {"task_id": laundry_id})
        if "_error" in result:
            fail(f"Administrator trigger action failed: {result}")
        assert_event(admin, "trigger", laundry_id)
        if by_id(list_tasks(admin), laundry_id).get("due_at") != fired.get("due_at"):
            fail("Re-triggering a pending task changed its due date")
        print("Automation and administrator trigger actions wake a dormant task.")

        # Any user may complete; the history records them.
        result = call_action(member, "complete", {"task_id": laundry_id, "actual_minutes": 7})
        if "_error" in result:
            fail(f"Non-admin complete action failed: {result}")
        assert_event(admin, "complete", laundry_id)
        done = by_id(list_tasks(admin), laundry_id)
        last = (done.get("history") or [{}])[-1]
        if done.get("status") != "dormant" or last.get("user_id") != member_id or last.get("actual_minutes") != 7:
            fail(f"Member complete action was not recorded in history: {done}")
        wait_for_sensor(
            admin,
            "a completed task",
            lambda state: laundry_id not in sensor_task_ids(state) and int(state["state"]) == base_count,
        )

        # An automation completes with a null user.
        admin.call({"type": "fire_event", "event_type": CI_TRIGGER_EVENT, "event_data": {"task_id": laundry_id}})
        assert_event(admin, "trigger", laundry_id)
        admin.call({"type": "fire_event", "event_type": CI_COMPLETE_EVENT, "event_data": {"task_id": laundry_id}})
        assert_event(admin, "complete", laundry_id)
        done = wait_for_task(admin, laundry_id, lambda task: len(task.get("history", [])) == 2, "a second history entry")
        if done.get("status") != "dormant" or done["history"][-1] != {
            "completed_at": done["history"][-1].get("completed_at"),
            "actual_minutes": None,
            "user_id": None,
        }:
            fail(f"Automation completion should record a null user: {done}")
        wait_for_sensor(admin, "an automation completion", lambda state: int(state["state"]) == base_count)
        print("Complete action records the member, or null for an automation; the due sensor follows every change.")
        return laundry_id
    finally:
        member.close()
        admin.close()


def exercise_runtime(token: str) -> None:
    admin = HomeAssistantWebSocket(token)
    try:
        admin.call({"type": "subscribe_events", "event_type": EVENT_UPDATED})
        configure_integration(token, admin)
        assert_static_assets(token)
        assert_v1_migration(admin)
        area = admin.call({"type": "config/area_registry/create", "name": "CI Kitchen"})
        area_id = area.get("area_id")
        if not isinstance(area_id, str):
            fail(f"Could not create a Home Assistant area: {area}")
        member_id, member_token = create_member(admin)
        ids = exercise_admin_contract(admin, member_id, area_id)
    finally:
        admin.close()

    exercise_member_permissions(member_token, member_id, ids)
    laundry_id = exercise_actions_and_sensor(token, member_token, member_id)

    stored = read_store_file()
    stored_task = by_id(stored.get("data", {}).get("tasks", []), ids["interval"])
    if stored_task.get("history", [{}])[-1].get("user_id") != member_id:
        fail("Completion history was not written to the Home Assistant Store")
    print("Tasks and completion history were written to the Home Assistant Store.")

    subprocess.run(["docker", "restart", CONTAINER], check=True, stdout=subprocess.DEVNULL)
    wait_for_home_assistant()

    persisted = HomeAssistantWebSocket(token)
    try:
        wait_for_integration(persisted)
        tasks = list_tasks(persisted)
        interval = by_id(tasks, ids["interval"])
        history = interval.get("history", [])
        if len(history) != 1 or history[0].get("user_id") != member_id or history[0].get("actual_minutes") != 12:
            fail(f"Completion history did not survive restart: {interval}")
        if interval.get("title") != "Replace smoke detector battery" or interval.get("assignees") != [member_id]:
            fail(f"Task fields did not survive restart: {interval}")
        smoke = by_id(tasks, "v1-smoke-detector")
        if len(smoke.get("history", [])) != 1:
            fail(f"Migrated history did not survive restart: {smoke}")
        by_id(list_tasks(persisted, status="done"), ids["once"])
        by_id(list_tasks(persisted, status="dormant"), ids["triggered"])
        laundry = by_id(list_tasks(persisted, status="dormant"), laundry_id)
        if [entry.get("user_id") for entry in laundry.get("history", [])] != [member_id, None]:
            fail(f"Action completion history did not survive restart: {laundry}")
        wait_for_sensor(persisted, "the task list after restart", timeout=60)

        persisted.call({"type": f"{DOMAIN}/delete", "task_id": ids["interval"]})
        if any(task.get("id") == ids["interval"] for task in list_tasks(persisted)):
            fail("Delete did not remove the task")
    finally:
        persisted.close()
    print("Tasks and history survived restart; delete operation also succeeded.")


def main(argv: list[str]) -> int:
    if argv == ["--seed-v1-store"]:
        seed_v1_store()
        return 0
    if argv:
        fail(f"Unknown arguments: {argv}")
    wait_for_home_assistant()
    token = onboard_admin()
    exercise_runtime(token)
    print("Home Assistant runtime verification passed.")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main(sys.argv[1:]))
    except Exception as exc:
        print(f"Home Assistant runtime verification failed: {exc}", file=sys.stderr)
        raise

#!/usr/bin/env python3
"""Exercise Household Maintenance against a disposable Home Assistant Core.

Usage:
  verify_ha_runtime.py --seed-v1-store   # before the container starts
  verify_ha_runtime.py                   # once the container is running

The check starts an isolated container with this repository copied to
/config/custom_components. ``--seed-v1-store`` first writes a non-empty
version 1 task store so the run proves the v1 -> v8 Store migration. It also
writes two throwaway automations that call the ``household_maintenance``
actions when a CI event fires, so the run proves the user-less automation
path of the actions, and copies the small test task catalog of
``tests/fixtures/catalog`` into the *copied* integration of the CI config
directory (never into the repository's integration directory), replacing any
shipped catalog so the checks do not depend on the real catalog content.

The main run onboards a local administrator, creates a local non-admin
household member, and uses Home Assistant's authenticated WebSocket API to
check the v2 task contract, the permission split (any user may list and
complete; only administrators create, update, trigger and delete), and that
tasks and completion history survive a container restart. It also checks
the ``household_maintenance.trigger`` / ``household_maintenance.complete``
actions (registration, permissions through ``call_service``, history, the
automation path with a null user) and the ``sensor.household_maintenance_due``
state and ``tasks`` attribute.

For the task catalog it checks the ``catalog`` command for the administrator
and the non-admin member (languages, retired flag, no ``sources``, the
``active`` links), a grouped ``activate`` (default due dates, declared
"last time done" history, a single update event), that a batch with one
invalid item creates nothing, that non-admin users cannot activate, the
``last_done_at`` change of ``update``, and that catalog-linked tasks survive a
restart. Finally it writes a version 2 store into the running container,
restarts it and checks the v2 -> v8 migration.

It also opens the integration options flow and customises the sidebar panel
name and icon, checks that the panel changes without a restart, refuses an
empty title, and confirms both options survive a restart.

For notifications it registers a disposable companion app that receives its
pushes over the WebSocket channel, then checks the notification of a triggered
task, that Jinja delimiters arrive as plain text, the ``clear_notification`` on
completion and deletion, that dated tasks refuse ``notify``, the time window and
the admin restriction. The ``cycle_end`` pass counter is driven through the real entity.

It deliberately prints no bearer token. All credentials are throwaway CI
values.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import shutil
import urllib.request
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, NoReturn
from zoneinfo import ZoneInfo

import websocket  # type: ignore[import-not-found]

BASE_URL = os.environ.get("HA_URL", "http://127.0.0.1:8123")
WS_URL = BASE_URL.replace("http://", "ws://", 1).replace("https://", "wss://", 1) + "/api/websocket"
CLIENT_ID = f"{BASE_URL}/"
CONFIG_DIR = Path(os.environ.get("HA_CONFIG", ".ha-config"))
CONTAINER = os.environ.get("HA_CONTAINER", "household-maintenance-ci")
STORE_FILE = CONFIG_DIR / ".storage" / "household_maintenance.tasks"
DOMAIN = "household_maintenance"
PANEL_PATH = "household-maintenance"
SIDEBAR_TITLE = "Tâches maison"
SIDEBAR_ICON = "mdi:hammer"
STORAGE_VERSION = 8
REPO_ROOT = Path(__file__).resolve().parents[1]
MANIFEST_VERSION = json.loads(
    (REPO_ROOT / "custom_components" / DOMAIN / "manifest.json").read_text(encoding="utf-8")
)["version"]
TEST_CATALOG = REPO_ROOT / "tests" / "fixtures" / "catalog"
CI_CATALOG_DIR = CONFIG_DIR / "custom_components" / DOMAIN / "catalog"
TEST_CATALOG_IDS = [
    "kitchen-hood-filter",
    "smoke-detector-test",
    "shower-seal-check",
    "washing-machine-filter",
    "light-bulb-dusting",
    "pet-water-bowl",
    "air-purifier-filter",
    "green-bin",
]
EVENT_UPDATED = f"{DOMAIN}_updated"
SENSOR_ENTITY = f"sensor.{DOMAIN}_due"
SENSOR_TASK_FIELDS = ("id", "title", "status", "due_at", "area_id", "estimated_minutes", "concrete_risk")
STATE_ENTITY = "input_boolean.hm_ci_wake"
POWER_ENTITY = "input_number.hm_ci_power"
CI_TRIGGER_EVENT = f"{DOMAIN}_ci_trigger"
CI_COMPLETE_EVENT = f"{DOMAIN}_ci_complete"
CI_AUTOMATION_IDS = ("household_maintenance_ci_trigger", "household_maintenance_ci_complete")
CI_TRIGGER_AUTOMATION_ID = "household_maintenance_ci_trigger"
CI_COMPLETE_AUTOMATION_ID = "household_maintenance_ci_complete"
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
CI_HELPERS = f"""
input_boolean:
  hm_ci_wake:
    name: CI trigger entity
input_number:
  hm_ci_power:
    name: CI simulated power
    min: 0
    max: 1000
    step: 1
    unit_of_measurement: W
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


# A non-empty store as written by the version 2 integration (1.0.x), loaded
# to prove the v2 -> v8 migration.
V2_STORE = {
    "version": 2,
    "minor_version": 1,
    "key": f"{DOMAIN}.tasks",
    "data": {
        "tasks": [
            {
                "id": "v2-boiler-service",
                "title": "Service the boiler",
                "description": None,
                "area_id": None,
                "recurrence": {"type": "interval", "days": 365},
                "due_at": "2030-09-01T09:00:00+00:00",
                "advance_notice_days": 30,
                "estimated_minutes": 60,
                "effort": "high",
                "assignees": [],
                "concrete_risk": True,
                "history": [{"completed_at": "2029-09-01T09:00:00+00:00", "actual_minutes": 55, "user_id": None}],
                "done_at": None,
                "created_at": "2029-01-01T00:00:00+00:00",
                "updated_at": "2029-09-01T09:00:00+00:00",
            }
        ]
    },
}

# A non-empty store as written by the version 3 integration (with catalog
# links and declared history), loaded last to prove the v3 -> v8 migration.
V3_STORE = {
    "version": 3,
    "minor_version": 1,
    "key": f"{DOMAIN}.tasks",
    "data": {
        "tasks": [
            {
                "id": "v3-gutters",
                "title": "Check the gutters",
                "description": None,
                "area_id": None,
                "recurrence": {"type": "interval", "days": 30},
                "due_at": "2030-09-01T09:00:00+00:00",
                "advance_notice_days": 7,
                "estimated_minutes": 20,
                "effort": "medium",
                "assignees": [],
                "concrete_risk": False,
                "template_id": None,
                "template_revision_seen": None,
                "history": [{"completed_at": "2029-09-01T09:00:00+00:00", "actual_minutes": 20, "user_id": None, "declared": True}],
                "done_at": None,
                "created_at": "2029-01-01T00:00:00+00:00",
                "updated_at": "2029-09-01T09:00:00+00:00",
            }
        ]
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


def _get_http(path: str, token: str | None = None) -> tuple[int | None, str]:
    """Return ``(status, body)``; ``status`` is None when no HTTP response came back.

    An HTTP error (such as the 404 of ``/api/onboarding`` once onboarding is
    complete) is a valid response from a running server, not a connection
    failure.
    """
    headers = {}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    request = urllib.request.Request(f"{BASE_URL}{path}", headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=5) as response:
            return response.status, response.read().decode(errors="replace")
    except urllib.error.HTTPError as exc:
        return exc.code, ""
    except (OSError, urllib.error.URLError, TimeoutError):
        return None, ""


def wait_for_home_assistant(token: str | None = None) -> None:
    """Wait for HTTP, then (when a token exists) for the authenticated API.

    ``/api/onboarding`` answers 200 while onboarding is active but the view is
    no longer registered once every step is done, so a 404 still proves the
    HTTP server is up. The authenticated ``/api/`` call then proves the API is
    fully ready after a restart.
    """
    deadline = time.monotonic() + 300
    last = "no response"
    while time.monotonic() < deadline:
        status, _ = _get_http("/api/onboarding")
        if status is not None:
            last = f"/api/onboarding HTTP {status}"
            if token is None:
                print("Home Assistant HTTP server is ready.")
                return
            api_status, body = _get_http("/api/", token)
            if api_status == 200 and "API running." in body:
                print("Home Assistant API is ready.")
                return
            last = f"{last}; /api/ HTTP {api_status} ({body[:80]!r})"
        time.sleep(2)
    fail(f"Home Assistant did not become ready within five minutes (last status: {last})")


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
    # Finish the remaining onboarding steps too. Until every step is done,
    # IndexView redirects "/" to /onboarding.html and the app index (which is
    # where add_extra_js_url URLs are rendered) is not reachable.
    request_json(
        "/api/onboarding/integration",
        {"client_id": CLIENT_ID, "redirect_uri": CLIENT_ID},
        token,
    )
    request_json("/api/onboarding/analytics", {}, token)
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
                # Buffer events that arrive while we wait for the result so
                # wait_for_event can consume them afterwards instead of losing
                # them to the result message.
                self.events.append(message)
                continue
            if message.get("id") != request_id:
                continue
            if not message.get("success"):
                if allow_error:
                    return {"_error": message.get("error", {})}
                fail(f"WebSocket command {command['type']} failed: {message}")
            return message.get("result", {})

    def subscribe(self, event_type: str = EVENT_UPDATED) -> None:
        """Subscribe to an event and block until the subscription is confirmed.

        ``call`` only returns once the ``subscribe_events`` result arrives,
        and Home Assistant registers the listener before sending that result,
        so no mutation performed afterwards can outrun this subscription.
        """
        self.call({"type": "subscribe_events", "event_type": event_type})

    def wait_for_event(self, event_type: str = EVENT_UPDATED, timeout: float = 20) -> dict[str, Any]:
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
                    continue
                if message.get("type") == "event":
                    self.events.append(message)
        finally:
            self._socket.settimeout(20)
        received = [
            (event.get("event", {}).get("event_type"), event.get("event", {}).get("data"))
            for event in self.events
        ]
        fail(f"Did not receive {event_type} after mutation; received {received or 'no events'}")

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




def assert_versioned_frontend(token: str, ws: HomeAssistantWebSocket) -> None:
    """Both frontend URLs must carry ?v=<manifest version> to bust caches."""
    panel_url = f"/household_maintenance/panel.js?v={MANIFEST_VERSION}"
    card_url = f"/household_maintenance/household-maintenance-card.js?v={MANIFEST_VERSION}"
    panels = ws.call({"type": "get_panels"})
    panel = panels.get(PANEL_PATH)
    if not panel:
        fail(f"Panel {PANEL_PATH} is not registered: {panels}")
    custom = (panel.get("config") or {}).get("_panel_custom") or {}
    if custom.get("module_url") != panel_url:
        fail(f"Panel module URL is not versioned: {custom.get('module_url')!r} != {panel_url!r}")
    index = get_text("/", token)
    if card_url not in index:
        on_onboarding = "onboarding" in index.lower()
        fail(
            f"The extra JS URL served to the frontend is not versioned: {card_url!r} "
            f"missing from index (onboarding page: {on_onboarding})"
        )
    # The query string must not break the static file serving.
    get_text(panel_url, token)
    get_text(card_url, token)
    print(f"Panel and card URLs carry the manifest version (v={MANIFEST_VERSION}).")


def seed_v1_store() -> None:
    """Write a non-empty version 1 store and the CI automations before Home Assistant starts."""
    STORE_FILE.parent.mkdir(parents=True, exist_ok=True)
    STORE_FILE.write_text(json.dumps(V1_STORE, indent=2) + "\n", encoding="utf-8")
    print(f"Seeded a version 1 store with {len(V1_STORE['data']['tasks'])} tasks.")
    configuration = CONFIGURATION_FILE.read_text(encoding="utf-8") if CONFIGURATION_FILE.is_file() else "default_config:\n"
    if "hm_ci_wake" not in configuration:
        configuration = configuration.rstrip("\n") + "\n" + CI_HELPERS
    if not re.search(r"(?m)^automation:", configuration):
        configuration = configuration.rstrip("\n") + "\nautomation: !include automations.yaml\n"
    CONFIGURATION_FILE.write_text(configuration, encoding="utf-8")
    AUTOMATIONS_FILE.write_text(CI_AUTOMATIONS, encoding="utf-8")
    print("Seeded two event-driven automations that call the household_maintenance actions.")
    if not CI_CATALOG_DIR.parent.is_dir():
        fail(f"Copy the integration to {CI_CATALOG_DIR.parent} before seeding")
    if CI_CATALOG_DIR.resolve().is_relative_to((REPO_ROOT / "custom_components").resolve()):
        fail("Refusing to write the test catalog into the repository's integration directory")
    shutil.rmtree(CI_CATALOG_DIR, ignore_errors=True)
    shutil.copytree(TEST_CATALOG, CI_CATALOG_DIR)
    print(f"Copied the {len(TEST_CATALOG_IDS)}-template test catalog into the CI copy of the integration.")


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
        if task.get("tags") != []:
            fail(f"Migrated task lacks the v8 empty tags list: {task}")
    if smoke.get("recurrence") != {"type": "interval", "days": 180} or smoke.get("concrete_risk") is not True:
        fail(f"Critical v1 task was not migrated to an at-risk interval task: {smoke}")
    if smoke.get("history") != [
        {"kind": "completed", "completed_at": "2029-09-01T09:00:00+00:00", "actual_minutes": None, "user_id": None, "member_id": None, "declared": False}
    ]:
        fail(f"v1 completed_at was not migrated to history: {smoke}")
    for task in (smoke, dust):
        if task.get("template_id") is not None or task.get("template_revision_seen") is not None:
            fail(f"Migrated task lacks v3 catalog defaults: {task}")
        if task.get("frequency_proposal") is not None:
            fail(f"Migrated task should have no frequency proposal: {task}")
    if dust.get("recurrence") != {"type": "interval", "days": 30} or dust.get("concrete_risk") is not False or dust.get("history") != []:
        fail(f"Low-priority v1 task was not migrated correctly: {dust}")
    stored = read_store_file()
    if stored.get("version") != STORAGE_VERSION:
        fail(f"Store file was not rewritten as version {STORAGE_VERSION}: version={stored.get('version')}")
    stored_tasks = stored.get("data", {}).get("tasks", [])
    if any("priority" in task for task in stored_tasks):
        fail("Store file still contains priority after migration")
    if any("template_id" not in task for task in stored_tasks):
        fail("Store file lacks template_id after migration")
    if any(task.get("tags") != [] for task in stored_tasks):
        fail("Store file lacks the empty tags list after migration")
    print(f"Version 1 store was migrated to version {STORAGE_VERSION} on load.")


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
    admin.expect_error(
        {
            "type": f"{DOMAIN}/create",
            "title": "Invalid trigger",
            "recurrence": {"type": "triggered"},
            "trigger": {"type": "state", "entity_id": "input_boolean.no_such_entity", "to": "on"},
        },
        "invalid_task",
    )

    once = admin.call({"type": f"{DOMAIN}/create", "title": "Fix wardrobe hinge", "recurrence": {"type": "once"}})
    if once.get("status") != "unscheduled":
        fail(f"New one-off task without due date is not unscheduled: {once}")

    admin.expect_error({"type": f"{DOMAIN}/create", "title": "Invalid", "recurrence": {"type": "weekly", "weekdays": []}}, "invalid_task")
    admin.expect_error({"type": f"{DOMAIN}/create", "title": "Invalid", "recurrence": {"type": "weekly", "weekdays": [0], "every_weeks": 5}}, "invalid_task")
    admin.expect_error({"type": f"{DOMAIN}/create", "title": "Invalid", "recurrence": {"type": "weekly", "weekdays": [0], "time": "25:00"}}, "invalid_task")
    weekly = admin.call(
        {"type": f"{DOMAIN}/create", "title": "Take out the green bin", "recurrence": {"type": "weekly", "weekdays": [0, 3], "time": "18:00"}}
    )
    if weekly.get("recurrence") != {"type": "weekly", "weekdays": [0, 3], "every_weeks": 1, "time": "18:00"}:
        fail(f"Weekly create did not keep the recurrence: {weekly}")
    if not weekly.get("due_at") or not isinstance(weekly.get("anchor"), str):
        fail(f"Weekly create did not compute a due date and an anchor: {weekly}")
    print("Administrator create/update/trigger, weekly create and v2 validation succeeded.")
    return {"interval": interval["id"], "triggered": triggered["id"], "once": once["id"], "weekly": weekly["id"]}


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

        weekly_before = by_id(list_tasks(member), ids["weekly"])
        weekly = member.call({"type": f"{DOMAIN}/complete", "task_id": ids["weekly"]})
        if parse_time(weekly.get("due_at")) <= parse_time(weekly_before.get("due_at")):
            fail(f"Weekly completion did not advance the due date: {weekly_before} -> {weekly}")
        if weekly.get("recurrence") != {"type": "weekly", "weekdays": [0, 3], "every_weeks": 1, "time": "18:00"}:
            fail(f"Weekly completion changed the recurrence: {weekly}")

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
        member.expect_error(
            {
                "type": f"{DOMAIN}/update",
                "task_id": ids["triggered"],
                "changes": {"trigger": {"type": "state", "entity_id": STATE_ENTITY, "to": "on"}},
            },
            "unauthorized",
        )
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
    count = sum(1 for task in tasks if task.get("status") in ("overdue", "due_today", "due"))
    top = [
        {field: task.get(field) for field in SENSOR_TASK_FIELDS}
        for task in tasks
        if task.get("status") in ("overdue", "due_today", "due", "upcoming")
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


def wait_for_core_running(ws: HomeAssistantWebSocket) -> None:
    """Wait until Home Assistant reports the running core state.

    Home Assistant answers the WebSocket API and exposes the ``automation.*``
    entities while it is still starting, but automations only attach their
    triggers once the core reaches ``CoreState.running`` (the
    ``homeassistant_started`` event). An event fired during startup is therefore
    silently ignored, so block until ``get_config`` reports ``state: RUNNING``
    before firing any CI event.
    """
    deadline = time.monotonic() + 120
    last = "unknown"
    while time.monotonic() < deadline:
        state = ws.call({"type": "get_config"}).get("state")
        last = state
        if state == "RUNNING":
            print("Home Assistant core state: RUNNING")
            return
        time.sleep(1)
    fail(f"Home Assistant did not reach the running state within 120 s (last state: {last})")


def wait_for_ci_automations(ws: HomeAssistantWebSocket) -> None:
    """Wait for the seeded CI automations to be loaded and enabled.

    Home Assistant can answer the HTTP API and the WebSocket before the
    automations are set up, especially on a freshly started or restarted
    container, so a CI event fired too early is silently dropped. Wait for the
    ``automation.*`` entities to exist and be ``on`` before firing their events.
    """
    deadline = time.monotonic() + 60
    states: dict[str, str] = {}
    while time.monotonic() < deadline:
        registry = ws.call({"type": "config/entity_registry/list"})
        entity_ids = [
            entry["entity_id"]
            for entry in registry
            if entry.get("platform") == "automation" and entry.get("unique_id") in CI_AUTOMATION_IDS
        ]
        states = {state["entity_id"]: state.get("state") for state in ws.call({"type": "get_states"})}
        if len(entity_ids) == 2 and all(states.get(entity_id) == "on" for entity_id in entity_ids):
            print(f"CI automations loaded: {', '.join(sorted(entity_ids))}")
            return
        time.sleep(1)
    fail(f"CI automations not loaded: states = {states}")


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


CI_TRIGGER_AUTOMATION_ENTITY = "automation.ci_trigger_a_household_task"


def diagnose_missing_trigger_event(admin: HomeAssistantWebSocket, task_id: str, before: list[dict[str, Any]]) -> None:
    """Print the automation trace and store state to explain a dropped trigger event.

    Called only when the ``trigger`` assertion after ``fire_event(CI_TRIGGER_EVENT)``
    fails, before the run fails, so the next CI failure answers why the automation
    did not wake the task. It performs no wait and no retry, and never runs on the
    success path.
    """
    print(f"=== Diagnosing the missing {EVENT_UPDATED} (trigger) event for {task_id} ===")
    traces = admin.call(
        {"type": "trace/list", "domain": "automation", "item_id": CI_TRIGGER_AUTOMATION_ID},
        allow_error=True,
    )
    print(f"trace/list:\n{json.dumps(traces, indent=2, default=str)}")
    if isinstance(traces, list) and traces:
        run_id = traces[-1].get("run_id")
        trace = admin.call(
            {
                "type": "trace/get",
                "domain": "automation",
                "item_id": CI_TRIGGER_AUTOMATION_ID,
                "run_id": run_id,
            },
            allow_error=True,
        )
        print(f"trace/get {run_id}:\n{json.dumps(trace, indent=2, default=str)}")
    else:
        print(f"trace/list has no trace for {CI_TRIGGER_AUTOMATION_ENTITY}.")
    after = list_tasks(admin, status="all")
    print(
        f"list before fire_event for {task_id}:\n"
        f"{json.dumps([task for task in before if task.get('id') == task_id], indent=2, default=str)}"
    )
    print(
        f"list after failure for {task_id}:\n"
        f"{json.dumps([task for task in after if task.get('id') == task_id], indent=2, default=str)}"
    )


def fire_ci_trigger_event_and_assert(admin: HomeAssistantWebSocket, task_id: str) -> None:
    """Fire the CI trigger event and assert the resulting event, diagnosing on failure."""
    before = list_tasks(admin)
    admin.call({"type": "fire_event", "event_type": CI_TRIGGER_EVENT, "event_data": {"task_id": task_id}})
    try:
        assert_event(admin, "trigger", task_id)
    except AssertionError:
        diagnose_missing_trigger_event(admin, task_id, before)
        raise


def exercise_actions_and_sensor(token: str, member_token: str, member_id: str) -> str:
    """Check the trigger/complete actions and the due sensor; return the laundry task id."""
    admin = HomeAssistantWebSocket(token)
    member = HomeAssistantWebSocket(member_token)
    try:
        admin.subscribe()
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
        wait_for_core_running(admin)
        wait_for_ci_automations(admin)
        fire_ci_trigger_event_and_assert(admin, laundry_id)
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
        wait_for_ci_automations(admin)
        fire_ci_trigger_event_and_assert(admin, laundry_id)
        wait_for_ci_automations(admin)
        admin.call({"type": "fire_event", "event_type": CI_COMPLETE_EVENT, "event_data": {"task_id": laundry_id}})
        assert_event(admin, "complete", laundry_id)
        done = wait_for_task(admin, laundry_id, lambda task: len(task.get("history", [])) == 2, "a second history entry")
        if done.get("status") != "dormant" or done["history"][-1] != {
            "kind": "completed",
            "completed_at": done["history"][-1].get("completed_at"),
            "actual_minutes": None,
            "user_id": None,
            "member_id": None,
            "declared": False,
        }:
            fail(f"Automation completion should record a null user: {done}")
        wait_for_sensor(admin, "an automation completion", lambda state: int(state["state"]) == base_count)
        print("Complete action records the member, or null for an automation; the due sensor follows every change.")
        return laundry_id
    finally:
        member.close()
        admin.close()


def parse_time(value: Any) -> datetime:
    if not isinstance(value, str):
        fail(f"Expected an ISO 8601 date, got {value!r}")
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def assert_catalog(ws: HomeAssistantWebSocket, who: str) -> None:
    """Both languages, retired flag, no sources: same result for every user."""
    english = ws.call({"type": f"{DOMAIN}/catalog", "language": "en-GB"})
    french = ws.call({"type": f"{DOMAIN}/catalog", "language": "fr-FR"})
    german = ws.call({"type": f"{DOMAIN}/catalog", "language": "de"})
    if english.get("language") != "en" or french.get("language") != "fr" or german.get("language") != "en":
        fail(f"Catalog language resolution is wrong for {who}: {english.get('language')} {french.get('language')} {german.get('language')}")
    for result in (english, french):
        templates = result.get("templates", [])
        if [template.get("id") for template in templates] != TEST_CATALOG_IDS:
            fail(f"Catalog for {who} does not list every test template in order: {templates}")
        for template in templates:
            if "sources" in template:
                fail(f"Catalog exposes sources to {who}: {template}")
            if not isinstance(template.get("active"), list) or "recommendations" not in template:
                fail(f"Catalog template is missing active or recommendations for {who}: {template}")
        retired = {template["id"]: template.get("retired") for template in templates}
        if retired.get("light-bulb-dusting") is not True or retired.get("kitchen-hood-filter") is not False:
            fail(f"Catalog for {who} does not carry the retired flag: {retired}")
    titles = (english["templates"][0]["defaults"]["title"], french["templates"][0]["defaults"]["title"])
    if titles != ("Clean the cooker hood filter", "Nettoyer le filtre de la hotte"):
        fail(f"Catalog titles are not localised for {who}: {titles}")


def exercise_catalog(admin: HomeAssistantWebSocket, member_token: str, area_id: str) -> dict[str, str]:
    """Check the catalog and template activation; return the activated task ids by role."""
    assert_catalog(admin, "the administrator")
    member = HomeAssistantWebSocket(member_token)
    try:
        assert_catalog(member, "the non-admin member")
        member.expect_error(
            {"type": f"{DOMAIN}/activate", "items": [{"template_id": "kitchen-hood-filter"}]}, "unauthorized"
        )
        member.expect_error({"type": f"{DOMAIN}/frequency_proposal", "task_id": "v1-dust-shelves", "accept": True}, "unauthorized")
    finally:
        member.close()

    before = len(list_tasks(admin, status="all")) + len(list_tasks(admin, status="done"))
    future = (datetime.now(UTC) + timedelta(days=2)).isoformat()
    valid = {"template_id": "kitchen-hood-filter"}
    for items, code in (
        ([valid, {"template_id": "light-bulb-dusting"}], "invalid_task"),
        ([valid, {"template_id": "green-bin"}], "invalid_task"),
        ([valid, {"template_id": "no-such-template"}], "invalid_task"),
        ([valid, {"template_id": "kitchen-hood-filter", "last_done_at": future}], "invalid_task"),
        ([valid, {"template_id": "kitchen-hood-filter", "area_id": "no-such-area"}], "invalid_task"),
        ([valid, {"template_id": "kitchen-hood-filter", "effort": "high"}], "invalid_format"),
        ([], "invalid_format"),
        ([valid] * 51, "invalid_format"),
    ):
        admin.expect_error({"type": f"{DOMAIN}/activate", "items": items}, code)
    after = len(list_tasks(admin, status="all")) + len(list_tasks(admin, status="done"))
    if after != before:
        fail(f"A refused activation batch still created tasks: {before} -> {after}")
    print("Activation is refused for non-admin users and a batch with one invalid item creates nothing.")

    last_done = (datetime.now(UTC) - timedelta(days=10)).replace(microsecond=0)
    admin.events.clear()
    result = admin.call(
        {
            "type": f"{DOMAIN}/activate",
            "language": "fr",
            "items": [
                {"template_id": "kitchen-hood-filter", "area_id": area_id},
                {"template_id": "kitchen-hood-filter", "last_done_at": last_done.isoformat(), "title": "Hotte du garage"},
                {"template_id": "smoke-detector-test"},
                {"template_id": "shower-seal-check"},
                {"template_id": "washing-machine-filter"},
            ],
        }
    )
    tasks = result.get("tasks", [])
    if len(tasks) != 5:
        fail(f"Grouped activation did not return five tasks: {result}")
    hood, hood_declared, smoke, once, triggered = tasks
    for task, template_id in zip(tasks, ["kitchen-hood-filter", "kitchen-hood-filter", "smoke-detector-test", "shower-seal-check", "washing-machine-filter"]):
        if task.get("template_id") != template_id or not isinstance(task.get("template_revision_seen"), int):
            fail(f"Activated task does not keep its template link: {task}")
        if task.get("frequency_proposal") is not None:
            fail(f"A freshly activated task should have no frequency proposal: {task}")
    if hood.get("title") != "Nettoyer le filtre de la hotte" or hood.get("area_id") != area_id:
        fail(f"Activation did not use the French template defaults and the area: {hood}")
    if hood.get("template_revision_seen") != 2:
        fail(f"template_revision_seen is not the current template revision: {hood}")
    created = parse_time(hood.get("created_at"))
    if parse_time(hood.get("due_at")) != created + timedelta(days=45):
        fail(f"Default due date is not now + days: {hood}")
    if parse_time(hood_declared.get("due_at")) != last_done + timedelta(days=45) or hood_declared.get("title") != "Hotte du garage":
        fail(f"Default due date is not last_done_at + days: {hood_declared}")
    if hood_declared.get("history") != [
        {"kind": "completed", "completed_at": hood_declared["history"][0].get("completed_at"), "actual_minutes": None, "user_id": None, "member_id": None, "declared": True}
    ] or parse_time(hood_declared["history"][0]["completed_at"]) != last_done:
        fail(f"last_done_at was not recorded as a declared history entry: {hood_declared}")
    if parse_time(hood_declared.get("last_completed_at")) != last_done:
        fail(f"last_completed_at ignores the declared entry: {hood_declared}")
    if parse_time(smoke.get("due_at")) != parse_time(smoke.get("created_at")) or smoke.get("status") != "due_today":
        fail(f"A concrete-risk template is not due now: {smoke}")
    if once.get("due_at") is not None or once.get("status") != "unscheduled":
        fail(f"A once template should have no default due date: {once}")
    if triggered.get("due_at") is not None or triggered.get("status") != "dormant":
        fail(f"A triggered template should be dormant: {triggered}")

    event = admin.wait_for_event().get("event", {}).get("data", {})
    if event != {"action": "activate", "task_ids": [task["id"] for task in tasks]}:
        fail(f"Activation did not fire one activate event with every task id: {event}")
    list_tasks(admin)
    if any(item.get("event", {}).get("data", {}).get("action") == "activate" for item in admin.events):
        fail(f"Activation fired more than one update event: {admin.events}")
    print("Grouped activation created five linked tasks with the default due dates and a single update event.")

    green = admin.call(
        {"type": f"{DOMAIN}/activate", "items": [{"template_id": "green-bin", "recurrence": {"weekdays": [1], "time": "07:30"}}]}
    )
    green_task = green["tasks"][0]
    if green_task.get("recurrence") != {"type": "weekly", "weekdays": [1], "every_weeks": 1, "time": "07:30"}:
        fail(f"Weekly activation did not merge the template recurrence with the item: {green_task}")
    if not green_task.get("due_at") or not isinstance(green_task.get("anchor"), str):
        fail(f"Weekly activation did not compute a due date and an anchor: {green_task}")
    print("Weekly template activation requires weekdays and computes the next occurrence.")

    active = {
        template["id"]: template["active"]
        for template in admin.call({"type": f"{DOMAIN}/catalog", "language": "en"})["templates"]
    }
    expected_hood = sorted([(hood["id"], area_id), (hood_declared["id"], None)], key=str)
    if sorted(((item["task_id"], item["area_id"]) for item in active["kitchen-hood-filter"]), key=str) != expected_hood:
        fail(f"Catalog active links do not list both hood tasks: {active}")
    if active["light-bulb-dusting"] != [] or len(active["smoke-detector-test"]) != 1:
        fail(f"Catalog active links are wrong: {active}")

    declared_at = (datetime.now(UTC) - timedelta(days=5)).replace(microsecond=0)
    updated = admin.call(
        {"type": f"{DOMAIN}/update", "task_id": hood["id"], "changes": {"last_done_at": declared_at.isoformat()}}
    )
    if parse_time(updated.get("due_at")) != declared_at + timedelta(days=45) or not updated.get("history", [{}])[-1].get("declared"):
        fail(f"update last_done_at did not add a declared entry and recompute due_at: {updated}")
    admin.expect_error(
        {"type": f"{DOMAIN}/update", "task_id": hood["id"], "changes": {"last_done_at": future}}, "invalid_task"
    )
    admin.expect_error({"type": f"{DOMAIN}/frequency_proposal", "task_id": hood["id"], "accept": True}, "invalid_task")
    admin.expect_error({"type": f"{DOMAIN}/frequency_proposal", "task_id": "no-such-task", "accept": False}, "not_found")
    print("update last_done_at records a declared entry and recomputes the due date; future dates are refused.")
    return {"hood": hood["id"], "hood_declared": hood_declared["id"], "smoke": smoke["id"]}


def write_store_in_container(payload: dict[str, Any]) -> None:
    """Replace the task store file through the container (its files belong to root)."""
    subprocess.run(
        ["docker", "exec", "-i", CONTAINER, "sh", "-c", f"cat > /config/.storage/{STORE_FILE.name}"],
        input=json.dumps(payload, indent=2) + "\n",
        text=True,
        check=True,
    )


def assert_v2_migration(token: str) -> None:
    """Load a version 2 store after a restart and check the v2 -> v8 migration."""
    write_store_in_container(V2_STORE)
    subprocess.run(["docker", "restart", CONTAINER], check=True, stdout=subprocess.DEVNULL)
    wait_for_home_assistant(token)
    ws = HomeAssistantWebSocket(token)
    try:
        wait_for_integration(ws)
        tasks = list_tasks(ws)
        if [task.get("id") for task in tasks] != ["v2-boiler-service"]:
            fail(f"The seeded version 2 store was not loaded: {tasks}")
        boiler = tasks[0]
        if boiler.get("template_id") is not None or boiler.get("template_revision_seen") is not None:
            fail(f"v2 task lacks v3 catalog defaults: {boiler}")
        if boiler.get("history") != [
            {"kind": "completed", "completed_at": "2029-09-01T09:00:00+00:00", "actual_minutes": 55, "user_id": None, "member_id": None, "declared": False}
        ]:
            fail(f"v2 history entries were not migrated with declared false: {boiler}")
        if boiler.get("recurrence") != {"type": "interval", "days": 365} or boiler.get("concrete_risk") is not True:
            fail(f"v2 task fields changed during migration: {boiler}")
        if boiler.get("tags") != []:
            fail(f"v2 task lacks the v8 empty tags list: {boiler}")
        stored = read_store_file()
        if stored.get("version") != STORAGE_VERSION:
            fail(f"Store file was not rewritten as version {STORAGE_VERSION}: version={stored.get('version')}")
        if stored.get("data", {}).get("tasks", [{}])[0].get("history", [{}])[0].get("declared") is not False:
            fail(f"Stored v3 history lacks declared: {stored}")
        if stored.get("data", {}).get("tasks", [{}])[0].get("tags") != []:
            fail(f"Stored v2 task lacks the v8 empty tags list: {stored}")
        if len(ws.call({"type": f"{DOMAIN}/catalog"}).get("templates", [])) != len(TEST_CATALOG_IDS):
            fail("Catalog is not loaded after the v2 -> v8 restart")
    finally:
        ws.close()
    print(f"Version 2 store was migrated to version {STORAGE_VERSION} on load.")


def assert_v3_migration(token: str) -> None:
    """Load a version 3 store after a restart and check the v3 -> v8 migration."""
    write_store_in_container(V3_STORE)
    subprocess.run(["docker", "restart", CONTAINER], check=True, stdout=subprocess.DEVNULL)
    wait_for_home_assistant(token)
    ws = HomeAssistantWebSocket(token)
    try:
        wait_for_integration(ws)
        tasks = list_tasks(ws)
        if [task.get("id") for task in tasks] != ["v3-gutters"]:
            fail(f"The seeded version 3 store was not loaded: {tasks}")
        gutters = tasks[0]
        if gutters.get("recurrence") != {"type": "interval", "days": 30} or gutters.get("anchor") is not None:
            fail(f"v3 task fields changed during the v3 -> v8 migration: {gutters}")
        if gutters.get("tags") != []:
            fail(f"v3 task lacks the v8 empty tags list: {gutters}")
        if gutters.get("history") != [
            {"kind": "completed", "completed_at": "2029-09-01T09:00:00+00:00", "actual_minutes": 20, "user_id": None, "member_id": None, "declared": True}
        ]:
            fail(f"v3 declared history changed during the v3 -> v8 migration: {gutters}")
        stored = read_store_file()
        if stored.get("version") != STORAGE_VERSION:
            fail(f"Store file was not rewritten as version {STORAGE_VERSION}: version={stored.get('version')}")
        if "anchor" in stored.get("data", {}).get("tasks", [{}])[0]:
            fail(f"v3 -> v4 migration must not add an anchor to a non-weekly task: {stored}")
        if stored.get("data", {}).get("tasks", [{}])[0].get("tags") != []:
            fail(f"Stored v3 task lacks the v8 empty tags list: {stored}")
    finally:
        ws.close()
    print(f"Version 3 store was migrated to version {STORAGE_VERSION} on load.")


def wait_for_panel(ws: HomeAssistantWebSocket, title: str, icon: str, timeout: float = 15) -> None:
    """Wait until the sidebar panel reflects the given title and icon."""
    deadline = time.monotonic() + timeout
    panels: dict[str, Any] = {}
    while time.monotonic() < deadline:
        panels = ws.call({"type": "get_panels"})
        panel = panels.get(PANEL_PATH)
        if panel and panel.get("title") == title and panel.get("icon") == icon:
            return
        time.sleep(0.5)
    fail(f"Sidebar panel {PANEL_PATH} did not update to title={title!r} icon={icon!r}: {panels}")


def exercise_sidebar_options(token: str, admin: HomeAssistantWebSocket) -> None:
    """Customise the sidebar name and icon through the options flow."""
    entries = request_json("/api/config/config_entries/entry", None, token)
    entry_id = next((entry.get("entry_id") for entry in entries if entry.get("domain") == DOMAIN), None)
    if not isinstance(entry_id, str):
        fail(f"Could not find the {DOMAIN} config entry: {entries}")

    flow = request_json(
        "/api/config/config_entries/options/flow",
        {"handler": entry_id, "show_advanced_options": False},
        token,
    )
    if flow.get("type") != "form":
        fail(f"Options flow did not open a form: {flow}")
    flow_id = flow.get("flow_id")
    if not isinstance(flow_id, str):
        fail(f"Options flow did not return a flow id: {flow}")

    rejected = request_json(
        f"/api/config/config_entries/options/flow/{flow_id}",
        {"sidebar_title": "   ", "sidebar_icon": SIDEBAR_ICON},
        token,
    )
    if rejected.get("type") != "form" or rejected.get("errors", {}).get("sidebar_title") != "invalid_title":
        fail(f"An empty sidebar title was not refused with a translated error: {rejected}")

    submitted = request_json(
        f"/api/config/config_entries/options/flow/{flow_id}",
        {"sidebar_title": SIDEBAR_TITLE, "sidebar_icon": SIDEBAR_ICON},
        token,
    )
    if submitted.get("type") != "create_entry":
        fail(f"Options flow did not save the sidebar options: {submitted}")

    wait_for_panel(admin, SIDEBAR_TITLE, SIDEBAR_ICON)
    print("Sidebar name and icon are customised from the options flow and applied without a restart.")


def call_service(ws: HomeAssistantWebSocket, domain: str, service: str, data: dict[str, Any]) -> dict[str, Any]:
    return ws.call({"type": "call_service", "domain": domain, "service": service, "service_data": data})


def set_wake(ws: HomeAssistantWebSocket, on: bool) -> None:
    call_service(ws, "input_boolean", "turn_on" if on else "turn_off", {"entity_id": STATE_ENTITY})


def set_power(ws: HomeAssistantWebSocket, value: float) -> None:
    call_service(ws, "input_number", "set_value", {"entity_id": POWER_ENTITY, "value": value})


def wait_for_trigger_phase(
    ws: HomeAssistantWebSocket, task_id: str, phase: str, description: str, timeout: float = 15
) -> dict[str, Any]:
    return wait_for_task(
        ws,
        task_id,
        lambda task: (task.get("trigger_state") or {}).get("phase") == phase,
        description,
        timeout,
    )


def exercise_trigger_runtime(token: str, member_token: str) -> dict[str, str]:
    """Drive the state and cycle_end triggers through their real entities."""
    admin = HomeAssistantWebSocket(token)
    member = HomeAssistantWebSocket(member_token)
    try:
        set_wake(admin, False)
        set_power(admin, 0)
        time.sleep(1)

        state_task = admin.call(
            {
                "type": f"{DOMAIN}/create",
                "title": "CI state trigger",
                "recurrence": {"type": "triggered"},
                "trigger": {"type": "state", "entity_id": STATE_ENTITY, "to": "on"},
            }
        )
        set_wake(admin, True)
        wait_for_task(admin, state_task["id"], lambda task: task.get("status") == "due_today", "state trigger")
        print("A state trigger wakes its task when the linked input_boolean turns on.")

        # An entity already in the target state at subscription time is only a baseline.
        already = admin.call(
            {
                "type": f"{DOMAIN}/create",
                "title": "CI already-on state trigger",
                "recurrence": {"type": "triggered"},
                "trigger": {"type": "state", "entity_id": STATE_ENTITY, "to": "on"},
            }
        )
        time.sleep(1)
        if by_id(list_tasks(admin), already["id"]).get("status") != "dormant":
            fail("A state trigger fired on subscription instead of waiting for a transition")
        set_wake(admin, False)
        time.sleep(0.5)
        set_wake(admin, True)
        wait_for_task(admin, already["id"], lambda task: task.get("status") == "due_today", "state transition")
        print("A state trigger ignores the startup value and fires on the next transition.")

        cycle = admin.call(
            {
                "type": f"{DOMAIN}/create",
                "title": "CI cycle trigger",
                "recurrence": {"type": "triggered"},
                "trigger": {
                    "type": "cycle_end",
                    "entity_id": POWER_ENTITY,
                    "start_above_w": 10,
                    "start_for_min": 0,
                    "end_below_w": 3,
                    "end_for_min": 0,
                },
            }
        )
        set_power(admin, 50)
        wait_for_trigger_phase(admin, cycle["id"], "started", "a cycle start")
        set_power(admin, 1)
        wait_for_task(admin, cycle["id"], lambda task: task.get("status") == "due_today", "a cycle end trigger")
        print("A cycle_end trigger starts above the threshold and fires when the power drops below it.")
        if (cycle["trigger"].get("end_count"), cycle["trigger"].get("max_minutes")) != (1, 0):
            fail(f"cycle_end defaults are wrong: {cycle['trigger']}")

        set_power(admin, 0)
        passes = admin.call(
            {
                "type": f"{DOMAIN}/create",
                "title": "CI two-pass cycle",
                "recurrence": {"type": "triggered"},
                "trigger": {**cycle["trigger"], "end_count": 2, "max_minutes": 60},
            }
        )
        set_power(admin, 50)
        wait_for_trigger_phase(admin, passes["id"], "started", "a two-pass cycle start")
        set_power(admin, 1)
        task = wait_for_task(
            admin,
            passes["id"],
            lambda item: (item.get("trigger_state") or {}).get("end_passes") == 1,
            "the first pass",
        )
        if task.get("status") != "dormant":
            fail(f"A two-pass cycle fired on the first pass: {task}")
        set_power(admin, 50)
        time.sleep(1)
        set_power(admin, 1)
        task = wait_for_task(
            admin, passes["id"], lambda item: item.get("status") == "due_today", "the second pass"
        )
        last = task["trigger_state"].get("last_cycle") or {}
        if (last.get("end_passes"), last.get("reason")) != (2, "end"):
            fail(f"The finished cycle result is not exposed: {task['trigger_state']}")
        admin.call({"type": f"{DOMAIN}/delete", "task_id": passes["id"]})
        print("A cycle_end trigger with end_count 2 fires on the second pass only.")

        persist = admin.call(
            {
                "type": f"{DOMAIN}/create",
                "title": "CI persisted cycle",
                "recurrence": {"type": "triggered"},
                "trigger": {
                    "type": "cycle_end",
                    "entity_id": POWER_ENTITY,
                    "start_above_w": 10,
                    "start_for_min": 0,
                    "end_below_w": 3,
                    "end_for_min": 10,
                },
            }
        )
        set_power(admin, 50)
        wait_for_trigger_phase(admin, persist["id"], "started", "a persisted cycle start")
        print("A cycle is left in its started phase for the restart check.")

        member.expect_error(
            {
                "type": f"{DOMAIN}/update",
                "task_id": cycle["id"],
                "changes": {"trigger": {"type": "state", "entity_id": STATE_ENTITY, "to": "on"}},
            },
            "unauthorized",
        )
        print("A non-admin member cannot set or change a trigger.")
        return {"state": state_task["id"], "already": already["id"], "cycle": cycle["id"], "persist": persist["id"]}
    finally:
        member.close()
        admin.close()


def exercise_household_members(token: str, member_token: str) -> tuple[str, str]:
    """Household members: create, complete with member, undo, postpone, icons."""
    admin = HomeAssistantWebSocket(token)
    member = HomeAssistantWebSocket(member_token)
    try:
        initial = admin.call({"type": f"{DOMAIN}/members"})
        if initial.get("members") != [] or initial.get("last_member_id") is not None:
            fail(f"Members should start empty: {initial}")

        member.expect_error({"type": f"{DOMAIN}/member_create", "name": "Nope"}, "unauthorized")

        alice = admin.call(
            {"type": f"{DOMAIN}/member_create", "name": "Alice", "icon": "mdi:account", "color": "#aabbcc"}
        )
        alice_id = alice.get("id")
        if not isinstance(alice_id, str) or alice.get("archived") is not False or alice.get("name") != "Alice":
            fail(f"Member create failed: {alice}")
        members = admin.call({"type": f"{DOMAIN}/members"})
        if len(members.get("members", [])) != 1 or members.get("last_member_id") is not None:
            fail(f"Members command did not reflect the created member: {members}")

        admin.expect_error({"type": f"{DOMAIN}/member_create", "name": "alice"}, "invalid_task")

        icon_task = admin.call(
            {
                "type": f"{DOMAIN}/create",
                "title": "Member icon task",
                "recurrence": {"type": "interval", "days": 7},
                "due_at": "2030-01-02T09:00:00+00:00",
                "icon": "mdi:pot",
            }
        )
        icon_id = icon_task["id"]
        listed = by_id(list_tasks(admin), icon_id)
        if listed.get("display_icon") != "mdi:pot":
            fail(f"display_icon missing or wrong: {listed}")

        member.expect_error({"type": f"{DOMAIN}/complete", "task_id": icon_id}, "invalid_task")
        member.expect_error(
            {"type": f"{DOMAIN}/complete", "task_id": icon_id, "member_id": "no-such-member"}, "invalid_task"
        )

        done = member.call({"type": f"{DOMAIN}/complete", "task_id": icon_id, "member_id": alice_id})
        undo_token = done.get("undo_token")
        if not isinstance(undo_token, str) or done["history"][-1].get("member_id") != alice_id:
            fail(f"Member completion did not record the member and a token: {done}")
        members = admin.call({"type": f"{DOMAIN}/members"})
        if members.get("last_member_id") != alice_id:
            fail(f"last_member_id not updated: {members}")

        restored = member.call({"type": f"{DOMAIN}/undo", "undo_token": undo_token})
        if restored.get("id") != icon_id or restored.get("history", [{}]) != []:
            fail(f"Undo did not restore the task: {restored}")
        member.expect_error({"type": f"{DOMAIN}/undo", "undo_token": undo_token}, "invalid_task")
        members = admin.call({"type": f"{DOMAIN}/members"})
        if members.get("last_member_id") is not None:
            fail(f"Undo did not restore last_member_id: {members}")

        done2 = admin.call({"type": f"{DOMAIN}/complete", "task_id": icon_id, "member_id": alice_id})
        token2 = done2.get("undo_token")
        member.expect_error({"type": f"{DOMAIN}/undo", "undo_token": token2}, "unauthorized")
        admin.call({"type": f"{DOMAIN}/undo", "undo_token": token2})

        until = (datetime.now(UTC) + timedelta(days=5)).replace(microsecond=0).isoformat()
        postponed = member.call(
            {"type": f"{DOMAIN}/postpone", "task_id": icon_id, "until": until, "member_id": alice_id}
        )
        if parse_time(postponed.get("due_at")) != parse_time(until):
            fail(f"Postpone did not set due_at: {postponed}")
        last = postponed["history"][-1]
        if last.get("kind") != "postponed" or last.get("to_due") != until or last.get("member_id") != alice_id:
            fail(f"Postpone history entry is wrong: {last}")
        if postponed.get("last_completed_at") is not None:
            fail(f"Postpone must not count as a completion: {postponed}")
        member.call({"type": f"{DOMAIN}/undo", "undo_token": postponed.get("undo_token")})

        # Leave a completion by the member so last_member_id persists to the restart check.
        member.call({"type": f"{DOMAIN}/complete", "task_id": icon_id, "member_id": alice_id})
        print("Household members, member completion, undo, postpone and display_icon verified.")
        return alice_id, icon_id
    finally:
        member.close()
        admin.close()


def find_entry_id(token: str) -> str:
    entries = request_json("/api/config/config_entries/entry", None, token)
    entry_id = next((entry.get("entry_id") for entry in entries if entry.get("domain") == DOMAIN), None)
    if not isinstance(entry_id, str):
        fail(f"Could not find the {DOMAIN} config entry: {entries}")
    return entry_id


def set_notify_options(token: str, options: dict[str, Any]) -> None:
    flow = request_json(
        "/api/config/config_entries/options/flow",
        {"handler": find_entry_id(token), "show_advanced_options": False},
        token,
    )
    submitted = request_json(
        f"/api/config/config_entries/options/flow/{flow.get('flow_id')}",
        {"sidebar_title": SIDEBAR_TITLE, "sidebar_icon": SIDEBAR_ICON, **options},
        token,
    )
    if submitted.get("type") != "create_entry":
        fail(f"Options flow did not save the notification options: {submitted}")


class PushChannel:
    """A companion app listening for its notifications on the WebSocket."""

    def __init__(self, token: str, webhook_id: str) -> None:
        self.ws = HomeAssistantWebSocket(token)
        self.subscription = self.ws._next_id
        self.ws.call({"type": "mobile_app/push_notification_channel", "webhook_id": webhook_id})

    def next(self, timeout: float = 20) -> dict[str, Any] | None:
        deadline = time.monotonic() + timeout
        while True:
            for index, message in enumerate(self.ws.events):
                if message.get("id") == self.subscription:
                    return self.ws.events.pop(index)["event"]
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return None
            self.ws._socket.settimeout(remaining)
            try:
                message = self.ws._recv()
            except websocket.WebSocketTimeoutException:
                continue
            if message.get("type") == "event":
                self.ws.events.append(message)


def exercise_notifications(token: str, member_token: str, household_member_id: str) -> None:
    """Notifications through a real ``notify.mobile_app_*`` service."""
    registration = request_json(
        "/api/mobile_app/registrations",
        {
            "app_data": {"push_websocket_channel": True},
            "app_id": "ci.household",
            "app_name": "CI app",
            "app_version": "1.0.0",
            "device_id": "ci-phone",
            "device_name": "CI Phone",
            "manufacturer": "CI",
            "model": "CI",
            "os_name": "Android",
            "os_version": "14",
            "supports_encryption": False,
        },
        token,
    )
    channel = PushChannel(token, registration["webhook_id"])
    admin = HomeAssistantWebSocket(token)
    member = HomeAssistantWebSocket(member_token)
    created: list[str] = []
    try:
        deadline = time.monotonic() + 30
        while True:
            services = admin.call({"type": "get_services"}).get("notify", {})
            if "mobile_app_ci_phone" in services:
                break
            if time.monotonic() > deadline:
                fail(f"The companion app notify service did not appear: {sorted(services)}")
            time.sleep(1)
        devices = admin.call({"type": "config/device_registry/list"})
        device_id = next(
            device["id"] for device in devices if any(item[0] == "mobile_app" for item in device["identifiers"])
        )
        set_notify_options(token, {"notify_devices": [device_id], "notify_window_enabled": False})

        hostile = "{{ 6 * 7 }} {% if true %}x{% endif %}"
        task = admin.call(
            {
                "type": f"{DOMAIN}/create",
                "title": "CI notified task",
                "recurrence": {"type": "triggered"},
                "notify": {"enabled": True, "message": hostile},
            }
        )
        created.append(task["id"])
        tag = f"{DOMAIN}_{task['id']}"
        call_service(admin, DOMAIN, "trigger", {"task_id": task["id"]})
        push = channel.next()
        if not push or push.get("title") != "CI notified task" or push.get("data", {}).get("tag") != tag:
            fail(f"No notification for a triggered task: {push}")
        if push.get("message", "").replace("\u200b", "") != hostile:
            fail(f"The notification text was interpreted as a template: {push}")
        if push["data"].get("channel") != "Maintenance" or push["data"].get("sticky") != "true":
            fail(f"Notification data is wrong: {push}")
        call_service(admin, DOMAIN, "trigger", {"task_id": task["id"]})
        again = channel.next(timeout=3)
        if again is not None:
            fail(f"The same due date was notified twice: {again}")
        admin.call({"type": f"{DOMAIN}/complete", "task_id": task["id"], "member_id": household_member_id})
        cleared = channel.next()
        if not cleared or cleared.get("message") != "clear_notification" or cleared.get("data", {}).get("tag") != tag:
            fail(f"Completion did not clear the notification: {cleared}")
        print("A due task notifies once as plain text and completion clears it.")

        second = admin.call(
            {
                "type": f"{DOMAIN}/create",
                "title": "CI deleted notification",
                "recurrence": {"type": "triggered"},
                "notify": {"enabled": True, "title": ""},
            }
        )
        created.append(second["id"])
        call_service(admin, DOMAIN, "trigger", {"task_id": second["id"]})
        push = channel.next()
        if not push or push.get("title") != "CI deleted notification" or push.get("message") != "Task due.":
            fail(f"Empty texts did not fall back to the defaults: {push}")
        admin.call({"type": f"{DOMAIN}/delete", "task_id": second["id"]})
        created.remove(second["id"])
        if (channel.next() or {}).get("message") != "clear_notification":
            fail("Deleting a task did not clear its notification")
        print("An empty title is the task name and deleting a task clears its notification.")

        due_at = (datetime.now(UTC) + timedelta(days=1)).replace(microsecond=0).isoformat()
        admin.expect_error(
            {
                "type": f"{DOMAIN}/create",
                "title": "CI dated notification",
                "recurrence": {"type": "once"},
                "due_at": due_at,
                "notify": {"enabled": True},
            },
            "invalid_task",
        )
        switched = admin.call(
            {
                "type": f"{DOMAIN}/create",
                "title": "CI switched recurrence",
                "recurrence": {"type": "triggered"},
                "notify": {"enabled": True},
            }
        )
        created.append(switched["id"])
        switched = admin.call(
            {
                "type": f"{DOMAIN}/update",
                "task_id": switched["id"],
                "changes": {"recurrence": {"type": "once"}, "due_at": due_at},
            }
        )
        if switched.get("notify") is not None:
            fail(f"Leaving the triggered recurrence kept notify: {switched}")
        print("Only triggered tasks accept notify; changing the recurrence removes it.")

        zone = ZoneInfo(admin.call({"type": "get_config"})["time_zone"])
        local = datetime.now(zone)
        set_notify_options(
            token,
            {
                "notify_devices": [device_id],
                "notify_window_enabled": True,
                "notify_window_start": (local + timedelta(hours=2)).strftime("%H:%M:00"),
                "notify_window_end": (local + timedelta(hours=3)).strftime("%H:%M:00"),
            },
        )
        call_service(admin, DOMAIN, "trigger", {"task_id": task["id"]})
        push = channel.next(timeout=3)
        if push is not None:
            fail(f"A notification was sent outside the time window: {push}")
        print("Outside the time window no notification is sent.")

        member.expect_error(
            {"type": f"{DOMAIN}/update", "task_id": task["id"], "changes": {"notify": {"enabled": False}}},
            "unauthorized",
        )
        admin.expect_error(
            {
                "type": f"{DOMAIN}/update",
                "task_id": task["id"],
                "changes": {"notify": {"enabled": True, "devices": ["unknown-device"]}},
            },
            "invalid_task",
        )
        print("Only an administrator sets notifications, and only on companion app devices.")
    finally:
        for task_id in created:
            admin.call({"type": f"{DOMAIN}/delete", "task_id": task_id}, allow_error=True)
        member.close()
        admin.close()
        channel.ws.close()


def assert_no_deprecated_api_use() -> None:
    """Home Assistant logs one warning per deprecated call site of an integration."""
    logs = subprocess.run(["docker", "logs", CONTAINER], check=True, capture_output=True, text=True, errors="replace")
    reports = [
        line
        for line in (logs.stdout + logs.stderr).splitlines()
        if f"Detected that custom integration '{DOMAIN}'" in line
    ]
    if reports:
        fail("Deprecated Home Assistant API in use:\n" + "\n".join(reports))
    print("Home Assistant reported no deprecated API use by the integration.")


def exercise_runtime(token: str) -> None:
    admin = HomeAssistantWebSocket(token)
    try:
        admin.subscribe()
        configure_integration(token, admin)
        assert_static_assets(token)
        assert_versioned_frontend(token, admin)
        assert_v1_migration(admin)
        area = admin.call({"type": "config/area_registry/create", "name": "CI Kitchen"})
        area_id = area.get("area_id")
        if not isinstance(area_id, str):
            fail(f"Could not create a Home Assistant area: {area}")
        member_id, member_token = create_member(admin)
        ids = exercise_admin_contract(admin, member_id, area_id)
        catalog_ids = exercise_catalog(admin, member_token, area_id)
        exercise_sidebar_options(token, admin)
    finally:
        admin.close()

    exercise_member_permissions(member_token, member_id, ids)
    laundry_id = exercise_actions_and_sensor(token, member_token, member_id)
    trigger_ids = exercise_trigger_runtime(token, member_token)
    household_member_id, household_icon_task = exercise_household_members(token, member_token)
    exercise_notifications(token, member_token, household_member_id)

    stored = read_store_file()
    stored_task = by_id(stored.get("data", {}).get("tasks", []), ids["interval"])
    if stored_task.get("history", [{}])[-1].get("user_id") != member_id:
        fail("Completion history was not written to the Home Assistant Store")
    print("Tasks and completion history were written to the Home Assistant Store.")

    subprocess.run(["docker", "restart", CONTAINER], check=True, stdout=subprocess.DEVNULL)
    wait_for_home_assistant(token)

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
        weekly = by_id(tasks, ids["weekly"])
        if weekly.get("recurrence") != {"type": "weekly", "weekdays": [0, 3], "every_weeks": 1, "time": "18:00"}:
            fail(f"Weekly recurrence did not survive restart: {weekly}")
        if not isinstance(weekly.get("anchor"), str) or not weekly.get("due_at"):
            fail(f"Weekly anchor and due date did not survive restart: {weekly}")
        smoke = by_id(tasks, "v1-smoke-detector")
        if len(smoke.get("history", [])) != 1:
            fail(f"Migrated history did not survive restart: {smoke}")
        by_id(list_tasks(persisted, status="done"), ids["once"])
        by_id(list_tasks(persisted, status="dormant"), ids["triggered"])
        laundry = by_id(list_tasks(persisted, status="dormant"), laundry_id)
        if [entry.get("user_id") for entry in laundry.get("history", [])] != [member_id, None]:
            fail(f"Action completion history did not survive restart: {laundry}")
        persisted_cycle = by_id(tasks, trigger_ids["persist"])
        if (persisted_cycle.get("trigger_state") or {}).get("phase") != "started":
            fail(f"Trigger phase did not survive restart: {persisted_cycle}")
        wait_for_sensor(persisted, "the task list after restart", timeout=60)
        hood = by_id(tasks, catalog_ids["hood_declared"])
        if hood.get("template_id") != "kitchen-hood-filter" or [entry.get("declared") for entry in hood.get("history", [])] != [True]:
            fail(f"Catalog-linked task or declared history did not survive restart: {hood}")
        if by_id(tasks, catalog_ids["hood"]).get("template_revision_seen") != 2:
            fail("template_revision_seen did not survive restart")
        active = {
            template["id"]: template["active"]
            for template in persisted.call({"type": f"{DOMAIN}/catalog"}).get("templates", [])
        }
        if len(active.get("kitchen-hood-filter", [])) != 2:
            fail(f"Catalog active links are wrong after restart: {active}")

        members = persisted.call({"type": f"{DOMAIN}/members"})
        stored_members = members.get("members", [])
        if not any(member.get("id") == household_member_id and member.get("name") == "Alice" for member in stored_members):
            fail(f"Household members did not survive restart: {members}")
        if members.get("last_member_id") != household_member_id:
            fail(f"last_member_id did not survive restart: {members}")
        icon_task = by_id(list_tasks(persisted), household_icon_task)
        if icon_task.get("display_icon") != "mdi:pot":
            fail(f"display_icon did not survive restart: {icon_task}")

        persisted.call({"type": f"{DOMAIN}/delete", "task_id": ids["interval"]})
        if any(task.get("id") == ids["interval"] for task in list_tasks(persisted)):
            fail("Delete did not remove the task")

        panel = persisted.call({"type": "get_panels"}).get(PANEL_PATH)
        if not panel or panel.get("title") != SIDEBAR_TITLE or panel.get("icon") != SIDEBAR_ICON:
            fail(f"Sidebar name and icon did not survive restart: {panel}")
    finally:
        persisted.close()
    print("Tasks, history and catalog links survived restart; delete operation also succeeded.")

    assert_v2_migration(token)
    assert_v3_migration(token)
    assert_no_deprecated_api_use()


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

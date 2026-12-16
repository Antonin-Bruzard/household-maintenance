"""Pure task model for Household Maintenance (store schema version 8).

This module deliberately imports nothing from Home Assistant so it can be
unit-tested on its own. Every time-dependent function takes ``now`` (a
timezone-aware ``datetime``) as a parameter. Calendar comparisons such as
"due today" use the timezone of ``now``; timestamps are stored in UTC.

Validation errors raise ``ValueError`` with a human-readable message.

History entries are tagged with a ``kind``: ``"completed"`` entries carry
``{"completed_at", "actual_minutes", "user_id", "member_id", "declared"}``
and ``"postponed"`` entries carry ``{"at", "from_due", "to_due",
"member_id", "user_id"}``. A *declared* entry (``declared: true``) records a
"last time done" date given by an administrator, not a completion observed by
the integration. It counts for ``last_completed_at`` and for due dates, but it
must be left out of any actual-duration or workload statistic: use
``measured_history`` for those. ``"postponed"`` entries never count as a
completion.
"""
from __future__ import annotations

import re
from collections.abc import Collection, Iterable, Mapping
from copy import deepcopy
from datetime import UTC, date, datetime, timedelta
from typing import Any

RECURRENCE_INTERVAL = "interval"
RECURRENCE_ONCE = "once"
RECURRENCE_TRIGGERED = "triggered"
RECURRENCE_WEEKLY = "weekly"
RECURRENCE_TYPES = (RECURRENCE_INTERVAL, RECURRENCE_WEEKLY, RECURRENCE_ONCE, RECURRENCE_TRIGGERED)

EFFORTS = ("low", "medium", "high")

STATUS_OVERDUE = "overdue"
STATUS_DUE_TODAY = "due_today"
STATUS_DUE = "due"
STATUS_UPCOMING = "upcoming"
STATUS_SCHEDULED = "scheduled"
STATUS_UNSCHEDULED = "unscheduled"
STATUS_DORMANT = "dormant"
STATUS_DONE = "done"
STATUSES = (
    STATUS_OVERDUE,
    STATUS_DUE_TODAY,
    STATUS_DUE,
    STATUS_UPCOMING,
    STATUS_SCHEDULED,
    STATUS_UNSCHEDULED,
    STATUS_DORMANT,
    STATUS_DONE,
)
LIST_STATUSES = ("all", *STATUSES)

SORT_COMPUTED = "computed"
SORT_DUE = "due"
SORTS = (SORT_COMPUTED, SORT_DUE)

DEFAULT_ADVANCE_NOTICE_DAYS = 7
DEFAULT_EFFORT = "medium"
ESTIMATED_MINUTES_RANGE = (1, 600)
ACTUAL_MINUTES_RANGE = (1, 1440)
SHORT_TASK_MINUTES = 10
NON_INTERVAL_OVERDUE_SCALE_DAYS = 7

# Weekly recurrence: 0 = Monday … 6 = Sunday (week starts on Monday).
WEEKDAY_MIN = 0
WEEKDAY_MAX = 6
EVERY_WEEKS_RANGE = (1, 4)
DEFAULT_EVERY_WEEKS = 1
DEFAULT_WEEKLY_TIME = "08:00"
_TIME_PATTERN = re.compile(r"^([01]\d|2[0-3]):([0-5]\d)$")

# Year bound shared by every stored date (anchor, due_at, last_done_at), so
# ``timedelta`` and timezone conversions cannot overflow (A17, S17).
YEAR_MIN = 2000
YEAR_MAX = 2100

# Entity trigger: a triggered task may be bound to one Home Assistant entity.
TRIGGER_TYPE_STATE = "state"
TRIGGER_TYPE_CYCLE_END = "cycle_end"
TRIGGER_TYPES = (TRIGGER_TYPE_STATE, TRIGGER_TYPE_CYCLE_END)
TRIGGER_ENTITY_MAX_LENGTH = 255
TRIGGER_TO_MAX_LENGTH = 64
TRIGGER_POWER_RANGE = (0, 100000)
TRIGGER_MINUTES_RANGE = (0, 240)
# cycle_end: number of passes below the end threshold, and the longest running
# phase (0 disables the limit).
TRIGGER_END_COUNT_RANGE = (1, 10)
TRIGGER_MAX_MINUTES_RANGE = (0, 1440)
DEFAULT_END_COUNT = 1
# Why the last ``cycle_end`` cycle finished.
CYCLE_ENDED = "end"
CYCLE_TIMED_OUT = "max_minutes"
DEFAULT_MAX_MINUTES = 0

# Notifications (optional per-task ``notify`` field and config entry options).
NOTIFY_TITLE_MAX_LENGTH = 100
NOTIFY_MESSAGE_MAX_LENGTH = 500
NOTIFY_CHANNEL_MAX_LENGTH = 64
NOTIFY_MAX_DEVICES = 10
_DEVICE_ID_PATTERN = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
# The companion app reads these message values as commands, not as text.
_NOTIFY_COMMANDS = frozenset(
    {"clear_notification", "remove_channel", "request_location_update", "update_widgets", "update_sensors", "tts"}
)
NOTIFY_COMMAND_PREFIX = "command_"
NOTIFY_DEFAULT_CHANNEL = "Maintenance"
NOTIFY_DEFAULT_WINDOW = ("09:00", "23:00")
NOTIFY_DEFAULT_MESSAGES = {"fr": "Tâche à faire.", "en": "Task due."}
NOTIFY_TAG_PREFIX = "household_maintenance_"
NOTIFY_REMINDER_TIME_KEY = "notify_reminder_time"
NOTIFY_DEFAULT_REMINDER_TIME = "20:00"
NOTIFY_DEFAULT_REMINDER_MESSAGES = {
    "fr": "Scannez le tag pour la valider.",
    "en": "Scan the tag to validate it.",
}
# NFC tags linked to tasks and tag-scan rules (B1-B13).
TAG_ID_MAX_LENGTH = 128
SCAN_DEDUP_SECONDS = 60
SCAN_TIMEOUT_SECONDS = 60
_ENTITY_ID_PATTERN = re.compile(r"^[a-z0-9_]+\.[a-z0-9_]+$")

TRIGGER_PHASE_IDLE = "idle"
TRIGGER_PHASE_STARTED = "started"
TRIGGER_PHASES = (TRIGGER_PHASE_IDLE, TRIGGER_PHASE_STARTED)

_FIELD_ORDER = (
    "title",
    "description",
    "area_id",
    "recurrence",
    "trigger",
    "due_at",
    "advance_notice_days",
    "grace_days",
    "estimated_minutes",
    "effort",
    "assignees",
    "concrete_risk",
    "icon",
    "tags",
    "notify",
)
EDITABLE_FIELDS = frozenset(_FIELD_ORDER)
# Accepted in ``changes`` on top of EDITABLE_FIELDS; recorded as a declared
# history entry instead of a task field.
LAST_DONE_FIELD = "last_done_at"
UPDATE_FIELDS = EDITABLE_FIELDS | {LAST_DONE_FIELD}
# Fields an activation item may set, on top of the template defaults.
ACTIVATION_FIELDS = frozenset(
    {
        "template_id",
        "area_id",
        "due_at",
        "last_done_at",
        "recurrence_days",
        "recurrence",
        "trigger",
        "title",
        "estimated_minutes",
        "assignees",
        "icon",
        "grace_days",
    }
)
MAX_ACTIVATION_ITEMS = 50

# Sidebar panel name: non-empty after stripping, at most 40 characters (S17).
SIDEBAR_TITLE_MAX_LENGTH = 40

# Optional task / member display icon: ``mdi:<name>``, at most 64 characters.
ICON_PATTERN = re.compile(r"^mdi:[a-z0-9-]+$")
ICON_MAX_LENGTH = 64
DEFAULT_TASK_ICON = "mdi:broom"

# Household members (U1).
MEMBER_NAME_MAX_LENGTH = 40
MEMBER_MAX_ACTIVE = 20
PERSON_ENTITY_PREFIX = "person."
COLOR_PATTERN = re.compile(r"^#[0-9A-Fa-f]{6}$")

# History entry kinds.
HISTORY_KIND_COMPLETED = "completed"
HISTORY_KIND_POSTPONED = "postponed"
HISTORY_KINDS = (HISTORY_KIND_COMPLETED, HISTORY_KIND_POSTPONED)

# Undo (U4) and postpone (U5) bounds.
UNDO_TTL_SECONDS = 60
POSTPONE_MAX_DAYS = 365

# Ideal window (U8): days after ``due_at`` during which a task stays "due"
# instead of "overdue" (0 keeps the previous behaviour).
GRACE_DAYS_RANGE = (0, 365)

_DEFAULTS: dict[str, Any] = {
    "description": None,
    "trigger": None,
    "area_id": None,
    "due_at": None,
    "advance_notice_days": DEFAULT_ADVANCE_NOTICE_DAYS,
    "grace_days": 0,
    "estimated_minutes": None,
    "effort": DEFAULT_EFFORT,
    "assignees": [],
    "concrete_risk": False,
    "icon": None,
    "tags": [],
    "notify": None,
}


# --------------------------------------------------------------------------
# Primitive helpers
# --------------------------------------------------------------------------


def iso(value: datetime) -> str:
    """Serialise an aware datetime as a UTC ISO 8601 string."""
    return value.astimezone(UTC).isoformat()


def parse_datetime(value: Any, field: str = "due_at") -> datetime:
    """Parse a timezone-aware ISO 8601 string."""
    if not isinstance(value, str):
        raise ValueError(f"{field} must be an ISO 8601 string")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError(f"{field} is not a valid ISO 8601 date") from exc
    if parsed.tzinfo is None:
        raise ValueError(f"{field} must include a timezone")
    return parsed.astimezone(UTC)


def parse_until(value: Any, now: datetime) -> datetime:
    """Parse a postpone ``until``: an ISO date or a timezone-aware datetime.

    A date-only value is interpreted as midnight in the timezone of ``now``.
    """
    if not isinstance(value, str):
        raise ValueError("until must be an ISO date or datetime")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError("until is not a valid ISO date or datetime") from exc
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=now.tzinfo)
    return parsed.astimezone(UTC)


def _is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _require_aware(now: datetime) -> None:
    if not isinstance(now, datetime) or now.tzinfo is None:
        raise ValueError("now must be a timezone-aware datetime")


def _local_date(value: datetime, now: datetime) -> date:
    return value.astimezone(now.tzinfo).date()


def _parse_time(value: Any, field: str = "time") -> tuple[int, int]:
    """Parse a ``HH:MM`` string into ``(hour, minute)``."""
    if not isinstance(value, str) or not _TIME_PATTERN.fullmatch(value):
        raise ValueError(f"{field} must be HH:MM on 24 hours")
    hour, minute = value.split(":")
    return int(hour), int(minute)


def _validate_weekdays(value: Any, field: str = "weekdays") -> list[int]:
    """Normalise a weekday list: sorted, without duplicates, each 0..6."""
    if not isinstance(value, list) or not value:
        raise ValueError(f"{field} must be a non-empty list of weekdays")
    result: list[int] = []
    for weekday in value:
        if not _is_int(weekday) or not WEEKDAY_MIN <= weekday <= WEEKDAY_MAX:
            raise ValueError(f"{field} must be integers between {WEEKDAY_MIN} and {WEEKDAY_MAX}")
        if weekday not in result:
            result.append(weekday)
    return sorted(result)


def _anchor_monday(now: datetime) -> str:
    """ISO date (``YYYY-MM-DD``) of the Monday of the week containing ``now``."""
    local = now.date()
    return (local - timedelta(days=local.weekday())).isoformat()


def _parse_anchor(anchor: Any) -> date:
    if not isinstance(anchor, str):
        raise ValueError("anchor must be an ISO date")
    try:
        parsed = date.fromisoformat(anchor)
    except ValueError as exc:
        raise ValueError("anchor must be an ISO date") from exc
    if not YEAR_MIN <= parsed.year <= YEAR_MAX:
        raise ValueError(f"anchor year must be between {YEAR_MIN} and {YEAR_MAX}")
    return parsed


def _week_occurrence(day: date, hour: int, minute: int, tz: Any) -> datetime:
    """A local occurrence ``datetime`` on ``day`` at ``hour:minute`` in ``tz``."""
    return datetime(day.year, day.month, day.day, hour, minute, tzinfo=tz)


def next_weekly_occurrence(
    recurrence: dict[str, Any],
    anchor: Any,
    reference: datetime,
    *,
    strict: bool = False,
) -> datetime:
    """Next occurrence of a ``weekly`` recurrence relative to ``reference``.

    ``anchor`` is the ISO date of the Monday of the reference week. Occurrences
    fall on the selected ``weekdays`` at ``time`` in the timezone of
    ``reference`` (which must be aware). Only weeks whose index relative to the
    anchor is a multiple of ``every_weeks`` are eligible. With ``strict`` the
    returned occurrence is strictly after ``reference``; otherwise it may equal
    ``reference`` when it falls exactly on it.
    """
    if reference.tzinfo is None:
        raise ValueError("reference must be a timezone-aware datetime")
    tz = reference.tzinfo
    weekdays = recurrence["weekdays"]
    every_weeks = recurrence["every_weeks"]
    hour, minute = _parse_time(recurrence["time"])
    anchor_monday = _parse_anchor(anchor)
    current_monday = reference.date() - timedelta(days=reference.date().weekday())
    base = (current_monday - anchor_monday).days // 7
    if base < 0:
        base = 0
    week = base
    while week % every_weeks != 0:
        week += 1
    limit = base + every_weeks * 2 + 7
    while week <= limit:
        monday = anchor_monday + timedelta(days=7 * week)
        for weekday in weekdays:
            occurrence = _week_occurrence(monday + timedelta(days=weekday), hour, minute, tz)
            if strict:
                if occurrence > reference:
                    return occurrence
            elif occurrence >= reference:
                return occurrence
        week += every_weeks
    raise ValueError("weekly recurrence has no upcoming occurrence")


def recurrence_period_days(recurrence: dict[str, Any]) -> float:
    """Period of a recurrence in days, used for the overdue ratio.

    ``interval`` uses ``days``; ``weekly`` averages its calendar slots over time
    (``7 * every_weeks / len(weekdays)`` days); anything else is ``7``.
    """
    kind = recurrence["type"]
    if kind == RECURRENCE_INTERVAL:
        return recurrence["days"]
    if kind == RECURRENCE_WEEKLY:
        return 7 * recurrence["every_weeks"] / len(recurrence["weekdays"])
    return NON_INTERVAL_OVERDUE_SCALE_DAYS


# --------------------------------------------------------------------------
# Field validation
# --------------------------------------------------------------------------


def _validate_title(value: Any) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError("title is required")
    return value.strip()


def validate_sidebar_title(value: Any) -> str:
    """Return a trimmed sidebar title, or raise ``ValueError`` when invalid.

    Pure so the options flow and its unit tests share one rule: the title must
    be a string, non-empty after stripping surrounding whitespace, and at most
    ``SIDEBAR_TITLE_MAX_LENGTH`` characters (S17).
    """
    if not isinstance(value, str):
        raise ValueError("sidebar title must be a string")
    title = value.strip()
    if not title:
        raise ValueError("sidebar title must not be empty")
    if len(title) > SIDEBAR_TITLE_MAX_LENGTH:
        raise ValueError(f"sidebar title must be at most {SIDEBAR_TITLE_MAX_LENGTH} characters")
    return title


def _validate_description(value: Any) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError("description must be a string or null")
    return value.strip() or None


def _validate_area_id(value: Any, known: Collection[str] | None) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str) or not value:
        raise ValueError("area_id must be a non-empty string or null")
    if known is not None and value not in known:
        raise ValueError(f"area_id {value} is not a known Home Assistant area")
    return value


def validate_recurrence(value: Any) -> dict[str, Any]:
    """Return a normalised recurrence object."""
    if not isinstance(value, dict):
        raise ValueError("recurrence must be an object with a type")
    kind = value.get("type")
    if kind not in RECURRENCE_TYPES:
        raise ValueError("recurrence type must be interval, weekly, once or triggered")
    if kind == RECURRENCE_INTERVAL:
        if set(value) - {"type", "days"}:
            raise ValueError("interval recurrence accepts only type and days")
        days = value.get("days")
        if not _is_int(days) or days < 1:
            raise ValueError("interval recurrence days must be an integer >= 1")
        return {"type": kind, "days": days}
    if kind == RECURRENCE_WEEKLY:
        if set(value) - {"type", "weekdays", "every_weeks", "time"}:
            raise ValueError("weekly recurrence accepts only type, weekdays, every_weeks and time")
        weekdays = _validate_weekdays(value.get("weekdays"))
        every_weeks = value.get("every_weeks", DEFAULT_EVERY_WEEKS)
        if not _is_int(every_weeks) or not EVERY_WEEKS_RANGE[0] <= every_weeks <= EVERY_WEEKS_RANGE[1]:
            raise ValueError(f"weekly recurrence every_weeks must be an integer between {EVERY_WEEKS_RANGE[0]} and {EVERY_WEEKS_RANGE[1]}")
        time = value.get("time", DEFAULT_WEEKLY_TIME)
        _parse_time(time)
        return {"type": kind, "weekdays": weekdays, "every_weeks": every_weeks, "time": time}
    if set(value) != {"type"}:
        raise ValueError(f"{kind} recurrence accepts only type")
    return {"type": kind}


def _validate_entity_id(value: Any) -> str:
    if not isinstance(value, str) or len(value) > TRIGGER_ENTITY_MAX_LENGTH:
        raise ValueError(f"entity_id must be a domain.object string of at most {TRIGGER_ENTITY_MAX_LENGTH} characters")
    if not _ENTITY_ID_PATTERN.fullmatch(value):
        raise ValueError("entity_id must be a valid domain.object entity id")
    return value


def _validate_power(value: Any, field: str) -> float | int:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{field} must be a number")
    if value != value or value in (float("inf"), float("-inf")):
        raise ValueError(f"{field} must be a finite number")
    low, high = TRIGGER_POWER_RANGE
    if not low <= value <= high:
        raise ValueError(f"{field} must be between {low} and {high}")
    return value


def _validate_trigger_minutes(value: Any, field: str) -> int:
    low, high = TRIGGER_MINUTES_RANGE
    if not _is_int(value) or not low <= value <= high:
        raise ValueError(f"{field} must be an integer between {low} and {high}")
    return value


def validate_trigger(value: Any) -> dict[str, Any] | None:
    """Validate and normalise an optional entity trigger (E1, S17).

    A trigger is ``None`` or one of:

    * ``{"type": "state", "entity_id": ..., "to": ...}``
    * ``{"type": "cycle_end", "entity_id": ..., "start_above_w": ...,
      "start_for_min": ..., "end_below_w": ..., "end_for_min": ...,
      "end_count": ..., "max_minutes": ...}``

    ``end_count`` (default 1) and ``max_minutes`` (default 0, disabled) are
    optional on input and always present on output.
    """
    if value is None:
        return None
    if not isinstance(value, dict):
        raise ValueError("trigger must be an object or null")
    kind = value.get("type")
    if kind not in TRIGGER_TYPES:
        raise ValueError("trigger type must be state or cycle_end")
    if kind == TRIGGER_TYPE_STATE:
        if set(value) != {"type", "entity_id", "to"}:
            raise ValueError("state trigger accepts only type, entity_id and to")
        to = value.get("to")
        if not isinstance(to, str) or not 1 <= len(to) <= TRIGGER_TO_MAX_LENGTH:
            raise ValueError(f"trigger to must be a string of 1 to {TRIGGER_TO_MAX_LENGTH} characters")
        return {"type": kind, "entity_id": _validate_entity_id(value.get("entity_id")), "to": to}
    required = {"type", "entity_id", "start_above_w", "start_for_min", "end_below_w", "end_for_min"}
    if not required <= set(value) or set(value) - required - {"end_count", "max_minutes"}:
        raise ValueError(
            "cycle_end trigger needs type, entity_id, start_above_w, start_for_min, end_below_w and end_for_min,"
            " and accepts only end_count and max_minutes besides"
        )
    start_above = _validate_power(value.get("start_above_w"), "start_above_w")
    end_below = _validate_power(value.get("end_below_w"), "end_below_w")
    if end_below >= start_above:
        raise ValueError("end_below_w must be lower than start_above_w")
    return {
        "type": kind,
        "entity_id": _validate_entity_id(value.get("entity_id")),
        "start_above_w": start_above,
        "start_for_min": _validate_trigger_minutes(value.get("start_for_min"), "start_for_min"),
        "end_below_w": end_below,
        "end_for_min": _validate_trigger_minutes(value.get("end_for_min"), "end_for_min"),
        "end_count": _validate_bounded_int(
            value.get("end_count", DEFAULT_END_COUNT), "end_count", TRIGGER_END_COUNT_RANGE
        ),
        "max_minutes": _validate_bounded_int(
            value.get("max_minutes", DEFAULT_MAX_MINUTES), "max_minutes", TRIGGER_MAX_MINUTES_RANGE
        ),
    }


def _validate_bounded_int(value: Any, field: str, bounds: tuple[int, int]) -> int:
    low, high = bounds
    if not _is_int(value) or not low <= value <= high:
        raise ValueError(f"{field} must be an integer between {low} and {high}")
    return value


def default_trigger_state() -> dict[str, Any]:
    """Return the idle trigger state stored with a task (E2)."""
    return {
        "phase": TRIGGER_PHASE_IDLE,
        "since": None,
        "pending_since": None,
        "last_fired_at": None,
        "unavailable": False,
        "paused_since": None,
        "last_value": None,
        # cycle_end: passes below the end threshold counted in the running
        # cycle, whether the next pass may count, and the start of the
        # ``max_minutes`` countdown (``since`` shifted by unavailability).
        "end_passes": 0,
        "armed": True,
        "max_since": None,
        # Result of the last finished cycle, kept until the next one starts.
        "last_cycle": None,
        # After a ``max_minutes`` timeout a new cycle may start only once the
        # power went below ``end_below_w`` for ``end_for_min``: the same
        # wash must not be detected twice.
        "start_locked": False,
    }


def _reset_cycle(state: dict[str, Any]) -> None:
    state.update(
        phase=TRIGGER_PHASE_IDLE, since=None, pending_since=None, end_passes=0, armed=True, max_since=None
    )


def _finish_cycle(state: dict[str, Any], now: datetime, reason: str) -> None:
    """End a running cycle, keeping its result for the clients."""
    state["last_cycle"] = {"ended_at": iso(now), "end_passes": state["end_passes"], "reason": reason}
    state["last_fired_at"] = iso(now)
    _reset_cycle(state)
    state["start_locked"] = reason == CYCLE_TIMED_OUT


def public_trigger_state(state: Any) -> dict[str, Any]:
    """Return the read-only client projection of a stored trigger state."""
    state = state if isinstance(state, dict) else {}
    phase = state.get("phase")
    if phase not in TRIGGER_PHASES:
        phase = TRIGGER_PHASE_IDLE
    return {
        "phase": phase,
        "since": state.get("since"),
        "last_fired_at": state.get("last_fired_at"),
        "unavailable": bool(state.get("unavailable")),
        "end_passes": state.get("end_passes", 0),
        "last_cycle": deepcopy(state.get("last_cycle")),
    }


def _parse_state_timestamp(value: Any) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        return parse_datetime(value, "trigger_state")
    except ValueError:
        return None


def _shift_timestamp(value: Any, delta: timedelta) -> Any:
    parsed = _parse_state_timestamp(value)
    return iso(parsed + delta) if parsed is not None else value


def advance_trigger(
    trigger: dict[str, Any],
    state: Any,
    value: Any,
    *,
    now: datetime,
) -> tuple[dict[str, Any], bool]:
    """Advance a trigger state machine one step; return ``(state, fired)``.

    ``value`` is the new entity value: a string for a ``state`` trigger, a
    number for ``cycle_end``, or ``None`` when the entity is unavailable,
    unknown or (for ``cycle_end``) not numeric. An unavailable entity freezes
    the state: nothing fires, nothing is cancelled, and elapsed durations do
    not grow while it is unavailable (E2).

    A ``cycle_end`` cycle ends on the ``end_count``-th pass below
    ``end_below_w`` held ``end_for_min`` minutes; a pass counts only after the
    power went back to ``end_below_w`` or more since the previous one. A cycle
    running ``max_minutes`` or longer fires even without a detected end, then
    goes back to idle.
    """
    _require_aware(now)
    previous = deepcopy(state) if isinstance(state, dict) else default_trigger_state()
    result = {**default_trigger_state(), **previous}
    if trigger["type"] == TRIGGER_TYPE_STATE:
        if value is None:
            # Forget the last value so a return to ``to`` counts as a new
            # transition once the entity is available again.
            if not result["unavailable"] or result["last_value"] is not None:
                result["unavailable"] = True
                result["last_value"] = None
            return result, False
        if result["unavailable"]:
            result["unavailable"] = False
        fired = value == trigger["to"] and result["last_value"] != trigger["to"]
        result["last_value"] = value
        if fired:
            result["last_fired_at"] = iso(now)
        return result, fired

    # cycle_end -------------------------------------------------------------
    if value is None:
        if not result["unavailable"]:
            result["unavailable"] = True
            result["paused_since"] = iso(now)
        return result, False

    if result["unavailable"]:
        paused_since = _parse_state_timestamp(result.get("paused_since"))
        if paused_since is not None:
            delta = now - paused_since
            result["pending_since"] = _shift_timestamp(result.get("pending_since"), delta)
            result["max_since"] = _shift_timestamp(result.get("max_since"), delta)
        result["unavailable"] = False
        result["paused_since"] = None

    fired = False
    try:
        power = float(value)
    except (TypeError, ValueError):
        result["unavailable"] = True
        result["paused_since"] = iso(now)
        return result, False

    start_above = trigger["start_above_w"]
    end_below = trigger["end_below_w"]
    start_for = timedelta(minutes=trigger["start_for_min"])
    end_for = timedelta(minutes=trigger["end_for_min"])

    if result["phase"] == TRIGGER_PHASE_IDLE and result["start_locked"]:
        if power < end_below:
            if result.get("pending_since") is None:
                result["pending_since"] = iso(now)
            pending = _parse_state_timestamp(result.get("pending_since"))
            if pending is not None and now - pending >= end_for:
                result["start_locked"] = False
                result["pending_since"] = None
        else:
            result["pending_since"] = None
        return result, False

    if result["phase"] == TRIGGER_PHASE_IDLE:
        if power > start_above:
            if result.get("pending_since") is None:
                result["pending_since"] = iso(now)
            pending = _parse_state_timestamp(result.get("pending_since"))
            if pending is not None and now - pending >= start_for:
                _reset_cycle(result)
                result["phase"] = TRIGGER_PHASE_STARTED
                result["since"] = result["max_since"] = iso(now)
                result["last_cycle"] = None
        else:
            result["pending_since"] = None
        return result, False

    if power >= end_below:
        result["pending_since"] = None
        result["armed"] = True
    elif result["armed"]:
        if result.get("pending_since") is None:
            result["pending_since"] = iso(now)
        pending = _parse_state_timestamp(result.get("pending_since"))
        if pending is not None and now - pending >= end_for:
            result["end_passes"] += 1
            result["armed"] = False
            result["pending_since"] = None
            if result["end_passes"] >= trigger.get("end_count", DEFAULT_END_COUNT):
                fired = True
                _finish_cycle(result, now, CYCLE_ENDED)
    limit = _cycle_limit(trigger, result)
    if limit is not None and now >= limit:
        _finish_cycle(result, now, CYCLE_TIMED_OUT)
        fired = True
    return result, fired


def cycle_timed_out(trigger: dict[str, Any], state: Any, now: datetime) -> bool:
    """Whether the cycle of ``state`` (before advancing) has reached ``max_minutes``."""
    if trigger["type"] != TRIGGER_TYPE_CYCLE_END or not isinstance(state, dict):
        return False
    limit = _cycle_limit(trigger, state)
    if limit is None:
        return False
    paused_since = _parse_state_timestamp(state.get("paused_since"))
    if state.get("unavailable") and paused_since is not None:
        limit += now - paused_since
    return now >= limit


def _cycle_limit(trigger: dict[str, Any], state: dict[str, Any]) -> datetime | None:
    """When the running cycle reaches ``max_minutes``, or ``None`` without a limit."""
    minutes = trigger.get("max_minutes", DEFAULT_MAX_MINUTES)
    if not minutes or state.get("phase") != TRIGGER_PHASE_STARTED:
        return None
    start = _parse_state_timestamp(state.get("max_since") or state.get("since"))
    return start + timedelta(minutes=minutes) if start is not None else None


def prime_trigger(trigger: dict[str, Any], state: Any, value: Any, *, now: datetime) -> dict[str, Any]:
    """Prepare a trigger state on (re)subscription without firing (E2).

    A state trigger records the current value as its baseline, so an entity
    that is already in the target state at start-up triggers nothing. A
    ``cycle_end`` trigger keeps its persisted phase but restarts the pending
    duration at the subscription time.
    """
    _require_aware(now)
    result = {**default_trigger_state(), **(deepcopy(state) if isinstance(state, dict) else {})}
    if trigger["type"] == TRIGGER_TYPE_STATE:
        if value is None:
            result["unavailable"] = True
            result["last_value"] = None
        else:
            result["unavailable"] = False
            result["last_value"] = value
        return result

    if value is None:
        if not result["unavailable"] or result.get("paused_since") is None:
            result["paused_since"] = iso(now)
        result["unavailable"] = True
        result["pending_since"] = None
        return result

    paused_since = _parse_state_timestamp(result.get("paused_since"))
    if result["unavailable"] and paused_since is not None:
        result["max_since"] = _shift_timestamp(result.get("max_since"), now - paused_since)
    result["unavailable"] = False
    result["paused_since"] = None
    try:
        power = float(value)
    except (TypeError, ValueError):
        result["unavailable"] = True
        result["paused_since"] = iso(now)
        return result
    if result["phase"] == TRIGGER_PHASE_STARTED and power >= trigger["end_below_w"]:
        result["armed"] = True
    if result["phase"] == TRIGGER_PHASE_IDLE:
        qualifies = (
            power < trigger["end_below_w"] if result["start_locked"] else power > trigger["start_above_w"]
        )
    else:
        qualifies = power < trigger["end_below_w"] and result["armed"]
    result["pending_since"] = iso(now) if qualifies else None
    return result


def trigger_next_deadline(trigger: dict[str, Any], state: Any) -> datetime | None:
    """Return when a cycle should next be evaluated without a new value, if ever."""
    if trigger["type"] != TRIGGER_TYPE_CYCLE_END or not isinstance(state, dict):
        return None
    if state.get("unavailable"):
        return None
    deadlines = []
    pending = _parse_state_timestamp(state.get("pending_since"))
    if pending is not None:
        starting = state.get("phase") == TRIGGER_PHASE_IDLE and not state.get("start_locked")
        minutes = trigger["start_for_min"] if starting else trigger["end_for_min"]
        deadlines.append(pending + timedelta(minutes=minutes))
    limit = _cycle_limit(trigger, state)
    if limit is not None:
        deadlines.append(limit)
    return min(deadlines, default=None)


def _validate_due_at(value: Any) -> str | None:
    if value is None:
        return None
    return iso(parse_datetime(value))


def _validate_notice(value: Any) -> int:
    if not _is_int(value) or value < 0:
        raise ValueError("advance_notice_days must be an integer >= 0")
    return value


def _validate_grace_days(value: Any) -> int:
    if value is None:
        return 0
    low, high = GRACE_DAYS_RANGE
    if not _is_int(value) or not low <= value <= high:
        raise ValueError(f"grace_days must be an integer between {low} and {high}")
    return value


def _validate_estimated_minutes(value: Any) -> int | None:
    if value is None:
        return None
    low, high = ESTIMATED_MINUTES_RANGE
    if not _is_int(value) or not low <= value <= high:
        raise ValueError(f"estimated_minutes must be an integer between {low} and {high}, or null")
    return value


def validate_actual_minutes(value: Any) -> int | None:
    """Validate the optional duration reported when completing a task."""
    if value is None:
        return None
    low, high = ACTUAL_MINUTES_RANGE
    if not _is_int(value) or not low <= value <= high:
        raise ValueError(f"actual_minutes must be an integer between {low} and {high}, or null")
    return value


def _validate_effort(value: Any) -> str:
    if value not in EFFORTS:
        raise ValueError("effort must be low, medium or high")
    return value


def _validate_assignees(value: Any, known: Collection[str] | None) -> list[str]:
    if not isinstance(value, list):
        raise ValueError("assignees must be a list of Home Assistant user ids")
    result: list[str] = []
    for user_id in value:
        if not isinstance(user_id, str) or not user_id:
            raise ValueError("assignees must contain non-empty user id strings")
        if known is not None and user_id not in known:
            raise ValueError(f"assignee {user_id} is not a known Home Assistant user")
        if user_id not in result:
            result.append(user_id)
    return result


def _validate_tag_id(value: Any) -> str:
    if not isinstance(value, str) or not value.strip() or value != value.strip():
        raise ValueError("tags must contain non-empty tag id strings")
    if len(value) > TAG_ID_MAX_LENGTH:
        raise ValueError(f"tag id must be at most {TAG_ID_MAX_LENGTH} characters")
    if any(ord(char) < 32 for char in value):
        raise ValueError("tag id contains control characters")
    return value


def validate_tags(value: Any, known: Collection[str] | None = None) -> list[str]:
    """Validate and normalise the optional ``tags`` field of a task."""
    if value is None:
        return []
    if not isinstance(value, list):
        raise ValueError("tags must be a list of tag ids")
    result: list[str] = []
    for raw in value:
        tag_id = _validate_tag_id(raw)
        if known is not None and tag_id not in known:
            raise ValueError(f"tag {tag_id} is not a known Home Assistant tag")
        if tag_id not in result:
            result.append(tag_id)
    return result


def _validate_concrete_risk(value: Any) -> bool:
    if not isinstance(value, bool):
        raise ValueError("concrete_risk must be a boolean")
    return value


def _validate_icon(value: Any, field: str = "icon") -> str | None:
    """Validate an optional display icon (``mdi:<name>``, at most 64 chars)."""
    if value is None:
        return None
    if not isinstance(value, str) or not value:
        raise ValueError(f"{field} must be a non-empty string or null")
    if len(value) > ICON_MAX_LENGTH:
        raise ValueError(f"{field} must be at most {ICON_MAX_LENGTH} characters")
    if not ICON_PATTERN.fullmatch(value):
        raise ValueError(f"{field} must look like mdi:<name>")
    return value


def _validate_color(value: Any, field: str = "color") -> str | None:
    """Validate an optional ``#RRGGBB`` color and normalise it to uppercase."""
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError(f"{field} must be a string or null")
    if not COLOR_PATTERN.fullmatch(value):
        raise ValueError(f"{field} must be #RRGGBB")
    return value.upper()


def _validate_person_entity_id(value: Any, known: Collection[str] | None = None) -> str | None:
    """Validate an optional ``person.*`` entity id, checked against ``known`` ids."""
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError("person_entity_id must be a string or null")
    if not value.startswith(PERSON_ENTITY_PREFIX):
        raise ValueError("person_entity_id must be a person.* entity")
    if not _ENTITY_ID_PATTERN.fullmatch(value):
        raise ValueError("person_entity_id must be a valid domain.object entity id")
    if known is not None and value not in known:
        raise ValueError(f"person_entity_id {value} is not a known Home Assistant entity")
    return value


def _validate_member_name(value: Any) -> str:
    if not isinstance(value, str):
        raise ValueError("member name must be a string")
    name = value.strip()
    if not name:
        raise ValueError("member name must not be empty")
    if len(name) > MEMBER_NAME_MAX_LENGTH:
        raise ValueError(f"member name must be at most {MEMBER_NAME_MAX_LENGTH} characters")
    return name


def _check_member_name_unique(name: str, members: Iterable[dict[str, Any]], *, exclude_id: str | None = None) -> None:
    folded = name.casefold()
    for member in members:
        if member.get("id") == exclude_id or member.get("archived"):
            continue
        if member.get("name") and member["name"].casefold() == folded:
            raise ValueError("member name must be unique among active members")


def _normalise_fields(
    candidate: dict[str, Any],
    provided: Collection[str],
    *,
    area_ids: Collection[str] | None,
    user_ids: Collection[str] | None,
    entity_ids: Collection[str] | None,
    device_ids: Collection[str] | None,
    tag_ids: Collection[str] | None = None,
) -> dict[str, Any]:
    """Validate a merged candidate.

    Registry references (``area_id``, ``assignees``) are checked against the
    known ids only when they are part of ``provided``, so an unrelated edit
    does not fail because an area or user was removed from Home Assistant.
    """
    result = dict(candidate)
    result["title"] = _validate_title(candidate.get("title"))
    result["description"] = _validate_description(candidate.get("description"))
    result["area_id"] = _validate_area_id(
        candidate.get("area_id"), area_ids if "area_id" in provided else None
    )
    result["recurrence"] = validate_recurrence(candidate.get("recurrence"))
    result["trigger"] = validate_trigger(candidate.get("trigger"))
    if (
        result["trigger"] is not None
        and "trigger" in provided
        and entity_ids is not None
        and result["trigger"]["entity_id"] not in entity_ids
    ):
        raise ValueError(f"entity_id {result['trigger']['entity_id']} is not a known Home Assistant entity")
    result["due_at"] = _validate_due_at(candidate.get("due_at"))
    result["advance_notice_days"] = _validate_notice(candidate.get("advance_notice_days"))
    result["grace_days"] = _validate_grace_days(candidate.get("grace_days"))
    result["estimated_minutes"] = _validate_estimated_minutes(candidate.get("estimated_minutes"))
    result["effort"] = _validate_effort(candidate.get("effort"))
    result["assignees"] = _validate_assignees(
        candidate.get("assignees"), user_ids if "assignees" in provided else None
    )
    result["concrete_risk"] = _validate_concrete_risk(candidate.get("concrete_risk"))
    result["icon"] = _validate_icon(candidate.get("icon"))
    result["tags"] = validate_tags(candidate.get("tags"), tag_ids if "tags" in provided else None)
    result["notify"] = validate_notify(
        candidate.get("notify"), device_ids if "notify" in provided else None
    )

    kind = result["recurrence"]["type"]
    notify_allowed = kind == RECURRENCE_TRIGGERED or bool(result["tags"])
    if result["notify"] is not None and not notify_allowed:
        if "notify" in provided:
            raise ValueError("notify is allowed only on triggered tasks or tasks linked to tags")
        # A task that is neither triggered nor tagged loses its notification.
        result["notify"] = None
    if result["trigger"] is not None and kind != RECURRENCE_TRIGGERED:
        raise ValueError("trigger is allowed only on triggered tasks")
    if kind == RECURRENCE_INTERVAL and result["due_at"] is None:
        raise ValueError("due_at is required for interval recurrence")
    if kind == RECURRENCE_TRIGGERED and "due_at" in provided and result["due_at"] is not None:
        raise ValueError("triggered tasks get a due date only when triggered")
    return result


def _reject_unknown_fields(
    payload: Any, label: str, allowed: Collection[str] = EDITABLE_FIELDS
) -> dict[str, Any]:
    if not isinstance(payload, dict):
        raise ValueError(f"{label} must be an object")
    unknown = set(payload) - set(allowed)
    if unknown:
        raise ValueError(f"{label} contains unsupported fields: {', '.join(sorted(unknown))}")
    return payload


# --------------------------------------------------------------------------
# Task construction and mutations
# --------------------------------------------------------------------------


def build_task(
    payload: dict[str, Any],
    *,
    task_id: str,
    now: datetime,
    area_ids: Collection[str] | None = None,
    user_ids: Collection[str] | None = None,
    entity_ids: Collection[str] | None = None,
    device_ids: Collection[str] | None = None,
    tag_ids: Collection[str] | None = None,
) -> dict[str, Any]:
    """Create a validated v2 task from a creation payload.

    ``area_ids`` / ``user_ids`` are the ids known to Home Assistant; ``None``
    skips the existence check (pure unit tests).
    """
    _require_aware(now)
    payload = _reject_unknown_fields(payload, "task")
    if "recurrence" not in payload:
        raise ValueError("recurrence is required")
    candidate = {**deepcopy(_DEFAULTS), **deepcopy(payload)}
    task = _normalise_fields(
        candidate,
        set(payload),
        area_ids=area_ids,
        user_ids=user_ids,
        entity_ids=entity_ids,
        device_ids=device_ids,
        tag_ids=tag_ids,
    )
    anchor = None
    if task["recurrence"]["type"] == RECURRENCE_WEEKLY:
        anchor = _anchor_monday(now)
        if task["due_at"] is None:
            task["due_at"] = iso(next_weekly_occurrence(task["recurrence"], anchor, now))
    stamp = iso(now)
    return {
        "id": task_id,
        **{key: task[key] for key in _FIELD_ORDER},
        "template_id": None,
        "template_revision_seen": None,
        "anchor": anchor,
        "history": [],
        "trigger_state": default_trigger_state(),
        "notify_state": default_notify_state(),
        "done_at": None,
        "created_at": stamp,
        "updated_at": stamp,
    }


def apply_changes(
    task: dict[str, Any],
    changes: dict[str, Any],
    *,
    now: datetime,
    area_ids: Collection[str] | None = None,
    user_ids: Collection[str] | None = None,
    entity_ids: Collection[str] | None = None,
    device_ids: Collection[str] | None = None,
    tag_ids: Collection[str] | None = None,
) -> dict[str, Any]:
    """Return a copy of ``task`` with validated administrator changes applied.

    ``changes`` may also hold ``last_done_at``: it adds a declared history
    entry (see ``declare_last_done``) and, for an ``interval`` task without an
    explicit ``due_at`` in ``changes``, recomputes ``due_at`` from the latest
    completion.
    """
    _require_aware(now)
    changes = _reject_unknown_fields(changes, "changes", UPDATE_FIELDS)
    if not changes:
        raise ValueError("changes must contain at least one field")
    changes = dict(changes)
    last_done = None
    if LAST_DONE_FIELD in changes:
        last_done = validate_last_done_at(changes.pop(LAST_DONE_FIELD), now)
    candidate = {**deepcopy(task), **deepcopy(changes)}
    old_kind = task["recurrence"]["type"]
    recurrence = candidate.get("recurrence")
    new_kind = recurrence.get("type") if isinstance(recurrence, dict) else None
    if new_kind == RECURRENCE_TRIGGERED and old_kind != RECURRENCE_TRIGGERED and "due_at" not in changes:
        # Switching to a triggered task makes it dormant until triggered.
        candidate["due_at"] = None
    if last_done is not None:
        candidate = declare_last_done(candidate, last_done, recompute_due="due_at" not in changes)
    if device_ids is not None:
        # A phone removed since it was chosen must not block an unrelated edit.
        device_ids = set(device_ids) | set((task.get("notify") or {}).get("devices") or [])
    if tag_ids is not None:
        # A tag deleted from Home Assistant since it was linked must not block
        # an unrelated edit; it stays removable.
        tag_ids = set(tag_ids) | set(task.get("tags") or [])
    updated = _normalise_fields(
        candidate,
        set(changes),
        area_ids=area_ids,
        user_ids=user_ids,
        entity_ids=entity_ids,
        device_ids=device_ids,
        tag_ids=tag_ids,
    )
    if "trigger" in changes and updated["trigger"] != task.get("trigger"):
        updated["trigger_state"] = default_trigger_state()
    if updated["recurrence"]["type"] == RECURRENCE_WEEKLY:
        if not updated.get("anchor"):
            updated["anchor"] = _anchor_monday(now)
        if updated["due_at"] is None:
            updated["due_at"] = iso(next_weekly_occurrence(updated["recurrence"], updated["anchor"], now))
    if updated["recurrence"]["type"] != RECURRENCE_ONCE:
        updated["done_at"] = None
    updated["updated_at"] = iso(now)
    return updated



def validate_last_done_at(value: Any, now: datetime) -> datetime:
    """Parse a "last time done" date; a date after ``now`` is refused."""
    _require_aware(now)
    parsed = parse_datetime(value, LAST_DONE_FIELD)
    if parsed > now:
        raise ValueError("last_done_at cannot be in the future")
    return parsed


def latest_completion(task: dict[str, Any]) -> str | None:
    """Latest ``completed_at`` of the history, declared entries included.

    ``postponed`` entries have no ``completed_at`` and are excluded.
    """
    stamps = [
        entry["completed_at"]
        for entry in task.get("history") or []
        if entry.get("kind", HISTORY_KIND_COMPLETED) == HISTORY_KIND_COMPLETED and entry.get("completed_at")
    ]
    if not stamps:
        return None
    return max(stamps, key=lambda stamp: parse_datetime(stamp, "completed_at"))


def measured_history(task: dict[str, Any]) -> list[dict[str, Any]]:
    """Completion entries actually recorded by the integration.

    ``declared`` entries (no duration, no user) and ``postponed`` entries are
    excluded. Use this, never ``history``, for any actual-duration, workload or
    per-person computation.
    """
    return [
        deepcopy(entry)
        for entry in task.get("history") or []
        if entry.get("kind", HISTORY_KIND_COMPLETED) == HISTORY_KIND_COMPLETED and not entry.get("declared")
    ]


def declare_last_done(task: dict[str, Any], done_at: datetime, *, recompute_due: bool = True) -> dict[str, Any]:
    """Return a copy of ``task`` with a declared history entry at ``done_at``.

    The entry is inserted in chronological order (an identical declared entry
    is not duplicated). For an ``interval`` task and ``recompute_due``,
    ``due_at`` becomes the latest completion plus the interval.
    """
    updated = deepcopy(task)
    stamp = iso(done_at)
    history = updated.setdefault("history", [])
    entry = {
        "kind": HISTORY_KIND_COMPLETED,
        "completed_at": stamp,
        "actual_minutes": None,
        "user_id": None,
        "member_id": None,
        "declared": True,
    }
    if entry not in history:
        position = len(history)
        while position > 0 and parse_datetime(history[position - 1]["completed_at"], "completed_at") > done_at:
            position -= 1
        history.insert(position, entry)
    recurrence = updated.get("recurrence")
    if recompute_due and isinstance(recurrence, dict) and recurrence.get("type") == RECURRENCE_INTERVAL:
        days = recurrence.get("days")
        if _is_int(days) and days >= 1:
            latest = parse_datetime(latest_completion(updated), "completed_at")
            updated["due_at"] = iso(latest + timedelta(days=days))
    return updated


def apply_completion(
    task: dict[str, Any],
    *,
    now: datetime,
    user_id: str | None,
    actual_minutes: Any = None,
    member_id: str | None = None,
) -> dict[str, Any]:
    """Return a copy of ``task`` after one completion by ``user_id``."""
    _require_aware(now)
    minutes = validate_actual_minutes(actual_minutes)
    if user_id is not None and (not isinstance(user_id, str) or not user_id):
        raise ValueError("user_id must be a non-empty string or null")
    if member_id is not None and (not isinstance(member_id, str) or not member_id):
        raise ValueError("member_id must be a non-empty string or null")
    if task_status(task, now) == STATUS_DONE:
        raise ValueError("task is already done")
    updated = deepcopy(task)
    stamp = iso(now)
    updated["history"].append(
        {
            "kind": HISTORY_KIND_COMPLETED,
            "completed_at": stamp,
            "actual_minutes": minutes,
            "user_id": user_id,
            "member_id": member_id,
            "declared": False,
        }
    )
    recurrence = updated["recurrence"]
    if recurrence["type"] == RECURRENCE_INTERVAL:
        updated["due_at"] = iso(now + timedelta(days=recurrence["days"]))
    elif recurrence["type"] == RECURRENCE_WEEKLY:
        current_due = parse_datetime(updated["due_at"]).astimezone(now.tzinfo)
        candidate = next_weekly_occurrence(recurrence, updated["anchor"], current_due, strict=True)
        if candidate < now:
            candidate = next_weekly_occurrence(recurrence, updated["anchor"], now, strict=True)
        updated["due_at"] = iso(candidate)
    elif recurrence["type"] == RECURRENCE_ONCE:
        updated["done_at"] = stamp
    else:
        updated["due_at"] = None
    updated["updated_at"] = stamp
    return updated


def apply_trigger(task: dict[str, Any], *, now: datetime) -> dict[str, Any]:
    """Return a copy of a triggered task made due now.

    Triggering an already pending task keeps its original due date so that
    repeated triggers do not hide how long it has been waiting.
    """
    _require_aware(now)
    if task["recurrence"]["type"] != RECURRENCE_TRIGGERED:
        raise ValueError("only triggered tasks can be triggered")
    updated = deepcopy(task)
    if updated["due_at"] is None:
        updated["due_at"] = iso(now)
        updated["updated_at"] = iso(now)
    return updated


def apply_postpone(
    task: dict[str, Any],
    *,
    now: datetime,
    until: Any,
    member_id: str | None,
    user_id: str | None,
) -> dict[str, Any]:
    """Return a copy of ``task`` postponed until ``until`` (U5).

    ``until`` must be strictly after ``now`` and at most 365 days later. For a
    ``weekly`` task it must not be later than the occurrence following the
    current due date. A dormant ``triggered`` task or a ``once`` task without a
    due date cannot be postponed. A ``postponed`` history entry is added and is
    never counted as a completion.
    """
    _require_aware(now)
    if user_id is not None and (not isinstance(user_id, str) or not user_id):
        raise ValueError("user_id must be a non-empty string or null")
    if member_id is not None and (not isinstance(member_id, str) or not member_id):
        raise ValueError("member_id must be a non-empty string or null")
    until_dt = parse_until(until, now)
    if until_dt <= now:
        raise ValueError("until must be strictly after now")
    if until_dt > now + timedelta(days=POSTPONE_MAX_DAYS):
        raise ValueError(f"until must be at most {POSTPONE_MAX_DAYS} days in the future")
    kind = task["recurrence"]["type"]
    if kind == RECURRENCE_TRIGGERED and task.get("due_at") is None:
        raise ValueError("a dormant triggered task cannot be postponed")
    if kind == RECURRENCE_ONCE and task.get("due_at") is None:
        raise ValueError("a once task without a due date cannot be postponed")
    if kind == RECURRENCE_WEEKLY:
        current_due = parse_datetime(task["due_at"]).astimezone(now.tzinfo)
        next_occurrence = next_weekly_occurrence(task["recurrence"], task["anchor"], current_due, strict=True)
        if until_dt > next_occurrence:
            raise ValueError("until must not be later than the next weekly occurrence")
    updated = deepcopy(task)
    from_due = updated.get("due_at")
    updated["due_at"] = iso(until_dt)
    updated["history"].append(
        {
            "kind": HISTORY_KIND_POSTPONED,
            "at": iso(now),
            "from_due": from_due,
            "to_due": iso(until_dt),
            "member_id": member_id,
            "user_id": user_id,
        }
    )
    updated["updated_at"] = iso(now)
    return updated


# --------------------------------------------------------------------------
# Status, projection and ordering
# --------------------------------------------------------------------------


def late_at(task: dict[str, Any]) -> str | None:
    """ISO timestamp of the end of the ideal window (``due_at + grace_days``)."""
    if task.get("due_at") is None:
        return None
    return iso(parse_datetime(task["due_at"]) + timedelta(days=task.get("grace_days", 0)))


def task_status(task: dict[str, Any], now: datetime) -> str:
    """Compute the display status of a task at ``now``."""
    _require_aware(now)
    kind = task["recurrence"]["type"]
    if kind == RECURRENCE_ONCE and task.get("done_at"):
        return STATUS_DONE
    if task.get("due_at") is None:
        return STATUS_DORMANT if kind == RECURRENCE_TRIGGERED else STATUS_UNSCHEDULED
    due = parse_datetime(task["due_at"])
    days_until = (_local_date(due, now) - now.date()).days
    if days_until > 0:
        if days_until <= task["advance_notice_days"]:
            return STATUS_UPCOMING
        return STATUS_SCHEDULED
    if days_until == 0:
        return STATUS_DUE_TODAY
    # Past the due date: still "due" within the ideal window, then "overdue".
    if now.date() <= _local_date(due + timedelta(days=task.get("grace_days", 0)), now):
        return STATUS_DUE
    return STATUS_OVERDUE


def days_overdue(task: dict[str, Any], now: datetime) -> int:
    """Whole calendar days a task is late, counted from the end of the ideal window."""
    if task.get("due_at") is None:
        return 0
    late = parse_datetime(task["due_at"]) + timedelta(days=task.get("grace_days", 0))
    return max(0, (now.date() - _local_date(late, now)).days)


def overdue_ratio(task: dict[str, Any], now: datetime) -> float:
    """Lateness relative to the task frequency (days late / period in days)."""
    return days_overdue(task, now) / recurrence_period_days(task["recurrence"])


def display_icon(
    task: dict[str, Any],
    template: dict[str, Any] | None = None,
    area_icons: Mapping[str, str] | None = None,
) -> str:
    """Resolve the display icon of a task (U2).

    Priority: the task's own ``icon``, then the linked template's ``icon``,
    then the Home Assistant area icon, then ``mdi:broom``.
    """
    if task.get("icon"):
        return task["icon"]
    if template and template.get("icon"):
        return template["icon"]
    area_id = task.get("area_id")
    if area_id and area_icons and area_icons.get(area_id):
        return area_icons[area_id]
    return DEFAULT_TASK_ICON


def present(
    task: dict[str, Any],
    now: datetime,
    templates: Mapping[str, dict[str, Any]] | None = None,
    area_icons: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    """Return the API projection of a stored task.

    ``templates`` maps catalog template ids to templates (retired included);
    it is used to compute ``frequency_proposal`` and ``display_icon``.
    ``area_icons`` maps ``area_id`` to the Home Assistant area icon.
    """
    item = deepcopy(task)
    item.setdefault("template_id", None)
    item.setdefault("template_revision_seen", None)
    item.setdefault("anchor", None)
    item.setdefault("trigger", None)
    item.setdefault("icon", None)
    item.setdefault("grace_days", 0)
    item.setdefault("tags", [])
    item.setdefault("notify", None)
    item.pop("notify_state", None)
    if task.get("recurrence", {}).get("type") == RECURRENCE_TRIGGERED:
        item["trigger_state"] = public_trigger_state(task.get("trigger_state"))
    else:
        item.pop("trigger_state", None)
    history: list[dict[str, Any]] = []
    for entry in item.get("history") or []:
        projected = deepcopy(entry)
        if projected.get("kind") == HISTORY_KIND_POSTPONED:
            history.append(projected)
        else:
            projected.setdefault("kind", HISTORY_KIND_COMPLETED)
            projected.setdefault("member_id", None)
            projected.setdefault("declared", False)
            history.append(projected)
    item["history"] = history
    item["status"] = task_status(task, now)
    item["last_completed_at"] = latest_completion(task)
    template = (templates or {}).get(task.get("template_id") or "")
    item["frequency_proposal"] = frequency_proposal(task, template)
    item["display_icon"] = display_icon(task, template, area_icons)
    item["late_at"] = late_at(task)
    return item


# --------------------------------------------------------------------------
# Catalog templates: activation and frequency proposals
# --------------------------------------------------------------------------


def frequency_proposal(task: dict[str, Any], template: dict[str, Any] | None) -> dict[str, int] | None:
    """Return ``{"template_revision", "recommended_days"}`` when the template recommends a new frequency.

    A proposal exists only for an ``interval`` task linked to an ``interval``
    template whose ``revision`` is newer than ``template_revision_seen`` and
    whose recommended days differ from the task's days. Accepting or
    dismissing it records the revision as seen, so it is offered once.
    """
    if template is None or task.get("template_id") != template.get("id"):
        return None
    recurrence = task.get("recurrence") or {}
    recommended = (template.get("defaults") or {}).get("recurrence") or {}
    if recurrence.get("type") != RECURRENCE_INTERVAL or recommended.get("type") != RECURRENCE_INTERVAL:
        return None
    revision = template.get("revision")
    seen = task.get("template_revision_seen") or 0
    if not _is_int(revision) or revision <= seen or recommended.get("days") == recurrence.get("days"):
        return None
    return {"template_revision": revision, "recommended_days": recommended["days"]}


def apply_frequency_decision(
    task: dict[str, Any], template: dict[str, Any] | None, *, accept: Any, now: datetime
) -> dict[str, Any]:
    """Accept or dismiss the current frequency proposal of ``task``.

    Both record the template revision as seen. Accepting sets the interval
    to the recommended days and, when the task has a completion, recomputes
    ``due_at`` as the latest completion plus the new interval; without a
    completion the due date is kept.
    """
    _require_aware(now)
    if not isinstance(accept, bool):
        raise ValueError("accept must be a boolean")
    proposal = frequency_proposal(task, template)
    if proposal is None:
        raise ValueError("task has no frequency proposal")
    updated = deepcopy(task)
    updated["template_revision_seen"] = proposal["template_revision"]
    if accept:
        days = proposal["recommended_days"]
        updated["recurrence"] = {"type": RECURRENCE_INTERVAL, "days": days}
        latest = latest_completion(updated)
        if latest is not None:
            updated["due_at"] = iso(parse_datetime(latest, "completed_at") + timedelta(days=days))
    updated["updated_at"] = iso(now)
    return updated


def activate_template(
    template: dict[str, Any] | None,
    item: Any,
    *,
    task_id: str,
    now: datetime,
    area_ids: Collection[str] | None = None,
    user_ids: Collection[str] | None = None,
    entity_ids: Collection[str] | None = None,
    device_ids: Collection[str] | None = None,
    tag_ids: Collection[str] | None = None,
) -> dict[str, Any]:
    """Create a task from a catalog template and one activation item.

    ``template`` is the template resolved in the activation language (``None``
    when unknown). Retired templates cannot be activated. The item may set
    ``area_id``, ``due_at``, ``last_done_at``, ``recurrence_days`` (interval
    templates only), ``title``, ``estimated_minutes`` and ``assignees``.

    Default ``due_at`` for an ``interval`` template when the item gives none:
    ``last_done_at + days`` when ``last_done_at`` is given (possibly in the
    past), otherwise now for a ``concrete_risk`` template, otherwise now plus
    ``days``. ``once`` templates get no default due date and ``triggered``
    templates stay dormant.
    """
    _require_aware(now)
    item = _reject_unknown_fields(item, "activation item", ACTIVATION_FIELDS)
    template_id = item.get("template_id")
    if not isinstance(template_id, str) or not template_id:
        raise ValueError("template_id is required")
    if template is None or template.get("id") != template_id:
        raise ValueError(f"template {template_id} is not in the catalog")
    if template.get("retired"):
        raise ValueError(f"template {template_id} is retired and cannot be activated")
    defaults = template["defaults"]
    recurrence = deepcopy(defaults["recurrence"])
    if "recurrence_days" in item:
        if recurrence["type"] != RECURRENCE_INTERVAL:
            raise ValueError("recurrence_days applies only to interval templates")
        recurrence = validate_recurrence({"type": RECURRENCE_INTERVAL, "days": item["recurrence_days"]})
    if "recurrence" in item:
        if recurrence["type"] != RECURRENCE_WEEKLY:
            raise ValueError("recurrence applies only to weekly templates")
        item_recurrence = item["recurrence"]
        if not isinstance(item_recurrence, dict):
            raise ValueError("recurrence must be an object")
        unknown = set(item_recurrence) - {"weekdays", "every_weeks", "time"}
        if unknown:
            raise ValueError(f"recurrence contains unsupported fields: {', '.join(sorted(unknown))}")
        merged: dict[str, Any] = {"type": RECURRENCE_WEEKLY}
        for key in ("weekdays", "every_weeks", "time"):
            if key in item_recurrence:
                merged[key] = item_recurrence[key]
            elif key in recurrence:
                merged[key] = recurrence[key]
        recurrence = validate_recurrence(merged)
    if recurrence["type"] == RECURRENCE_WEEKLY:
        recurrence = validate_recurrence(recurrence)
    last_done = validate_last_done_at(item["last_done_at"], now) if "last_done_at" in item else None

    payload: dict[str, Any] = {
        "title": item.get("title", defaults["title"]),
        "description": defaults.get("description"),
        "recurrence": recurrence,
        "advance_notice_days": defaults["advance_notice_days"],
        "estimated_minutes": item.get("estimated_minutes", defaults["estimated_minutes"]),
        "effort": defaults["effort"],
        "concrete_risk": defaults["concrete_risk"],
    }
    for key in ("area_id", "assignees", "due_at", "trigger", "icon"):
        if key in item:
            payload[key] = item[key]
    if "grace_days" in item:
        payload["grace_days"] = item["grace_days"]
    elif recurrence["type"] == RECURRENCE_INTERVAL:
        frequency = template.get("frequency") or {}
        max_days = frequency.get("max_days")
        if _is_int(max_days):
            payload["grace_days"] = max(0, max_days - recurrence["days"])
    if recurrence["type"] == RECURRENCE_INTERVAL and payload.get("due_at") is None:
        if last_done is not None:
            payload["due_at"] = iso(last_done + timedelta(days=recurrence["days"]))
        elif defaults["concrete_risk"]:
            payload["due_at"] = iso(now)
        else:
            payload["due_at"] = iso(now + timedelta(days=recurrence["days"]))
    elif recurrence["type"] == RECURRENCE_WEEKLY and payload.get("due_at") is None:
        payload["due_at"] = iso(next_weekly_occurrence(recurrence, _anchor_monday(now), now))
    task = build_task(
        payload,
        task_id=task_id,
        now=now,
        area_ids=area_ids,
        user_ids=user_ids,
        entity_ids=entity_ids,
        device_ids=device_ids,
        tag_ids=tag_ids,
    )
    task["template_id"] = template_id
    task["template_revision_seen"] = template["revision"]
    if last_done is not None:
        task = declare_last_done(task, last_done, recompute_due=False)
    return task


def template_activations(tasks: Iterable[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    """Existing tasks per template id: ``{template_id: [{"task_id", "area_id"}, ...]}``."""
    result: dict[str, list[dict[str, Any]]] = {}
    for task in tasks:
        template_id = task.get("template_id")
        if template_id:
            result.setdefault(template_id, []).append({"task_id": task["id"], "area_id": task.get("area_id")})
    return result


def _due_key(item: dict[str, Any]) -> tuple[int, float]:
    if item.get("due_at") is None:
        return (1, 0.0)
    return (0, parse_datetime(item["due_at"]).timestamp())


def _computed_key(item: dict[str, Any], now: datetime) -> tuple:
    status = item["status"]
    title = item["title"].casefold()
    if item["concrete_risk"] and status in (STATUS_OVERDUE, STATUS_DUE_TODAY, STATUS_DUE):
        return (0, -overdue_ratio(item, now), (0, 0.0), title)
    if status == STATUS_OVERDUE:
        return (1, -overdue_ratio(item, now), (0, 0.0), title)
    if status == STATUS_DUE_TODAY:
        return (2, 0.0, (0, 0.0), title)
    if status == STATUS_DUE:
        return (3, 0.0, _due_key(item), title)
    estimated = item.get("estimated_minutes")
    if status == STATUS_UPCOMING and estimated is not None and estimated <= SHORT_TASK_MINUTES:
        return (4, 0.0, _due_key(item), title)
    if status == STATUS_DORMANT:
        return (6, 0.0, (0, 0.0), title)
    if status == STATUS_DONE:
        return (7, 0.0, (0, 0.0), title)
    return (5, 0.0, _due_key(item), title)


def sort_tasks(items: Iterable[dict[str, Any]], sort: str, now: datetime) -> list[dict[str, Any]]:
    """Sort presented tasks (each must carry ``status``)."""
    items = list(items)
    if sort == SORT_COMPUTED:
        return sorted(items, key=lambda item: _computed_key(item, now))
    if sort == SORT_DUE:
        return sorted(
            items,
            key=lambda item: (item["status"] == STATUS_DONE, _due_key(item), item["title"].casefold()),
        )
    raise ValueError("sort must be computed or due")


def list_tasks(
    tasks: Iterable[dict[str, Any]],
    *,
    now: datetime,
    status: str = "all",
    sort: str = SORT_COMPUTED,
    templates: Mapping[str, dict[str, Any]] | None = None,
    area_icons: Mapping[str, str] | None = None,
) -> list[dict[str, Any]]:
    """Filter and order stored tasks for the list API.

    ``all`` returns every task except ``done`` ones; any other value returns
    only tasks with that status.
    """
    _require_aware(now)
    if status not in LIST_STATUSES:
        raise ValueError(f"status must be one of {', '.join(LIST_STATUSES)}")
    items = [present(task, now, templates, area_icons) for task in tasks]
    if status == "all":
        items = [item for item in items if item["status"] != STATUS_DONE]
    else:
        items = [item for item in items if item["status"] == status]
    return sort_tasks(items, sort, now)


# --------------------------------------------------------------------------
# Due-tasks sensor projection
# --------------------------------------------------------------------------

DUE_STATUSES = (STATUS_OVERDUE, STATUS_DUE_TODAY, STATUS_DUE)
SUMMARY_STATUSES = (STATUS_OVERDUE, STATUS_DUE_TODAY, STATUS_DUE, STATUS_UPCOMING)
SUMMARY_LIMIT = 3
SUMMARY_FIELDS = ("id", "title", "status", "due_at", "area_id", "estimated_minutes", "concrete_risk")


def due_summary(
    tasks: Iterable[dict[str, Any]],
    *,
    now: datetime,
    limit: int = SUMMARY_LIMIT,
) -> dict[str, Any]:
    """Compute the due-tasks sensor from stored tasks.

    ``count`` is the number of ``overdue``, ``due_today`` and ``due`` tasks.
    ``tasks`` holds the first ``limit`` tasks of the computed order whose status
    is ``overdue``, ``due_today``, ``due`` or ``upcoming``, reduced to
    ``SUMMARY_FIELDS``.
    """
    items = list_tasks(tasks, now=now, status="all", sort=SORT_COMPUTED)
    count = sum(1 for item in items if item["status"] in DUE_STATUSES)
    selected = [item for item in items if item["status"] in SUMMARY_STATUSES][: max(0, limit)]
    return {
        "count": count,
        "tasks": [{field: item.get(field) for field in SUMMARY_FIELDS} for item in selected],
    }


# --------------------------------------------------------------------------
# Household members (U1)
# --------------------------------------------------------------------------


def active_member_ids(members: Iterable[dict[str, Any]]) -> list[str]:
    """Ids of the non-archived members."""
    return [member["id"] for member in members if not member.get("archived")]


def resolve_member_id(members: Iterable[dict[str, Any]], member_id: Any, *, required: bool = True) -> str | None:
    """Resolve and validate a ``member_id`` for a completion or a postpone.

    When ``required`` and at least one active member exists, ``member_id`` must
    name an active member. When no member is active, ``None`` is accepted for
    backwards compatibility. A provided ``member_id`` that does not name an
    active member is always refused.
    """
    active = active_member_ids(members)
    if member_id is None:
        if required and active:
            raise ValueError("member_id is required when household members exist")
        return None
    if not isinstance(member_id, str) or member_id not in active:
        raise ValueError("member_id must be an active household member")
    return member_id


def build_member(
    payload: dict[str, Any],
    *,
    member_id: str,
    members: Iterable[dict[str, Any]] | None = None,
    person_entity_ids: Collection[str] | None = None,
) -> dict[str, Any]:
    """Validate and build a new (active) household member."""
    members = list(members or [])
    if not isinstance(payload, dict):
        raise ValueError("member must be an object")
    unknown = set(payload) - {"name", "icon", "color", "person_entity_id"}
    if unknown:
        raise ValueError(f"member contains unsupported fields: {', '.join(sorted(unknown))}")
    if "name" not in payload:
        raise ValueError("member name is required")
    if len(active_member_ids(members)) >= MEMBER_MAX_ACTIVE:
        raise ValueError(f"at most {MEMBER_MAX_ACTIVE} active members are allowed")
    name = _validate_member_name(payload["name"])
    _check_member_name_unique(name, members)
    return {
        "id": member_id,
        "name": name,
        "icon": _validate_icon(payload.get("icon")),
        "color": _validate_color(payload.get("color")),
        "person_entity_id": _validate_person_entity_id(payload.get("person_entity_id"), person_entity_ids),
        "archived": False,
    }


def apply_member_changes(
    member: dict[str, Any],
    changes: dict[str, Any],
    *,
    members: Iterable[dict[str, Any]] | None = None,
    person_entity_ids: Collection[str] | None = None,
) -> dict[str, Any]:
    """Return a copy of ``member`` with validated changes applied (never ``archived``)."""
    members = list(members or [])
    if not isinstance(changes, dict):
        raise ValueError("member changes must be an object")
    unknown = set(changes) - {"name", "icon", "color", "person_entity_id"}
    if unknown:
        raise ValueError(f"member changes contain unsupported fields: {', '.join(sorted(unknown))}")
    if not changes:
        raise ValueError("member changes must contain at least one field")
    updated = dict(member)
    if "name" in changes:
        name = _validate_member_name(changes["name"])
        _check_member_name_unique(name, members, exclude_id=member.get("id"))
        updated["name"] = name
    if "icon" in changes:
        updated["icon"] = _validate_icon(changes["icon"])
    if "color" in changes:
        updated["color"] = _validate_color(changes["color"])
    if "person_entity_id" in changes:
        updated["person_entity_id"] = _validate_person_entity_id(changes["person_entity_id"], person_entity_ids)
    return updated


def archive_member(member: dict[str, Any]) -> dict[str, Any]:
    """Return a copy of ``member`` archived (never deleted)."""
    updated = dict(member)
    updated["archived"] = True
    return updated


def validate_stored_member(member: Any) -> None:
    """Validate one member read from ``.storage``; raise ``ValueError`` on corruption (S2)."""
    if not isinstance(member, dict) or not isinstance(member.get("id"), str):
        raise ValueError("Stored member is invalid")
    _validate_member_name(member.get("name"))
    if member.get("icon") is not None:
        _validate_icon(member.get("icon"))
    if member.get("color") is not None:
        _validate_color(member.get("color"))
    if member.get("person_entity_id") is not None:
        _validate_person_entity_id(member.get("person_entity_id"))
    if not isinstance(member.get("archived", False), bool):
        raise ValueError("Stored member archived flag is invalid")


# --------------------------------------------------------------------------
# Undo snapshots (U4)
# --------------------------------------------------------------------------


def make_undo_snapshot(
    task_before: dict[str, Any],
    task_after: dict[str, Any],
    *,
    token: str,
    user_id: str | None,
    last_member_id_before: str | None,
    now: datetime,
) -> dict[str, Any]:
    """Build the in-memory snapshot used to undo one completion or postpone."""
    _require_aware(now)
    return {
        "token": token,
        "task_id": task_before["id"],
        "task_before": deepcopy(task_before),
        "updated_at": task_after.get("updated_at"),
        "user_id": user_id,
        "last_member_id_before": last_member_id_before,
        "expires_at": iso(now + timedelta(seconds=UNDO_TTL_SECONDS)),
    }


def apply_undo(task: dict[str, Any], snapshot: dict[str, Any], *, now: datetime) -> dict[str, Any]:
    """Restore the pre-action state of ``task`` from ``snapshot``.

    Refused when the snapshot expired or the task changed since the action
    (compared by ``updated_at``).
    """
    _require_aware(now)
    expires_at = snapshot.get("expires_at")
    if expires_at is not None and now > parse_datetime(expires_at, "undo expiry"):
        raise ValueError("undo token has expired")
    if task.get("updated_at") != snapshot.get("updated_at"):
        raise ValueError("task changed since the action")
    return deepcopy(snapshot["task_before"])


class UndoRegistry:
    """Pure in-memory registry of undo snapshots (no Home Assistant, no I/O).

    Each token is single-use. Expired tokens are purged lazily on record and on
    pop, so no blocking timer is needed (A11, A16).
    """

    def __init__(self) -> None:
        self._snapshots: dict[str, dict[str, Any]] = {}

    def record(self, snapshot: dict[str, Any]) -> None:
        self._snapshots[snapshot["token"]] = snapshot

    def author(self, token: str) -> str | None:
        """Return the user who performed the action, or raise ``KeyError``."""
        snapshot = self._snapshots.get(token)
        if snapshot is None:
            raise KeyError(token)
        return snapshot["user_id"]

    def purge_expired(self, now: datetime) -> None:
        for token in list(self._snapshots):
            snapshot = self._snapshots[token]
            expires_at = snapshot.get("expires_at")
            if expires_at is None:
                continue
            try:
                if now > parse_datetime(expires_at, "undo expiry"):
                    del self._snapshots[token]
            except ValueError:
                del self._snapshots[token]

    def pop(self, token: str, *, now: datetime) -> dict[str, Any]:
        """Remove and return the snapshot; a missing or expired token raises."""
        self.purge_expired(now)
        snapshot = self._snapshots.get(token)
        if snapshot is None:
            raise ValueError("undo token is unknown or already used")
        del self._snapshots[token]
        return snapshot


def can_undo(snapshot: dict[str, Any], user_id: str | None, is_admin: bool) -> bool:
    """Whether ``user_id`` may undo the action behind ``snapshot`` (S14)."""
    return bool(is_admin) or snapshot.get("user_id") == user_id


# --------------------------------------------------------------------------
# Notifications
# --------------------------------------------------------------------------


def _validate_notify_text(value: Any, field: str, max_length: int) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError(f"{field} must be a string or null")
    text = value.strip()
    if len(text) > max_length:
        raise ValueError(f"{field} must be at most {max_length} characters")
    return text or None


def _validate_device_ids(value: Any, field: str, known: Collection[str] | None = None) -> list[str]:
    if not isinstance(value, list):
        raise ValueError(f"{field} must be a list of device ids")
    result: list[str] = []
    for device_id in value:
        if not isinstance(device_id, str) or not _DEVICE_ID_PATTERN.fullmatch(device_id):
            raise ValueError(f"{field} must contain device id strings")
        if known is not None and device_id not in known:
            raise ValueError(f"device {device_id} is not a Home Assistant mobile app device")
        if device_id not in result:
            result.append(device_id)
    if len(result) > NOTIFY_MAX_DEVICES:
        raise ValueError(f"{field} must contain at most {NOTIFY_MAX_DEVICES} devices")
    return result


def validate_notify(value: Any, device_ids: Collection[str] | None = None) -> dict[str, Any] | None:
    """Validate and normalise the optional ``notify`` field of a task (S17).

    ``None`` means disabled. A ``null`` override inherits the integration
    option. ``device_ids`` are the known mobile app devices (``None`` skips the
    existence check).
    """
    if value is None:
        return None
    keys = {"enabled", "devices", "title", "message", "channel", "home_only"}
    if not isinstance(value, dict) or set(value) - keys:
        raise ValueError("notify accepts only enabled, devices, title, message, channel and home_only")
    if not isinstance(value.get("enabled"), bool):
        raise ValueError("notify.enabled must be a boolean")
    home_only = value.get("home_only")
    if home_only is not None and not isinstance(home_only, bool):
        raise ValueError("notify.home_only must be a boolean or null")
    devices = value.get("devices")
    if devices is not None:
        devices = _validate_device_ids(devices, "notify.devices", device_ids) or None
    message = _validate_notify_text(value.get("message"), "notify.message", NOTIFY_MESSAGE_MAX_LENGTH)
    if message is not None:
        folded = message.casefold()
        if folded in _NOTIFY_COMMANDS or folded.startswith(NOTIFY_COMMAND_PREFIX):
            raise ValueError("notify.message cannot be a companion app command")
    return {
        "enabled": value["enabled"],
        "devices": devices,
        "title": _validate_notify_text(value.get("title"), "notify.title", NOTIFY_TITLE_MAX_LENGTH),
        "message": message,
        "channel": _validate_notify_text(value.get("channel"), "notify.channel", NOTIFY_CHANNEL_MAX_LENGTH),
        "home_only": home_only,
    }


def validate_notify_options(options: Mapping[str, Any]) -> dict[str, Any]:
    """Normalise the notification options of the config entry, defaults applied.

    Raises ``ValueError`` whose message is the faulty option key, so the
    options flow can attach the error to its field. Times accept ``HH:MM`` or
    ``HH:MM:SS`` (the Home Assistant time selector) and keep ``HH:MM``.
    """
    result: dict[str, Any] = {}
    try:
        result["notify_devices"] = _validate_device_ids(
            list(options.get("notify_devices") or []), "notify_devices"
        )
    except ValueError:
        raise ValueError("notify_devices") from None
    for key, default in (("notify_window_enabled", True), ("notify_home_only", False)):
        value = options.get(key, default)
        if not isinstance(value, bool):
            raise ValueError(key)
        result[key] = value
    for key, default in zip(("notify_window_start", "notify_window_end"), NOTIFY_DEFAULT_WINDOW):
        value = options.get(key, default)
        if isinstance(value, str) and re.fullmatch(r"\d\d:\d\d:[0-5]\d", value):
            value = value[:5]
        if not isinstance(value, str) or not _TIME_PATTERN.fullmatch(value):
            raise ValueError(key)
        result[key] = value
    try:
        channel = _validate_notify_text(options.get("notify_channel"), "notify_channel", NOTIFY_CHANNEL_MAX_LENGTH)
    except ValueError:
        raise ValueError("notify_channel") from None
    result["notify_channel"] = channel or NOTIFY_DEFAULT_CHANNEL
    reminder = options.get(NOTIFY_REMINDER_TIME_KEY, options.get("reminder_time", NOTIFY_DEFAULT_REMINDER_TIME))
    if isinstance(reminder, str) and re.fullmatch(r"\d\d:\d\d:[0-5]\d", reminder):
        reminder = reminder[:5]
    if not isinstance(reminder, str) or not _TIME_PATTERN.fullmatch(reminder):
        raise ValueError(NOTIFY_REMINDER_TIME_KEY)
    result[NOTIFY_REMINDER_TIME_KEY] = reminder
    return result


def reminder_clock(options: Mapping[str, Any]) -> tuple[int, int]:
    """Hour and minute of the global daily tag reminder."""
    return _parse_time(options[NOTIFY_REMINDER_TIME_KEY], NOTIFY_REMINDER_TIME_KEY)


def in_notify_window(moment: datetime, options: Mapping[str, Any]) -> bool:
    """Whether the local time of ``moment`` is inside ``[start, end)``.

    A start after the end wraps past midnight; equal values mean all day.
    """
    if not options["notify_window_enabled"]:
        return True
    start = _parse_time(options["notify_window_start"])
    end = _parse_time(options["notify_window_end"])
    current = (moment.hour, moment.minute)
    if start == end:
        return True
    if start < end:
        return start <= current < end
    return current >= start or current < end


def default_notify_state() -> dict[str, Any]:
    """``due_at``: the due date already handled; ``sent_to``: phones to clear."""
    return {"due_at": None, "sent_to": []}


def notify_enabled(task: Mapping[str, Any]) -> bool:
    """Whether notifications are enabled on a task that may carry them.

    A task may configure notifications when it is ``triggered`` or linked to
    at least one NFC tag (B13).
    """
    return (
        (task["recurrence"]["type"] == RECURRENCE_TRIGGERED or bool(task.get("tags")))
        and bool((task.get("notify") or {}).get("enabled"))
    )


def tag_notifications_enabled(task: Mapping[str, Any]) -> bool:
    """Whether a task linked to at least one tag has its reminder enabled."""
    return bool(task.get("tags")) and bool((task.get("notify") or {}).get("enabled"))


def due_reached(task: Mapping[str, Any], now: datetime) -> bool:
    """Whether the due date of an unfinished task has been reached."""
    if task.get("done_at") and task["recurrence"]["type"] == RECURRENCE_ONCE:
        return False
    return task.get("due_at") is not None and parse_datetime(task["due_at"]) <= now


def plan_notifications(
    before: Mapping[str, Mapping[str, Any]], tasks: Iterable[Mapping[str, Any]], now: datetime
) -> tuple[dict[str, dict[str, Any]], list[str], list[tuple[str, list[str]]]]:
    """Decide what to notify after a change; return ``(states, send, clear)``.

    ``before`` maps task ids to the tasks as they were before the change.
    ``states`` holds the ``notify_state`` to store, ``send`` the task ids that
    were just triggered and ``clear`` the ``(task_id, device_ids)``
    notifications to remove.

    Only a triggered task going from dormant (no due date) to due notifies,
    once per due date. Nothing is sent when a date is simply reached.
    """
    _require_aware(now)
    states: dict[str, dict[str, Any]] = {}
    send: list[str] = []
    clear: list[tuple[str, list[str]]] = []
    seen: set[str] = set()
    for task in tasks:
        task_id = task["id"]
        seen.add(task_id)
        state = task.get("notify_state") or default_notify_state()
        if not due_reached(task, now):
            if state["sent_to"]:
                clear.append((task_id, list(state["sent_to"])))
                states[task_id] = {**state, "sent_to": []}
            continue
        old = before.get(task_id)
        if (
            old is None
            or old.get("due_at") is not None
            or state["due_at"] == task["due_at"]
            or task["recurrence"]["type"] != RECURRENCE_TRIGGERED
            or not notify_enabled(task)
        ):
            continue
        states[task_id] = {"due_at": task["due_at"], "sent_to": list(state["sent_to"])}
        send.append(task_id)
    for task_id, old in before.items():
        sent_to = (old.get("notify_state") or {}).get("sent_to")
        if task_id not in seen and sent_to:
            clear.append((task_id, list(sent_to)))
    return states, send, clear


def plain_text(value: str) -> str:
    """Make a text that a Jinja-rendering notify service returns unchanged.

    Home Assistant renders ``title`` and ``message`` of legacy notify services
    as templates. A zero-width space between the two characters of every
    opening delimiter keeps the text visible and leaves nothing to render.
    """
    return re.sub(r"\{(?=[{%#])", "{\u200b", value)


def notification_tag(task_id: str) -> str:
    return f"{NOTIFY_TAG_PREFIX}{task_id}"


def notification_payload(
    task: Mapping[str, Any], options: Mapping[str, Any], *, language: str, icon: str
) -> dict[str, Any]:
    """Service data announcing that ``task`` is due."""
    notify = task.get("notify") or {}
    default_message = NOTIFY_DEFAULT_MESSAGES["fr" if language.lower().startswith("fr") else "en"]
    return {
        "title": plain_text(notify.get("title") or task["title"]),
        "message": plain_text(notify.get("message") or default_message),
        "data": {
            "tag": notification_tag(task["id"]),
            "channel": plain_text(notify.get("channel") or options["notify_channel"]),
            "notification_icon": icon,
            "sticky": "true",
        },
    }


def clear_payload(task_id: str) -> dict[str, Any]:
    """Service data removing the notification of a task from a phone."""
    return {"message": "clear_notification", "data": {"tag": notification_tag(task_id)}}


def _french(language: str) -> bool:
    return str(language or "").lower().startswith("fr")


def scan_is_duplicate(last_scan: Any, now: datetime) -> bool:
    """Whether ``now`` is within 60 seconds of ``last_scan`` (B9)."""
    _require_aware(now)
    if last_scan is None:
        return False
    previous = parse_datetime(last_scan, "last_scan") if isinstance(last_scan, str) else last_scan
    if not isinstance(previous, datetime):
        return False
    if previous.tzinfo is None:
        return False
    return (now - previous).total_seconds() < SCAN_DEDUP_SECONDS


def record_tag_scan(
    last_scans: dict[str, Any], tag_id: str, *, linked: bool, now: datetime
) -> bool:
    """Update the in-memory anti-double-scan guard; return whether to process.

    Entries older than 60 seconds are purged on every scan. Unknown tags (not
    linked to any task) are never remembered, so a stream of unknown tags
    cannot grow the guard. A linked tag scanned again within 60 seconds is
    ignored without overwriting its timestamp (B9).
    """
    _require_aware(now)
    for key in list(last_scans):
        try:
            stale = not scan_is_duplicate(last_scans[key], now)
        except ValueError:
            stale = True
        if stale:
            last_scans.pop(key, None)
    if not linked:
        return False
    try:
        duplicate = scan_is_duplicate(last_scans.get(tag_id), now)
    except ValueError:
        duplicate = False
    if duplicate:
        return False
    last_scans[tag_id] = now
    return True


def select_tasks_for_tag_scan(tasks: Iterable[dict[str, Any]], tag_id: str, now: datetime) -> list[dict[str, Any]]:
    """Tasks to validate when ``tag_id`` is scanned (B5, B6).

    Every linked task that is due today, due or overdue is completed. When
    none is due, the linked task with the nearest due date is completed early.
    Dormant triggered tasks and completed ``once`` tasks are ignored.
    """
    _require_aware(now)
    linked = []
    for task in tasks:
        if tag_id not in (task.get("tags") or []):
            continue
        if task["recurrence"]["type"] == RECURRENCE_ONCE and task.get("done_at"):
            continue
        if task.get("due_at") is None:
            continue
        linked.append(task)
    due = [task for task in linked if task_status(task, now) in DUE_STATUSES]
    if due:
        return due
    if not linked:
        return []
    return [min(linked, key=lambda task: parse_datetime(task["due_at"]).timestamp())]


def reminder_due(task: Mapping[str, Any], now: datetime) -> bool:
    """Whether ``task`` must trigger the daily NFC reminder at ``now`` (B10, B11)."""
    _require_aware(now)
    if not task.get("tags") or not tag_notifications_enabled(task):
        return False
    if task["recurrence"]["type"] == RECURRENCE_ONCE and task.get("done_at"):
        return False
    if task.get("due_at") is None:
        return False
    return task_status(task, now) in DUE_STATUSES


def plan_tag_reminders(tasks: Iterable[Mapping[str, Any]], now: datetime) -> list[Mapping[str, Any]]:
    """Tasks linked to NFC tags to remind at the daily reminder time (B10-B12)."""
    _require_aware(now)
    return [task for task in tasks if reminder_due(task, now)]


def tag_reminder_payload(
    task: Mapping[str, Any], options: Mapping[str, Any], *, language: str, icon: str
) -> dict[str, Any]:
    """Service data of the daily reminder of a tagged task (PO decision)."""
    notify = task.get("notify") or {}
    if _french(language):
        title = f"{task['title']} n'est pas faite"
        message = NOTIFY_DEFAULT_REMINDER_MESSAGES["fr"]
    else:
        title = f"{task['title']} is not done"
        message = NOTIFY_DEFAULT_REMINDER_MESSAGES["en"]
    return {
        "title": plain_text(title),
        "message": plain_text(message),
        "data": {
            "tag": notification_tag(task["id"]),
            "channel": plain_text(notify.get("channel") or options["notify_channel"]),
            "notification_icon": icon,
            "sticky": "true",
        },
    }


def scan_confirmation_payload(
    task: Mapping[str, Any], options: Mapping[str, Any], *, language: str, icon: str
) -> dict[str, Any]:
    """Service data confirming a tag-scan completion to the scanning phone (B8)."""
    notify = task.get("notify") or {}
    title = task["title"]
    message = f"✓ {title} validée" if _french(language) else f"✓ {title} validated"
    return {
        "title": plain_text(title),
        "message": plain_text(message),
        "data": {
            "tag": notification_tag(task["id"]),
            "channel": plain_text(notify.get("channel") or options["notify_channel"]),
            "notification_icon": icon,
            "sticky": "true",
        },
    }


# --------------------------------------------------------------------------
# Storage migration
# --------------------------------------------------------------------------


def migrate_task_v1(task: dict[str, Any]) -> dict[str, Any]:
    """Convert one v1 task (``recurrence_days``/``priority``) to the v2 schema."""
    if not isinstance(task, dict) or not isinstance(task.get("id"), str):
        raise ValueError("Stored v1 task is invalid")
    days = task.get("recurrence_days", 30)
    if not _is_int(days) or days < 1:
        days = 30
    notice = task.get("advance_notice_days", DEFAULT_ADVANCE_NOTICE_DAYS)
    if not _is_int(notice) or notice < 0:
        notice = DEFAULT_ADVANCE_NOTICE_DAYS
    completed_at = task.get("completed_at")
    history = (
        [{"completed_at": completed_at, "actual_minutes": None, "user_id": None}] if completed_at else []
    )
    return {
        "id": task["id"],
        "title": task.get("title") or "Untitled task",
        "description": task.get("description") or None,
        "area_id": None,
        "recurrence": {"type": RECURRENCE_INTERVAL, "days": days},
        "due_at": task.get("due_at"),
        "advance_notice_days": notice,
        "estimated_minutes": None,
        "effort": DEFAULT_EFFORT,
        "assignees": [],
        "concrete_risk": task.get("priority") in ("critical", "high"),
        "history": history,
        "done_at": None,
        "created_at": task.get("created_at"),
        "updated_at": task.get("updated_at"),
    }


def migrate_v1_to_v2(data: Any) -> dict[str, Any]:
    """Convert the whole v1 store payload to v2 (``{"tasks": [...]}``)."""
    if data is None:
        return {"tasks": []}
    if not isinstance(data, dict) or not isinstance(data.get("tasks", []), list):
        raise ValueError("Stored v1 maintenance data is invalid")
    return {"tasks": [migrate_task_v1(task) for task in data.get("tasks", [])]}


def migrate_task_v2(task: dict[str, Any]) -> dict[str, Any]:
    """Convert one v2 task to the v3 schema (catalog link and declared history)."""
    if not isinstance(task, dict) or not isinstance(task.get("id"), str):
        raise ValueError("Stored v2 task is invalid")
    migrated = {key: deepcopy(value) for key, value in task.items() if key != "history"}
    migrated.setdefault("template_id", None)
    migrated.setdefault("template_revision_seen", None)
    history = task.get("history") or []
    if not isinstance(history, list):
        raise ValueError("Stored v2 task history is invalid")
    migrated["history"] = [
        {**deepcopy(entry), "declared": bool(entry.get("declared", False))} for entry in history if isinstance(entry, dict)
    ]
    return migrated


def migrate_v2_to_v3(data: Any) -> dict[str, Any]:
    """Convert the whole v2 store payload to v3 (``{"tasks": [...]}``)."""
    if data is None:
        return {"tasks": []}
    if not isinstance(data, dict) or not isinstance(data.get("tasks", []), list):
        raise ValueError("Stored v2 maintenance data is invalid")
    return {"tasks": [migrate_task_v2(task) for task in data.get("tasks", [])]}


def migrate_v3_to_v4(data: Any) -> dict[str, Any]:
    """Convert the whole v3 store payload to v4 (no-op: ``anchor`` is optional).

    Version 4 introduces the ``weekly`` recurrence and its ``anchor`` field, but
    no required field is added to existing tasks, so the migration only
    validates the container and returns it unchanged.
    """
    if data is None:
        return {"tasks": []}
    if not isinstance(data, dict) or not isinstance(data.get("tasks", []), list):
        raise ValueError("Stored v3 maintenance data is invalid")
    return data


def migrate_v4_to_v5(data: Any) -> dict[str, Any]:
    """Convert the whole v4 store payload to v5.

    Version 5 adds the optional ``trigger`` field and the persisted trigger
    state. Existing tasks get ``trigger: null`` and an idle trigger state, so
    a v4 store is migrated without losing anything (A12).
    """
    if data is None:
        return {"tasks": []}
    if not isinstance(data, dict) or not isinstance(data.get("tasks", []), list):
        raise ValueError("Stored v4 maintenance data is invalid")
    tasks: list[dict[str, Any]] = []
    for task in data.get("tasks", []):
        if not isinstance(task, dict):
            raise ValueError("Stored v4 task is invalid")
        migrated = deepcopy(task)
        migrated.setdefault("trigger", None)
        migrated.setdefault("trigger_state", default_trigger_state())
        tasks.append(migrated)
    return {"tasks": tasks}


def _migrate_grace_days(task: dict[str, Any], templates: Mapping[str, dict[str, Any]] | None) -> int:
    """Default ``grace_days`` for a v5 task during the v6 migration (U8).

    An ``interval`` task linked to a known template takes ``max(0, max_days -
    days)`` (the width of its ideal window); anything else is 0.
    """
    recurrence = task.get("recurrence")
    if not isinstance(recurrence, dict) or recurrence.get("type") != RECURRENCE_INTERVAL:
        return 0
    template_id = task.get("template_id")
    template = (templates or {}).get(template_id) if template_id else None
    if template is None:
        return 0
    frequency = template.get("frequency") or {}
    max_days = frequency.get("max_days")
    days = recurrence.get("days")
    if _is_int(max_days) and _is_int(days):
        return max(0, max_days - days)
    return 0


def migrate_v5_to_v6(data: Any, templates: Mapping[str, dict[str, Any]] | None = None) -> dict[str, Any]:
    """Convert the whole v5 store payload to v6 (A12).

    Version 6 adds household members, ``last_member_id``, the per-task ``icon``
    and ``grace_days`` fields. Existing history entries become
    ``kind: "completed"`` with ``member_id: null``. The top level gains
    ``members: []`` and ``last_member_id: null``. ``templates`` is the loaded
    catalog (``{template_id: template}``), used to backfill ``grace_days`` for
    interval tasks; it is passed in so ``model.py`` never reads files (A2/A3).
    """
    if data is None:
        return {"tasks": [], "members": [], "last_member_id": None}
    if not isinstance(data, dict) or not isinstance(data.get("tasks", []), list):
        raise ValueError("Stored v5 maintenance data is invalid")
    tasks: list[dict[str, Any]] = []
    for task in data.get("tasks", []):
        if not isinstance(task, dict):
            raise ValueError("Stored v5 task is invalid")
        migrated = deepcopy(task)
        migrated.setdefault("icon", None)
        migrated.setdefault("grace_days", _migrate_grace_days(task, templates))
        history: list[dict[str, Any]] = []
        for entry in migrated.get("history") or []:
            if not isinstance(entry, dict):
                raise ValueError("Stored v5 history entry is invalid")
            tagged = deepcopy(entry)
            tagged.setdefault("kind", HISTORY_KIND_COMPLETED)
            tagged.setdefault("member_id", None)
            history.append(tagged)
        migrated["history"] = history
        tasks.append(migrated)
    return {"tasks": tasks, "members": [], "last_member_id": None}


def migrate_v6_to_v7(data: Any) -> dict[str, Any]:
    """Convert the whole v6 store payload to v7 (A12).

    Version 7 adds the optional ``notify`` field (``null``: no existing task
    starts notifying), the internal ``notify_state``, and the ``end_count`` /
    ``max_minutes`` settings of ``cycle_end`` triggers with their counters in
    the trigger state. A running cycle is kept.
    """
    if data is None:
        return {"tasks": [], "members": [], "last_member_id": None}
    if not isinstance(data, dict) or not isinstance(data.get("tasks", []), list):
        raise ValueError("Stored v6 maintenance data is invalid")
    tasks: list[dict[str, Any]] = []
    for task in data.get("tasks", []):
        if not isinstance(task, dict):
            raise ValueError("Stored v6 task is invalid")
        migrated = deepcopy(task)
        migrated.setdefault("notify", None)
        migrated.setdefault("notify_state", default_notify_state())
        trigger = migrated.get("trigger")
        if isinstance(trigger, dict) and trigger.get("type") == TRIGGER_TYPE_CYCLE_END:
            trigger.setdefault("end_count", DEFAULT_END_COUNT)
            trigger.setdefault("max_minutes", DEFAULT_MAX_MINUTES)
        state = migrated.get("trigger_state")
        if isinstance(state, dict):
            state.setdefault("end_passes", 0)
            state.setdefault("armed", True)
            state.setdefault("max_since", state.get("since"))
            state.setdefault("last_cycle", None)
            state.setdefault("start_locked", False)
        tasks.append(migrated)
    return {
        "tasks": tasks,
        "members": data.get("members", []),
        "last_member_id": data.get("last_member_id"),
    }


def migrate_v7_to_v8(data: Any) -> dict[str, Any]:
    """Convert the whole v7 store payload to v8 (A12).

    Version 8 adds the optional ``tags`` list (empty by default) to every task.
    Existing tasks are otherwise left untouched.
    """
    if data is None:
        return {"tasks": [], "members": [], "last_member_id": None}
    if not isinstance(data, dict) or not isinstance(data.get("tasks", []), list):
        raise ValueError("Stored v7 maintenance data is invalid")
    tasks: list[dict[str, Any]] = []
    for task in data.get("tasks", []):
        if not isinstance(task, dict):
            raise ValueError("Stored v7 task is invalid")
        migrated = deepcopy(task)
        migrated.setdefault("tags", [])
        tasks.append(migrated)
    return {
        "tasks": tasks,
        "members": data.get("members", []),
        "last_member_id": data.get("last_member_id"),
    }


def validate_stored_task(task: Any) -> None:
    """Validate one task read from ``.storage``; raise ``ValueError`` on corruption.

    Re-checks the recurrence for every type and, for a ``weekly`` task, its
    ``anchor``, and validates the optional entity trigger, so a corrupted
    stored task is rejected at load instead of failing the list or the sensor
    later (S2, AUD-13).
    """
    if not isinstance(task, dict) or not isinstance(task.get("id"), str):
        raise ValueError("Stored task is invalid")
    recurrence = task.get("recurrence")
    if not isinstance(recurrence, dict):
        raise ValueError("Stored task recurrence is invalid")
    validate_recurrence(recurrence)
    trigger = validate_trigger(task.get("trigger"))
    if trigger is not None and recurrence.get("type") != RECURRENCE_TRIGGERED:
        raise ValueError("Stored task has a trigger but is not triggered")
    state = task.get("trigger_state")
    if state is not None:
        if not isinstance(state, dict) or state.get("phase") not in TRIGGER_PHASES:
            raise ValueError("Stored task trigger state is invalid")
        passes = state.get("end_passes", 0)
        if not _is_int(passes) or not 0 <= passes <= TRIGGER_END_COUNT_RANGE[1]:
            raise ValueError("Stored task trigger state is invalid")
        last_cycle = state.get("last_cycle")
        if last_cycle is not None:
            if not isinstance(last_cycle, dict) or set(last_cycle) != {"ended_at", "end_passes", "reason"}:
                raise ValueError("Stored task last cycle is invalid")
            parse_datetime(last_cycle["ended_at"], "last_cycle.ended_at")
            if last_cycle["reason"] not in (CYCLE_ENDED, CYCLE_TIMED_OUT):
                raise ValueError("Stored task last cycle reason is invalid")
            count = last_cycle["end_passes"]
            if not _is_int(count) or not 0 <= count <= TRIGGER_END_COUNT_RANGE[1]:
                raise ValueError("Stored task last cycle passes are invalid")
    validate_tags(task.get("tags", []))
    validate_notify(task.get("notify"))
    if task.get("notify") is not None:
        kind = recurrence.get("type")
        if kind != RECURRENCE_TRIGGERED and not task.get("tags"):
            raise ValueError("Stored task has notify but is neither triggered nor tagged")
    notify_state = task.get("notify_state")
    if notify_state is not None:
        if not isinstance(notify_state, dict) or set(notify_state) != {"due_at", "sent_to"}:
            raise ValueError("Stored task notification state is invalid")
        if notify_state["due_at"] is not None:
            parse_datetime(notify_state["due_at"], "notify_state.due_at")
        _validate_device_ids(notify_state["sent_to"], "notify_state.sent_to")
    if recurrence.get("type") == RECURRENCE_WEEKLY:
        _parse_anchor(task.get("anchor"))
    if task.get("icon") is not None:
        _validate_icon(task.get("icon"))
    _validate_grace_days(task.get("grace_days", 0))
    for entry in task.get("history") or []:
        if not isinstance(entry, dict) or entry.get("kind") not in HISTORY_KINDS:
            raise ValueError("Stored task history entry is invalid")

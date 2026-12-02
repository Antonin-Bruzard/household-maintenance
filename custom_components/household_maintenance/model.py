"""Pure task model for Household Maintenance (store schema version 4).

This module deliberately imports nothing from Home Assistant so it can be
unit-tested on its own. Every time-dependent function takes ``now`` (a
timezone-aware ``datetime``) as a parameter. Calendar comparisons such as
"due today" use the timezone of ``now``; timestamps are stored in UTC.

Validation errors raise ``ValueError`` with a human-readable message.

History entries are ``{"completed_at", "actual_minutes", "user_id",
"declared"}``. A *declared* entry (``declared: true``) records a "last time
done" date given by an administrator, not a completion observed by the
integration. It counts for ``last_completed_at`` and for due dates, but it
must be left out of any actual-duration or workload statistic: use
``measured_history`` for those.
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
STATUS_UPCOMING = "upcoming"
STATUS_SCHEDULED = "scheduled"
STATUS_UNSCHEDULED = "unscheduled"
STATUS_DORMANT = "dormant"
STATUS_DONE = "done"
STATUSES = (
    STATUS_OVERDUE,
    STATUS_DUE_TODAY,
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

_FIELD_ORDER = (
    "title",
    "description",
    "area_id",
    "recurrence",
    "due_at",
    "advance_notice_days",
    "estimated_minutes",
    "effort",
    "assignees",
    "concrete_risk",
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
        "title",
        "estimated_minutes",
        "assignees",
    }
)
MAX_ACTIVATION_ITEMS = 50

# Sidebar panel name: non-empty after stripping, at most 40 characters (S17).
SIDEBAR_TITLE_MAX_LENGTH = 40

_DEFAULTS: dict[str, Any] = {
    "description": None,
    "area_id": None,
    "due_at": None,
    "advance_notice_days": DEFAULT_ADVANCE_NOTICE_DAYS,
    "estimated_minutes": None,
    "effort": DEFAULT_EFFORT,
    "assignees": [],
    "concrete_risk": False,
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


def _validate_due_at(value: Any) -> str | None:
    if value is None:
        return None
    return iso(parse_datetime(value))


def _validate_notice(value: Any) -> int:
    if not _is_int(value) or value < 0:
        raise ValueError("advance_notice_days must be an integer >= 0")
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


def _validate_concrete_risk(value: Any) -> bool:
    if not isinstance(value, bool):
        raise ValueError("concrete_risk must be a boolean")
    return value


def _normalise_fields(
    candidate: dict[str, Any],
    provided: Collection[str],
    *,
    area_ids: Collection[str] | None,
    user_ids: Collection[str] | None,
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
    result["due_at"] = _validate_due_at(candidate.get("due_at"))
    result["advance_notice_days"] = _validate_notice(candidate.get("advance_notice_days"))
    result["estimated_minutes"] = _validate_estimated_minutes(candidate.get("estimated_minutes"))
    result["effort"] = _validate_effort(candidate.get("effort"))
    result["assignees"] = _validate_assignees(
        candidate.get("assignees"), user_ids if "assignees" in provided else None
    )
    result["concrete_risk"] = _validate_concrete_risk(candidate.get("concrete_risk"))

    kind = result["recurrence"]["type"]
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
    task = _normalise_fields(candidate, set(payload), area_ids=area_ids, user_ids=user_ids)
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
    updated = _normalise_fields(candidate, set(changes), area_ids=area_ids, user_ids=user_ids)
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
    """Latest ``completed_at`` of the history, declared entries included."""
    stamps = [entry["completed_at"] for entry in task.get("history") or [] if entry.get("completed_at")]
    if not stamps:
        return None
    return max(stamps, key=lambda stamp: parse_datetime(stamp, "completed_at"))


def measured_history(task: dict[str, Any]) -> list[dict[str, Any]]:
    """History entries actually recorded by the integration (declared ones excluded).

    Use this, never ``history``, for any actual-duration, workload or
    per-person computation: declared entries have no duration and no user.
    """
    return [deepcopy(entry) for entry in task.get("history") or [] if not entry.get("declared")]


def declare_last_done(task: dict[str, Any], done_at: datetime, *, recompute_due: bool = True) -> dict[str, Any]:
    """Return a copy of ``task`` with a declared history entry at ``done_at``.

    The entry is inserted in chronological order (an identical declared entry
    is not duplicated). For an ``interval`` task and ``recompute_due``,
    ``due_at`` becomes the latest completion plus the interval.
    """
    updated = deepcopy(task)
    stamp = iso(done_at)
    history = updated.setdefault("history", [])
    entry = {"completed_at": stamp, "actual_minutes": None, "user_id": None, "declared": True}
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
) -> dict[str, Any]:
    """Return a copy of ``task`` after one completion by ``user_id``."""
    _require_aware(now)
    minutes = validate_actual_minutes(actual_minutes)
    if user_id is not None and (not isinstance(user_id, str) or not user_id):
        raise ValueError("user_id must be a non-empty string or null")
    if task_status(task, now) == STATUS_DONE:
        raise ValueError("task is already done")
    updated = deepcopy(task)
    stamp = iso(now)
    updated["history"].append(
        {"completed_at": stamp, "actual_minutes": minutes, "user_id": user_id, "declared": False}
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


# --------------------------------------------------------------------------
# Status, projection and ordering
# --------------------------------------------------------------------------


def task_status(task: dict[str, Any], now: datetime) -> str:
    """Compute the display status of a task at ``now``."""
    _require_aware(now)
    kind = task["recurrence"]["type"]
    if kind == RECURRENCE_ONCE and task.get("done_at"):
        return STATUS_DONE
    if task.get("due_at") is None:
        return STATUS_DORMANT if kind == RECURRENCE_TRIGGERED else STATUS_UNSCHEDULED
    days_until = (_local_date(parse_datetime(task["due_at"]), now) - now.date()).days
    if days_until < 0:
        return STATUS_OVERDUE
    if days_until == 0:
        return STATUS_DUE_TODAY
    if days_until <= task["advance_notice_days"]:
        return STATUS_UPCOMING
    return STATUS_SCHEDULED


def days_overdue(task: dict[str, Any], now: datetime) -> int:
    """Whole calendar days a task is late (0 when not overdue)."""
    if task.get("due_at") is None:
        return 0
    return max(0, (now.date() - _local_date(parse_datetime(task["due_at"]), now)).days)


def overdue_ratio(task: dict[str, Any], now: datetime) -> float:
    """Lateness relative to the task frequency (days late / period in days)."""
    return days_overdue(task, now) / recurrence_period_days(task["recurrence"])


def present(
    task: dict[str, Any],
    now: datetime,
    templates: Mapping[str, dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Return the API projection of a stored task.

    ``templates`` maps catalog template ids to templates (retired included);
    it is used to compute ``frequency_proposal``.
    """
    item = deepcopy(task)
    item.setdefault("template_id", None)
    item.setdefault("template_revision_seen", None)
    item.setdefault("anchor", None)
    item["history"] = [{"declared": False, **entry} for entry in item.get("history") or []]
    item["status"] = task_status(task, now)
    item["last_completed_at"] = latest_completion(task)
    template = (templates or {}).get(task.get("template_id") or "")
    item["frequency_proposal"] = frequency_proposal(task, template)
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
    for key in ("area_id", "assignees", "due_at"):
        if key in item:
            payload[key] = item[key]
    if recurrence["type"] == RECURRENCE_INTERVAL and payload.get("due_at") is None:
        if last_done is not None:
            payload["due_at"] = iso(last_done + timedelta(days=recurrence["days"]))
        elif defaults["concrete_risk"]:
            payload["due_at"] = iso(now)
        else:
            payload["due_at"] = iso(now + timedelta(days=recurrence["days"]))
    elif recurrence["type"] == RECURRENCE_WEEKLY and payload.get("due_at") is None:
        payload["due_at"] = iso(next_weekly_occurrence(recurrence, _anchor_monday(now), now))
    task = build_task(payload, task_id=task_id, now=now, area_ids=area_ids, user_ids=user_ids)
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
    if item["concrete_risk"] and status in (STATUS_OVERDUE, STATUS_DUE_TODAY):
        return (0, -overdue_ratio(item, now), (0, 0.0), title)
    if status == STATUS_OVERDUE:
        return (1, -overdue_ratio(item, now), (0, 0.0), title)
    if status == STATUS_DUE_TODAY:
        return (2, 0.0, (0, 0.0), title)
    estimated = item.get("estimated_minutes")
    if status == STATUS_UPCOMING and estimated is not None and estimated <= SHORT_TASK_MINUTES:
        return (3, 0.0, _due_key(item), title)
    if status == STATUS_DORMANT:
        return (5, 0.0, (0, 0.0), title)
    if status == STATUS_DONE:
        return (6, 0.0, (0, 0.0), title)
    return (4, 0.0, _due_key(item), title)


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
) -> list[dict[str, Any]]:
    """Filter and order stored tasks for the list API.

    ``all`` returns every task except ``done`` ones; any other value returns
    only tasks with that status.
    """
    _require_aware(now)
    if status not in LIST_STATUSES:
        raise ValueError(f"status must be one of {', '.join(LIST_STATUSES)}")
    items = [present(task, now, templates) for task in tasks]
    if status == "all":
        items = [item for item in items if item["status"] != STATUS_DONE]
    else:
        items = [item for item in items if item["status"] == status]
    return sort_tasks(items, sort, now)


# --------------------------------------------------------------------------
# Due-tasks sensor projection
# --------------------------------------------------------------------------

DUE_STATUSES = (STATUS_OVERDUE, STATUS_DUE_TODAY)
SUMMARY_STATUSES = (STATUS_OVERDUE, STATUS_DUE_TODAY, STATUS_UPCOMING)
SUMMARY_LIMIT = 3
SUMMARY_FIELDS = ("id", "title", "status", "due_at", "area_id", "estimated_minutes", "concrete_risk")


def due_summary(
    tasks: Iterable[dict[str, Any]],
    *,
    now: datetime,
    limit: int = SUMMARY_LIMIT,
) -> dict[str, Any]:
    """Compute the due-tasks sensor from stored tasks.

    ``count`` is the number of ``overdue`` and ``due_today`` tasks. ``tasks``
    holds the first ``limit`` tasks of the computed order whose status is
    ``overdue``, ``due_today`` or ``upcoming``, reduced to ``SUMMARY_FIELDS``.
    """
    items = list_tasks(tasks, now=now, status="all", sort=SORT_COMPUTED)
    count = sum(1 for item in items if item["status"] in DUE_STATUSES)
    selected = [item for item in items if item["status"] in SUMMARY_STATUSES][: max(0, limit)]
    return {
        "count": count,
        "tasks": [{field: item.get(field) for field in SUMMARY_FIELDS} for item in selected],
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


def validate_stored_task(task: Any) -> None:
    """Validate one task read from ``.storage``; raise ``ValueError`` on corruption.

    Re-checks the recurrence for every type and, for a ``weekly`` task, its
    ``anchor``, so a corrupted stored task is rejected at load instead of
    failing the list or the sensor later (S2, AUD-13).
    """
    if not isinstance(task, dict) or not isinstance(task.get("id"), str):
        raise ValueError("Stored task is invalid")
    recurrence = task.get("recurrence")
    if not isinstance(recurrence, dict):
        raise ValueError("Stored task recurrence is invalid")
    validate_recurrence(recurrence)
    if recurrence.get("type") == RECURRENCE_WEEKLY:
        _parse_anchor(task.get("anchor"))

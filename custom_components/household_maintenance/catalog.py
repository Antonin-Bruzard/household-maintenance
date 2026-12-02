"""Task template catalog for Household Maintenance.

The catalog ships with the integration as read-only JSON files, one per
language, in the ``catalog/`` directory next to this module::

    catalog/fr.json   catalog/en.json   catalog/ids.lock

Templates are never written to the task store. Activating a template creates
an ordinary task that keeps a link to it (``template_id``).

This module deliberately imports nothing from Home Assistant so it can be
unit-tested on its own. ``load_catalog`` and ``load_catalog_or_empty`` read
files synchronously: Home Assistant must call them in the executor.

Validation is strict: every unknown key, missing key or out-of-range value is
rejected with a ``CatalogError`` naming the file and the template.
"""
from __future__ import annotations

import json
import logging
import re
from collections.abc import Iterable, Mapping
from copy import deepcopy
from pathlib import Path
from typing import Any

_LOGGER = logging.getLogger(__name__)

SCHEMA_VERSION = 1
LANGUAGES = ("fr", "en")
DEFAULT_LANGUAGE = "en"
CATALOG_DIRNAME = "catalog"
IDS_LOCK_FILENAME = "ids.lock"

ID_PATTERN = re.compile(r"[a-z0-9]+(-[a-z0-9]+)*")
CATEGORIES = ("kitchen", "bathroom", "floors", "laundry", "waste", "outdoor", "equipment", "safety", "pets")
ROOM_KINDS = (
    "kitchen",
    "bathroom",
    "toilet",
    "bedroom",
    "living_room",
    "entrance",
    "laundry_room",
    "garage",
    "garden",
    "whole_home",
)
EFFORTS = ("low", "medium", "high")
COVERS = ("frequency", "steps", "precautions")
STEPS_RANGE = (3, 6)
ESTIMATED_MINUTES_RANGE = (1, 600)
TRIGGER_TYPES = ("state", "cycle_end")
TRIGGER_TO_MAX_LENGTH = 64
TRIGGER_POWER_RANGE = (0, 100000)
TRIGGER_MINUTES_RANGE = (0, 240)
_TIME_PATTERN = re.compile(r"^([01]\d|2[0-3]):([0-5]\d)$")
ICON_PATTERN = re.compile(r"^mdi:[a-z0-9-]+$")
ICON_MAX_LENGTH = 64

_DOCUMENT_KEYS = {"schema_version", "language", "templates"}
_TEMPLATE_KEYS = {
    "id",
    "revision",
    "retired",
    "category",
    "room_kinds",
    "defaults",
    "frequency",
    "recommendations",
    "sources",
}
# Optional on ``triggered`` templates; not part of _TEMPLATE_KEYS so older
# templates stay valid without rewriting every file.
_OPTIONAL_TEMPLATE_KEYS = {"trigger_hint", "icon"}
_DEFAULTS_KEYS = {
    "title",
    "description",
    "recurrence",
    "advance_notice_days",
    "estimated_minutes",
    "effort",
    "concrete_risk",
}
# Household-specific fields: a template must never carry them.
_HOUSEHOLD_KEYS = {"area_id", "assignees", "due_at"}
_FREQUENCY_KEYS = {"min_days", "max_days", "reason"}
FREQUENCY_BASES = ("source", "usage")
DEFAULT_FREQUENCY_BASIS = "source"
_RECOMMENDATION_KEYS = {"why", "steps", "materials", "precautions"}
_SOURCE_KEYS = {"title", "url", "covers"}


class CatalogError(ValueError):
    """The catalog files are present but invalid."""


# --------------------------------------------------------------------------
# Language
# --------------------------------------------------------------------------


def resolve_language(requested: Any) -> str:
    """Return ``fr`` when ``requested`` starts with ``fr`` (any case), else ``en``."""
    if isinstance(requested, str) and requested.strip().lower().startswith("fr"):
        return "fr"
    return DEFAULT_LANGUAGE


# --------------------------------------------------------------------------
# Validation primitives
# --------------------------------------------------------------------------


def _is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _check_keys(value: Any, expected: set[str], where: str, *, optional: set[str] = frozenset()) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise CatalogError(f"{where} must be an object")
    missing = expected - set(value)
    unknown = set(value) - expected - optional
    if missing:
        raise CatalogError(f"{where} is missing: {', '.join(sorted(missing))}")
    if unknown:
        raise CatalogError(f"{where} has unknown keys: {', '.join(sorted(unknown))}")
    return value


def _text(value: Any, where: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise CatalogError(f"{where} must be a non-empty string")
    if value != value.strip():
        raise CatalogError(f"{where} must not start or end with whitespace")
    return value


def _text_list(value: Any, where: str, *, length: tuple[int, int] | None = None) -> list[str]:
    if not isinstance(value, list):
        raise CatalogError(f"{where} must be a list")
    if length is not None and not length[0] <= len(value) <= length[1]:
        raise CatalogError(f"{where} must have {length[0]} to {length[1]} items")
    for index, item in enumerate(value):
        _text(item, f"{where}[{index}]")
    return value


def _enum_list(value: Any, allowed: Iterable[str], where: str) -> list[str]:
    allowed = tuple(allowed)
    if not isinstance(value, list):
        raise CatalogError(f"{where} must be a list")
    for item in value:
        if item not in allowed:
            raise CatalogError(f"{where} contains {item!r}; allowed: {', '.join(allowed)}")
    if len(set(value)) != len(value):
        raise CatalogError(f"{where} contains duplicates")
    return value


def _validate_trigger_hint(value: Any, where: str) -> dict[str, Any]:
    """Validate a ``trigger_hint`` (same bounds as ``model.validate_trigger``, no entity)."""
    if not isinstance(value, dict):
        raise CatalogError(f"{where} must be an object")
    kind = value.get("type")
    if kind == "state":
        _check_keys(value, {"type", "to"}, where)
        to = value["to"]
        if not isinstance(to, str) or not 1 <= len(to) <= TRIGGER_TO_MAX_LENGTH:
            raise CatalogError(f"{where}.to must be a string of 1 to {TRIGGER_TO_MAX_LENGTH} characters")
        return value
    if kind == "cycle_end":
        _check_keys(
            value,
            {"type", "start_above_w", "start_for_min", "end_below_w", "end_for_min"},
            where,
        )
        low, high = TRIGGER_POWER_RANGE
        for key in ("start_above_w", "end_below_w"):
            number = value[key]
            if isinstance(number, bool) or not isinstance(number, (int, float)) or not low <= number <= high:
                raise CatalogError(f"{where}.{key} must be a number between {low} and {high}")
        if value["end_below_w"] >= value["start_above_w"]:
            raise CatalogError(f"{where}.end_below_w must be lower than start_above_w")
        low, high = TRIGGER_MINUTES_RANGE
        for key in ("start_for_min", "end_for_min"):
            if not _is_int(value[key]) or not low <= value[key] <= high:
                raise CatalogError(f"{where}.{key} must be an integer between {low} and {high}")
        return value
    raise CatalogError(f"{where}.type must be state or cycle_end")


# --------------------------------------------------------------------------
# Template validation
# --------------------------------------------------------------------------


def _validate_recurrence(value: Any, where: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise CatalogError(f"{where} must be an object")
    kind = value.get("type")
    if kind == "interval":
        _check_keys(value, {"type", "days"}, where)
        if not _is_int(value["days"]) or value["days"] < 1:
            raise CatalogError(f"{where}.days must be an integer >= 1")
    elif kind == "weekly":
        # A weekly template carries no weekdays (they depend on the household);
        # it may still provide every_weeks and time as defaults.
        _check_keys(value, {"type"}, where, optional={"every_weeks", "time"})
        if "every_weeks" in value and (not _is_int(value["every_weeks"]) or not 1 <= value["every_weeks"] <= 4):
            raise CatalogError(f"{where}.every_weeks must be an integer between 1 and 4")
        if "time" in value and (not isinstance(value["time"], str) or not _TIME_PATTERN.fullmatch(value["time"])):
            raise CatalogError(f"{where}.time must be HH:MM on 24 hours")
    elif kind in ("once", "triggered"):
        _check_keys(value, {"type"}, where)
    else:
        raise CatalogError(f"{where}.type must be interval, weekly, once or triggered")
    return value


def _validate_defaults(value: Any, where: str) -> dict[str, Any]:
    if isinstance(value, dict):
        household = _HOUSEHOLD_KEYS & set(value)
        if household:
            raise CatalogError(
                f"{where} must not contain household-specific fields: {', '.join(sorted(household))}"
            )
    defaults = _check_keys(value, _DEFAULTS_KEYS, where)
    _text(defaults["title"], f"{where}.title")
    if defaults["description"] is not None:
        _text(defaults["description"], f"{where}.description")
    _validate_recurrence(defaults["recurrence"], f"{where}.recurrence")
    notice = defaults["advance_notice_days"]
    if not _is_int(notice) or notice < 0:
        raise CatalogError(f"{where}.advance_notice_days must be an integer >= 0")
    minutes = defaults["estimated_minutes"]
    low, high = ESTIMATED_MINUTES_RANGE
    if minutes is not None and (not _is_int(minutes) or not low <= minutes <= high):
        raise CatalogError(f"{where}.estimated_minutes must be an integer between {low} and {high}, or null")
    if defaults["effort"] not in EFFORTS:
        raise CatalogError(f"{where}.effort must be low, medium or high")
    if not isinstance(defaults["concrete_risk"], bool):
        raise CatalogError(f"{where}.concrete_risk must be a boolean")
    return defaults


def _validate_frequency(value: Any, recurrence: dict[str, Any], where: str) -> None:
    if recurrence["type"] != "interval":
        if value is not None:
            raise CatalogError(f"{where} must be null for {recurrence['type']} recurrence")
        return
    if value is None:
        raise CatalogError(f"{where} is required for interval recurrence")
    frequency = _check_keys(value, _FREQUENCY_KEYS, where, optional={"basis"})
    low, high = frequency["min_days"], frequency["max_days"]
    for key in ("min_days", "max_days"):
        if not _is_int(frequency[key]) or frequency[key] < 1:
            raise CatalogError(f"{where}.{key} must be an integer >= 1")
    if low > high:
        raise CatalogError(f"{where}.min_days must be <= max_days")
    if high > 2 * low:
        raise CatalogError(f"{where}: max_days {high} must be at most 2 times min_days {low}")
    basis = frequency.get("basis", DEFAULT_FREQUENCY_BASIS)
    if basis not in FREQUENCY_BASES:
        raise CatalogError(f"{where}.basis must be one of {', '.join(FREQUENCY_BASES)}")
    days = recurrence["days"]
    # days is the rounded midpoint; with a half midpoint either neighbour is
    # accepted so the rule does not depend on a rounding convention.
    if abs(days - (low + high) / 2) > 0.5:
        raise CatalogError(
            f"{where}: recurrence days {days} must be the rounded midpoint of {low} and {high}"
        )
    _text(frequency["reason"], f"{where}.reason")


def _validate_recommendations(value: Any, where: str) -> None:
    recommendations = _check_keys(value, _RECOMMENDATION_KEYS, where)
    _text(recommendations["why"], f"{where}.why")
    if "\n" in recommendations["why"]:
        raise CatalogError(f"{where}.why must be a single sentence on one line")
    _text_list(recommendations["steps"], f"{where}.steps", length=STEPS_RANGE)
    _text_list(recommendations["materials"], f"{where}.materials")
    _text_list(recommendations["precautions"], f"{where}.precautions")


def _validate_sources(value: Any, template: dict[str, Any], where: str) -> None:
    if not isinstance(value, list) or not value:
        raise CatalogError(f"{where} must be a non-empty list")
    covered: set[str] = set()
    for index, source in enumerate(value):
        place = f"{where}[{index}]"
        _check_keys(source, _SOURCE_KEYS, place)
        _text(source["title"], f"{place}.title")
        url = source["url"]
        if not isinstance(url, str) or not url.startswith("https://") or len(url) <= len("https://") or any(
            char.isspace() for char in url
        ):
            raise CatalogError(f"{place}.url must be an https:// URL")
        covered.update(_enum_list(source["covers"], COVERS, f"{place}.covers"))
    if template["frequency"] is not None and template["frequency"].get("basis", DEFAULT_FREQUENCY_BASIS) == "source" and "frequency" not in covered:
        raise CatalogError(f"{where}: no source covers the frequency")
    if template["recommendations"]["precautions"] and "precautions" not in covered:
        raise CatalogError(f"{where}: no source covers the precautions")


def validate_template(value: Any, where: str = "template") -> dict[str, Any]:
    """Validate one template; return it unchanged."""
    template = _check_keys(value, _TEMPLATE_KEYS, where, optional=_OPTIONAL_TEMPLATE_KEYS)
    template_id = template["id"]
    if not isinstance(template_id, str) or not ID_PATTERN.fullmatch(template_id):
        raise CatalogError(f"{where}.id must be an ASCII slug like kitchen-hood-filter")
    where = f"{where} {template_id}"
    if not _is_int(template["revision"]) or template["revision"] < 1:
        raise CatalogError(f"{where}: revision must be an integer >= 1")
    if not isinstance(template["retired"], bool):
        raise CatalogError(f"{where}: retired must be a boolean")
    if template["category"] not in CATEGORIES:
        raise CatalogError(f"{where}: category must be one of {', '.join(CATEGORIES)}")
    _enum_list(template["room_kinds"], ROOM_KINDS, f"{where}: room_kinds")
    defaults = _validate_defaults(template["defaults"], f"{where}: defaults")
    hint = template.get("trigger_hint")
    if hint is not None:
        if defaults["recurrence"]["type"] != "triggered":
            raise CatalogError(f"{where}: trigger_hint is allowed only on triggered templates")
        _validate_trigger_hint(hint, f"{where}: trigger_hint")
    icon = template.get("icon")
    if icon is not None:
        if not isinstance(icon, str) or not icon or len(icon) > ICON_MAX_LENGTH:
            raise CatalogError(f"{where}: icon must be a non-empty string of at most {ICON_MAX_LENGTH} characters")
        if not ICON_PATTERN.fullmatch(icon):
            raise CatalogError(f"{where}: icon must look like mdi:<name>")
    _validate_frequency(template["frequency"], defaults["recurrence"], f"{where}: frequency")
    _validate_recommendations(template["recommendations"], f"{where}: recommendations")
    _validate_sources(template["sources"], template, f"{where}: sources")
    return template


def validate_document(value: Any, language: str) -> list[dict[str, Any]]:
    """Validate a parsed catalog file for ``language``; return its templates."""
    where = f"{language}.json"
    document = _check_keys(value, _DOCUMENT_KEYS, where)
    if document["schema_version"] != SCHEMA_VERSION or not _is_int(document["schema_version"]):
        raise CatalogError(f"{where}: schema_version must be {SCHEMA_VERSION}")
    if document["language"] != language:
        raise CatalogError(f"{where}: language must be {language!r}")
    templates = document["templates"]
    if not isinstance(templates, list):
        raise CatalogError(f"{where}: templates must be a list")
    seen: set[str] = set()
    for index, template in enumerate(templates):
        validate_template(template, f"{where}: templates[{index}]")
        if template["id"] in seen:
            raise CatalogError(f"{where}: duplicate template id {template['id']}")
        seen.add(template["id"])
    return templates


def _language_independent(template: dict[str, Any]) -> dict[str, Any]:
    """Every field that must be identical in all languages."""
    defaults = {key: value for key, value in template["defaults"].items() if key not in ("title", "description")}
    frequency = template["frequency"]
    return {
        "revision": template["revision"],
        "retired": template["retired"],
        "category": template["category"],
        "room_kinds": template["room_kinds"],
        "defaults": defaults,
        "trigger_hint": template.get("trigger_hint"),
        "icon": template.get("icon"),
        "frequency": None if frequency is None else [frequency["min_days"], frequency["max_days"], frequency.get("basis", DEFAULT_FREQUENCY_BASIS)],
        "sources": [[source["url"], source["covers"]] for source in template["sources"]],
    }


def check_consistency(by_language: Mapping[str, list[dict[str, Any]]]) -> None:
    """Check that every language has the same ids, in the same order, and the same non-text values."""
    reference_language = LANGUAGES[0]
    reference = by_language[reference_language]
    reference_ids = [template["id"] for template in reference]
    for language in LANGUAGES[1:]:
        templates = by_language[language]
        ids = [template["id"] for template in templates]
        if ids != reference_ids:
            missing = sorted(set(reference_ids) ^ set(ids))
            detail = f"ids differ: {', '.join(missing)}" if missing else "ids are not in the same order"
            raise CatalogError(f"{reference_language}.json and {language}.json: {detail}")
        for left, right in zip(reference, templates):
            a, b = _language_independent(left), _language_independent(right)
            for key in a:
                if a[key] != b[key]:
                    raise CatalogError(
                        f"template {left['id']}: {key} differs between {reference_language}.json and {language}.json"
                    )


def validate_ids_lock(text: str, ids: Iterable[str]) -> list[str]:
    """Validate ``ids.lock`` (one id per line, sorted, unique) and check it holds every id."""
    locked = [line.strip() for line in text.splitlines() if line.strip()]
    for template_id in locked:
        if not ID_PATTERN.fullmatch(template_id):
            raise CatalogError(f"{IDS_LOCK_FILENAME}: invalid id {template_id!r}")
    if locked != sorted(set(locked)):
        raise CatalogError(f"{IDS_LOCK_FILENAME} must be sorted and contain each id once")
    missing = sorted(set(ids) - set(locked))
    if missing:
        raise CatalogError(f"{IDS_LOCK_FILENAME} is missing: {', '.join(missing)}")
    return locked


# --------------------------------------------------------------------------
# Catalog object and loading
# --------------------------------------------------------------------------


class Catalog:
    """Validated templates per language (``fr`` and ``en``)."""

    def __init__(self, templates: Mapping[str, Iterable[dict[str, Any]]] | None = None) -> None:
        templates = templates or {}
        self.templates: dict[str, tuple[dict[str, Any], ...]] = {
            language: tuple(templates.get(language, ())) for language in LANGUAGES
        }

    @property
    def is_empty(self) -> bool:
        return not any(self.templates.values())

    def for_language(self, requested: Any) -> tuple[str, tuple[dict[str, Any], ...]]:
        """Return the resolved language and its templates (retired included)."""
        language = resolve_language(requested)
        return language, self.templates.get(language, ())

    def index(self, requested: Any = None) -> dict[str, dict[str, Any]]:
        """Templates by id in the resolved language (retired included)."""
        return {template["id"]: template for template in self.for_language(requested)[1]}

    def get(self, template_id: str, requested: Any = None) -> dict[str, Any] | None:
        """Resolve a template id, retired templates included."""
        return self.index(requested).get(template_id)


EMPTY_CATALOG = Catalog()


def public_template(template: dict[str, Any]) -> dict[str, Any]:
    """Return the client projection of a template: everything except ``sources``."""
    return {key: deepcopy(value) for key, value in template.items() if key != "sources"}


def _reject_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise CatalogError(f"duplicate key {key!r}")
        result[key] = value
    return result


def parse_json(text: str, where: str) -> Any:
    try:
        return json.loads(text, object_pairs_hook=_reject_duplicate_keys)
    except CatalogError as exc:
        raise CatalogError(f"{where}: {exc}") from exc
    except ValueError as exc:
        raise CatalogError(f"{where} is not valid JSON: {exc}") from exc


def load_catalog(directory: Path) -> Catalog:
    """Load and validate the catalog in ``directory`` (blocking I/O).

    Returns an empty catalog when no language file exists. Raises
    ``CatalogError`` when the files are present but incomplete or invalid.
    ``ids.lock`` is checked when present.
    """
    directory = Path(directory)
    paths = {language: directory / f"{language}.json" for language in LANGUAGES}
    present = [language for language, path in paths.items() if path.is_file()]
    if not present:
        return EMPTY_CATALOG
    missing = [f"{language}.json" for language in LANGUAGES if language not in present]
    if missing:
        raise CatalogError(f"catalog is incomplete, missing: {', '.join(missing)}")
    by_language: dict[str, list[dict[str, Any]]] = {}
    for language, path in paths.items():
        by_language[language] = validate_document(
            parse_json(path.read_text(encoding="utf-8"), path.name), language
        )
    check_consistency(by_language)
    lock = directory / IDS_LOCK_FILENAME
    if lock.is_file():
        validate_ids_lock(lock.read_text(encoding="utf-8"), (t["id"] for t in by_language[LANGUAGES[0]]))
    return Catalog({language: tuple(templates) for language, templates in by_language.items()})


def load_catalog_or_empty(directory: Path, logger: logging.Logger | None = None) -> Catalog:
    """Load the catalog; log a clear error and return an empty catalog when invalid (blocking I/O)."""
    logger = logger or _LOGGER
    try:
        catalog = load_catalog(directory)
    except (CatalogError, OSError, UnicodeDecodeError) as exc:
        logger.error("Household Maintenance task catalog is invalid and was not loaded: %s", exc)
        return EMPTY_CATALOG
    if catalog.is_empty:
        logger.debug("Household Maintenance task catalog not found in %s; catalog is empty", directory)
    return catalog

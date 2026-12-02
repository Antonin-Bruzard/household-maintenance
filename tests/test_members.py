"""Unit tests for household members, member_id, postpone, undo, icons and v5→v6 migration (no Home Assistant)."""
from __future__ import annotations

import importlib.util
import sys
import unittest
from copy import deepcopy
from datetime import UTC, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
COMPONENT = ROOT / "custom_components" / "household_maintenance"


def _load(name: str, filename: str):
    spec = importlib.util.spec_from_file_location(name, COMPONENT / filename)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


model = _load("household_maintenance_model_members", "model.py")
catalog = _load("household_maintenance_catalog_members", "catalog.py")

NOW = datetime(2026, 12, 2, 12, 0, tzinfo=UTC)


def at(days: float = 0, hours: float = 0, minutes: float = 0) -> str:
    return model.iso(NOW + timedelta(days=days, hours=hours, minutes=minutes))


def make(title: str = "Task", **payload) -> dict:
    payload.setdefault("recurrence", {"type": "interval", "days": 30})
    if payload["recurrence"]["type"] == "interval":
        payload.setdefault("due_at", at(days=40))
    return model.build_task({"title": title, **payload}, task_id=title, now=NOW)


class MemberBuildTest(unittest.TestCase):
    def test_builds_and_trims(self) -> None:
        built = model.build_member({"name": "  Alice  "}, member_id="m1")
        self.assertEqual(built["name"], "Alice")
        self.assertEqual(built["icon"], None)
        self.assertEqual(built["color"], None)
        self.assertEqual(built["person_entity_id"], None)
        self.assertFalse(built["archived"])

    def test_name_bounds(self) -> None:
        for bad in ("", "   ", None, 3, "x" * 41):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                model.build_member({"name": bad}, member_id="m1")

    def test_name_is_unique_case_insensitive_among_active(self) -> None:
        existing = [model.build_member({"name": "Alice"}, member_id="a")]
        with self.assertRaises(ValueError):
            model.build_member({"name": "alice"}, member_id="b", members=existing)
        # An archived member no longer blocks the name.
        archived = [model.archive_member(model.build_member({"name": "Alice"}, member_id="a"))]
        model.build_member({"name": "ALICE"}, member_id="b", members=archived)

    def test_icon_and_color_validation(self) -> None:
        self.assertEqual(model.build_member({"name": "A", "icon": "mdi:broom", "color": "#aabbcc"}, member_id="m")["color"], "#AABBCC")
        for bad in ("mdi:Broom", "mdi:has space", "x" * 65, "Mdi:broom", "mdi:"):
            with self.subTest(icon=bad), self.assertRaises(ValueError):
                model.build_member({"name": "A", "icon": bad}, member_id="m")
        for bad in ("aabbcc", "#12345", "#1234567", "#gggggg", "#12345g"):
            with self.subTest(color=bad), self.assertRaises(ValueError):
                model.build_member({"name": "A", "color": bad}, member_id="m")

    def test_person_entity_id_must_be_person(self) -> None:
        with self.assertRaises(ValueError):
            model.build_member({"name": "A", "person_entity_id": "sensor.x"}, member_id="m")
        with self.assertRaises(ValueError):
            model.build_member({"name": "A", "person_entity_id": "person.x"}, member_id="m", person_entity_ids={"person.y"})
        model.build_member({"name": "A", "person_entity_id": "person.x"}, member_id="m", person_entity_ids={"person.x"})

    def test_max_20_active_members(self) -> None:
        members = [model.build_member({"name": f"M{i}"}, member_id=f"m{i}") for i in range(20)]
        with self.assertRaises(ValueError):
            model.build_member({"name": "Overflow"}, member_id="over", members=members)
        # Archiving one frees a slot.
        members[0] = model.archive_member(members[0])
        model.build_member({"name": "Overflow"}, member_id="over", members=members)

    def test_rejects_unknown_fields(self) -> None:
        with self.assertRaises(ValueError):
            model.build_member({"name": "A", "archived": False}, member_id="m")


class MemberUpdateTest(unittest.TestCase):
    def setUp(self) -> None:
        self.member = model.build_member({"name": "Alice"}, member_id="m1")

    def test_update_fields(self) -> None:
        updated = model.apply_member_changes(
            self.member, {"name": "Bob", "icon": "mdi:account", "color": "#ff0000"}, members=[self.member]
        )
        self.assertEqual(updated["name"], "Bob")
        self.assertEqual(updated["icon"], "mdi:account")
        self.assertEqual(updated["color"], "#FF0000")
        self.assertEqual(self.member["name"], "Alice")

    def test_update_keeps_own_name(self) -> None:
        updated = model.apply_member_changes(self.member, {"name": "Alice"}, members=[self.member])
        self.assertEqual(updated["name"], "Alice")

    def test_update_name_conflict_with_other_member(self) -> None:
        other = model.build_member({"name": "Bob"}, member_id="m2")
        with self.assertRaises(ValueError):
            model.apply_member_changes(self.member, {"name": "bob"}, members=[self.member, other])

    def test_archive_never_deletes(self) -> None:
        archived = model.archive_member(self.member)
        self.assertTrue(archived["archived"])
        self.assertEqual(archived["name"], "Alice")

    def test_update_rejects_empty_and_unknown(self) -> None:
        for changes in ({}, {"archived": True}, {"id": "x"}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                model.apply_member_changes(self.member, changes, members=[self.member])


class ResolveMemberTest(unittest.TestCase):
    def setUp(self) -> None:
        self.alice = model.build_member({"name": "Alice"}, member_id="a")
        self.bob = model.build_member({"name": "Bob"}, member_id="b")

    def test_required_when_members_exist(self) -> None:
        with self.assertRaises(ValueError):
            model.resolve_member_id([self.alice], None, required=True)

    def test_not_required_without_members(self) -> None:
        self.assertIsNone(model.resolve_member_id([], None, required=True))

    def test_must_name_active_member(self) -> None:
        self.assertEqual(model.resolve_member_id([self.alice], "a", required=True), "a")
        for bad in ("nope", "b"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                model.resolve_member_id([self.alice], bad, required=True)
        archived = model.archive_member(self.alice)
        with self.assertRaises(ValueError):
            model.resolve_member_id([archived], "a", required=True)

    def test_optional_when_not_required(self) -> None:
        self.assertIsNone(model.resolve_member_id([self.alice], None, required=False))


class CompletionMemberTest(unittest.TestCase):
    def test_completion_records_member(self) -> None:
        task = make()
        done = model.apply_completion(task, now=NOW, user_id="u1", member_id="m1")
        self.assertEqual(done["history"][-1]["member_id"], "m1")
        self.assertEqual(done["history"][-1]["kind"], "completed")
        self.assertEqual(done["history"][-1]["user_id"], "u1")


class PostponeTest(unittest.TestCase):
    def test_postpone_sets_due_and_records_entry(self) -> None:
        task = make(due_at=at(days=-1))
        postponed = model.apply_postpone(task, now=NOW, until=at(days=10), member_id="m1", user_id="u1")
        self.assertEqual(postponed["due_at"], at(days=10))
        self.assertEqual(postponed["history"][-1], {
            "kind": "postponed",
            "at": at(),
            "from_due": at(days=-1),
            "to_due": at(days=10),
            "member_id": "m1",
            "user_id": "u1",
        })

    def test_until_must_be_future_and_bounded(self) -> None:
        task = make(due_at=at(days=-1))
        for bad in (at(days=0), at(hours=-1), at(days=366)):
            with self.subTest(until=bad), self.assertRaises(ValueError):
                model.apply_postpone(task, now=NOW, until=bad, member_id=None, user_id="u1")

    def test_dormant_triggered_and_unscheduled_once_refused(self) -> None:
        triggered = make(recurrence={"type": "triggered"})
        with self.assertRaises(ValueError):
            model.apply_postpone(triggered, now=NOW, until=at(days=1), member_id=None, user_id="u1")
        once = make(recurrence={"type": "once"})
        with self.assertRaises(ValueError):
            model.apply_postpone(once, now=NOW, until=at(days=1), member_id=None, user_id="u1")

    def test_weekly_bound_to_next_occurrence(self) -> None:
        # Monday 2026-11-30; weekdays [0] = Monday 18:00, due the 30th at 18:00.
        anchor = "2026-11-30"
        weekly = model.build_task(
            {"title": "Weekly", "recurrence": {"type": "weekly", "weekdays": [0], "every_weeks": 1, "time": "18:00"}},
            task_id="w",
            now=NOW,
        )
        weekly["anchor"] = anchor
        weekly["due_at"] = model.iso(datetime(2026, 11, 30, 18, 0, tzinfo=UTC))
        # Next occurrence is Monday 2026-12-07 18:00 (strictly after due).
        ok = model.apply_postpone(weekly, now=NOW, until="2026-12-07T17:00:00+00:00", member_id=None, user_id="u1")
        self.assertEqual(ok["due_at"], "2026-12-07T17:00:00+00:00")
        with self.assertRaises(ValueError):
            model.apply_postpone(weekly, now=NOW, until="2026-12-08T00:00:00+00:00", member_id=None, user_id="u1")

    def test_postponed_entry_excluded_from_duration_and_completion(self) -> None:
        task = make(due_at=at(days=-1))
        completed = model.apply_completion(task, now=NOW - timedelta(days=5), user_id="u1", actual_minutes=12)
        postponed = model.apply_postpone(completed, now=NOW, until=at(days=10), member_id="m1", user_id="u1")
        self.assertEqual(model.latest_completion(postponed), at(days=-5))
        self.assertEqual(len(model.measured_history(postponed)), 1)
        self.assertEqual(model.present(postponed, NOW)["last_completed_at"], at(days=-5))


class UndoTest(unittest.TestCase):
    def _snapshot(self, task_before, task_after, **overrides):
        kwargs = {
            "token": "tok",
            "user_id": "u1",
            "last_member_id_before": None,
            "now": NOW,
        }
        kwargs.update(overrides)
        return model.make_undo_snapshot(task_before, task_after, **kwargs)

    def test_restores_exactly(self) -> None:
        before = make(due_at=at(days=-1))
        done = model.apply_completion(before, now=NOW, user_id="u1", member_id="m1")
        snapshot = self._snapshot(before, done)
        restored = model.apply_undo(done, snapshot, now=NOW)
        self.assertEqual(restored, before)

    def test_expiry_with_injected_clock(self) -> None:
        before = make(due_at=at(days=-1))
        done = model.apply_completion(before, now=NOW, user_id="u1")
        snapshot = self._snapshot(before, done)
        # 59 s later is fine; 61 s later is refused.
        model.apply_undo(done, snapshot, now=NOW + timedelta(seconds=59))
        with self.assertRaisesRegex(ValueError, "expired"):
            model.apply_undo(done, snapshot, now=NOW + timedelta(seconds=61))

    def test_refused_when_task_changed(self) -> None:
        before = make(due_at=at(days=-1))
        done = model.apply_completion(before, now=NOW, user_id="u1")
        snapshot = self._snapshot(before, done)
        changed = model.apply_changes(done, {"title": "Changed"}, now=NOW + timedelta(seconds=1))
        with self.assertRaisesRegex(ValueError, "changed"):
            model.apply_undo(changed, snapshot, now=NOW)

    def test_single_use(self) -> None:
        before = make(due_at=at(days=-1))
        done = model.apply_completion(before, now=NOW, user_id="u1")
        snapshot = self._snapshot(before, done)
        registry = model.UndoRegistry()
        registry.record(snapshot)
        registry.pop("tok", now=NOW)
        with self.assertRaises(ValueError):
            registry.pop("tok", now=NOW)

    def test_author_check(self) -> None:
        before = make()
        done = model.apply_completion(before, now=NOW, user_id="u1")
        snapshot = self._snapshot(before, done, user_id="u1")
        self.assertTrue(model.can_undo(snapshot, "u1", False))
        self.assertTrue(model.can_undo(snapshot, "u2", True))
        self.assertFalse(model.can_undo(snapshot, "u2", False))


class DisplayIconTest(unittest.TestCase):
    def _template(self, icon=None):
        template = {"id": "tpl", "icon": icon}
        return template

    def test_four_priority_levels(self) -> None:
        area_icons = {"kitchen": "mdi:fridge"}
        # 1. task icon
        task = make(icon="mdi:pot")
        self.assertEqual(model.display_icon(task, self._template("mdi:pan"), area_icons), "mdi:pot")
        # 2. template icon
        task = make(area_id="kitchen")
        self.assertEqual(model.display_icon(task, self._template("mdi:pan"), area_icons), "mdi:pan")
        # 3. area icon
        task = make(area_id="kitchen")
        self.assertEqual(model.display_icon(task, self._template(None), area_icons), "mdi:fridge")
        # 4. default
        task = make()
        self.assertEqual(model.display_icon(task, self._template(None), area_icons), "mdi:broom")

    def test_projection_adds_display_icon(self) -> None:
        task = make(icon="mdi:pot")
        self.assertEqual(model.present(task, NOW)["display_icon"], "mdi:pot")


class MigrationV5V6Test(unittest.TestCase):
    def _v5(self):
        return {
            "tasks": [
                {
                    "id": "t1",
                    "title": "Smoke",
                    "recurrence": {"type": "interval", "days": 30},
                    "due_at": "2030-01-01T00:00:00+00:00",
                    "history": [
                        {"completed_at": "2029-01-01T00:00:00+00:00", "actual_minutes": 10, "user_id": "u1", "declared": False},
                        {"completed_at": "2029-02-01T00:00:00+00:00", "actual_minutes": None, "user_id": None, "declared": True},
                    ],
                }
            ]
        }

    def test_migrates_to_v6(self) -> None:
        migrated = model.migrate_v5_to_v6(self._v5())
        self.assertEqual(set(migrated), {"tasks", "members", "last_member_id"})
        self.assertEqual(migrated["members"], [])
        self.assertIsNone(migrated["last_member_id"])
        task = migrated["tasks"][0]
        self.assertIsNone(task["icon"])
        self.assertEqual(task["history"][0]["kind"], "completed")
        self.assertIsNone(task["history"][0]["member_id"])
        self.assertEqual(task["history"][1]["kind"], "completed")
        self.assertTrue(task["history"][1]["declared"])

    def test_chain_from_v1(self) -> None:
        v1 = {
            "data_version": 1,
            "tasks": [
                {
                    "id": "old",
                    "title": "Gutters",
                    "priority": "high",
                    "due_at": "2026-11-10T09:00:00+00:00",
                    "recurrence_days": 365,
                    "completed_at": "2025-11-10T09:00:00+00:00",
                }
            ],
        }
        data = model.migrate_v2_to_v3(model.migrate_v1_to_v2(v1))
        data = model.migrate_v3_to_v4(data)
        data = model.migrate_v4_to_v5(data)
        data = model.migrate_v5_to_v6(data)
        task = data["tasks"][0]
        self.assertEqual(task["history"][0]["kind"], "completed")
        self.assertIsNone(task["history"][0]["member_id"])
        self.assertIn("icon", task)
        self.assertIn("members", data)
        model.validate_stored_task(task)

    def test_empty_and_invalid(self) -> None:
        self.assertEqual(model.migrate_v5_to_v6(None), {"tasks": [], "members": [], "last_member_id": None})
        with self.assertRaises(ValueError):
            model.migrate_v5_to_v6({"tasks": "nope"})


class CatalogIconTest(unittest.TestCase):
    def test_optional_icon_accepted(self) -> None:
        template = {
            "id": "kitchen-hood-filter",
            "revision": 1,
            "retired": False,
            "category": "kitchen",
            "room_kinds": ["kitchen"],
            "defaults": {
                "title": "Clean the filter",
                "description": None,
                "recurrence": {"type": "interval", "days": 45},
                "advance_notice_days": 7,
                "estimated_minutes": 15,
                "effort": "low",
                "concrete_risk": False,
            },
            "frequency": {"min_days": 30, "max_days": 60, "reason": "R"},
            "recommendations": {"why": "Because.", "steps": ["a", "b", "c"], "materials": [], "precautions": []},
            "sources": [{"title": "S", "url": "https://example.com/x", "covers": ["frequency"]}],
            "icon": "mdi:air-filter",
        }
        validated = catalog.validate_template(deepcopy(template))
        self.assertEqual(validated["icon"], "mdi:air-filter")

    def test_invalid_icon_rejected(self) -> None:
        template = {
            "id": "kitchen-hood-filter",
            "revision": 1,
            "retired": False,
            "category": "kitchen",
            "room_kinds": ["kitchen"],
            "defaults": {
                "title": "Clean the filter",
                "description": None,
                "recurrence": {"type": "interval", "days": 45},
                "advance_notice_days": 7,
                "estimated_minutes": 15,
                "effort": "low",
                "concrete_risk": False,
            },
            "frequency": {"min_days": 30, "max_days": 60, "reason": "R"},
            "recommendations": {"why": "Because.", "steps": ["a", "b", "c"], "materials": [], "precautions": []},
            "sources": [{"title": "S", "url": "https://example.com/x", "covers": ["frequency"]}],
            "icon": "not-an-icon",
        }
        with self.assertRaises(catalog.CatalogError):
            catalog.validate_template(template)


_TEMPLATE_WITH_ICON = {
    "id": "kitchen-hood-filter",
    "revision": 1,
    "retired": False,
    "category": "kitchen",
    "room_kinds": ["kitchen"],
    "defaults": {
        "title": "Clean the filter",
        "description": None,
        "recurrence": {"type": "interval", "days": 45},
        "advance_notice_days": 7,
        "estimated_minutes": 15,
        "effort": "low",
        "concrete_risk": False,
    },
    "frequency": {"min_days": 30, "max_days": 60, "reason": "R"},
    "recommendations": {"why": "Because.", "steps": ["a", "b", "c"], "materials": [], "precautions": []},
    "sources": [{"title": "S", "url": "https://example.com/x", "covers": ["frequency"]}],
    "icon": "mdi:air-filter",
}


class ActivationIconTest(unittest.TestCase):
    def test_explicit_icon_is_kept(self) -> None:
        task = model.activate_template(
            deepcopy(_TEMPLATE_WITH_ICON),
            {"template_id": "kitchen-hood-filter", "icon": "mdi:pot"},
            task_id="t",
            now=NOW,
        )
        self.assertEqual(task["icon"], "mdi:pot")
        self.assertEqual(model.present(task, NOW)["display_icon"], "mdi:pot")

    def test_no_icon_falls_back_to_template_icon(self) -> None:
        task = model.activate_template(
            deepcopy(_TEMPLATE_WITH_ICON),
            {"template_id": "kitchen-hood-filter"},
            task_id="t",
            now=NOW,
        )
        self.assertIsNone(task["icon"])
        presented = model.present(task, NOW, {"kitchen-hood-filter": _TEMPLATE_WITH_ICON})
        self.assertEqual(presented["display_icon"], "mdi:air-filter")


if __name__ == "__main__":
    unittest.main()

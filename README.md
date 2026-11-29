# Household Maintenance

[![HACS validation](https://github.com/Antonin-Bruzard/household-maintenance/actions/workflows/validate.yml/badge.svg)](https://github.com/Antonin-Bruzard/household-maintenance/actions/workflows/validate.yml)

Local-first Home Assistant custom integration for every household task: periodic maintenance (smoke detectors, filters, gutters) and everyday chores alike. It stores only task metadata in Home Assistant's local `.storage`, exposes domain WebSocket commands, and provides a management panel plus a Lovelace summary card. No cloud service, analytics, equipment control, credential, or token is used.

![Household Maintenance logo](assets/logo.svg)

## Install with HACS

1. In **HACS → Integrations → ⋮ → Custom repositories**, add `Antonin-Bruzard/household-maintenance` with category **Integration**.
2. Install **Household Maintenance** and restart Home Assistant.
3. Go to **Settings → Devices & services → Add integration**, search for **Household Maintenance**, and complete the single local setup flow.
4. Open the **Maintenance** sidebar panel. It appears for every Home Assistant user, administrator or not.

In the panel, every user can:

- see the tasks in the computed order (see [Computed order](#computed-order)) or sorted by due date;
- search by title and filter by status and by area;
- open a task's details, including its completion history;
- mark any task as done (**Fait**), optionally with the actual duration in minutes.

Only administrators see the controls to create, edit, delete and trigger tasks; they are not shown to other users (see [Permissions](#permissions)). The task form covers every field of the [data model](#data-model): title, description, area, recurrence, due date, advance notice, estimated duration, effort, assignees and concrete risk. Assignees are picked from the Home Assistant users; leaving none selected keeps the task unassigned. Assignee names are shown when they are known, and no per-person lateness statistics are displayed.

The panel and the card refresh after every change through the `household_maintenance/subscribe` command, and every five minutes because statuses depend on the date. Labels are in French and dates are shown in the user's local time (or the server time zone when the Home Assistant profile asks for it). The frontend is plain JavaScript served by the integration: it loads nothing from the network.

A GitHub Release is not required for a HACS custom repository. This integration is not submitted to the default HACS catalog.

## Lovelace card

Add the served JavaScript resource once in **Settings → Dashboards → Resources**:

```yaml
url: /household_maintenance/household-maintenance-card.js
type: module
```

Then use:

```yaml
type: custom:household-maintenance-card
limit: 3
```

| Option | Default | Notes |
|---|---|---|
| `limit` | `3` | Number of tasks shown, an integer from 1 to 20. Any other value is rejected with a configuration error. |

The card shows the first `limit` tasks of the computed order whose status is `overdue`, `due_today` or `upcoming`, each with its title, status, area and estimated duration. Every task has a **Fait** button that any user can press. The small minutes field next to it is optional: type the actual duration (1 to 1440 minutes) before pressing **Fait** (or press Enter in the field), or leave it empty to complete the task without a duration. The link at the bottom opens the panel (`/household-maintenance`).

The card is a summary only: creating, editing, deleting, filtering and sorting tasks happen in the panel.

## Data model

Tasks are stored locally with `homeassistant.helpers.storage.Store` under the key `household_maintenance.tasks` (storage version 2). A task contains:

| Field | Type | Notes |
|---|---|---|
| `id` | string | Generated UUID. |
| `title` | string | Required, trimmed. |
| `description` | string or null | Optional free text. |
| `area_id` | string or null | Id of a Home Assistant area (area registry). Null means no area. Unknown ids are rejected. |
| `recurrence` | object | `{"type": "interval", "days": N}` (N ≥ 1), `{"type": "once"}` or `{"type": "triggered"}`. Required on create. |
| `due_at` | ISO 8601 string with timezone, or null | Stored in UTC. Required for `interval`; optional for `once`; set only by triggering for `triggered`. |
| `advance_notice_days` | integer ≥ 0 | Default 7. Width of the "upcoming" window. |
| `estimated_minutes` | integer 1–600 or null | Expected duration. Tasks of 10 minutes or less are surfaced earlier. |
| `effort` | `low`, `medium`, `high` | Default `medium`. |
| `assignees` | list of Home Assistant user ids | Default empty, meaning unassigned. Never filled automatically. Unknown ids are rejected. |
| `concrete_risk` | boolean | Default false. True when skipping the task has a real consequence (safety, damage). |
| `history` | list | One entry per completion: `{"completed_at", "actual_minutes", "user_id"}`. |
| `done_at` | ISO string or null | Set when a `once` task is completed. |
| `created_at`, `updated_at` | ISO strings | Maintained by the integration. |

The API projection adds two computed fields: `status` and `last_completed_at` (the latest history entry, or null). No per-person lateness statistics are computed or exposed.

### Recurrence types

- **interval** — completing the task sets `due_at` to the completion time plus `days`.
- **once** — completing the task marks it `done`. It keeps its history but is no longer listed by default.
- **triggered** — the task has no due date (`dormant`) until something triggers it, which sets `due_at` to now. Triggering a task that is already pending keeps its original due date. Completing it returns it to `dormant`. In this version a task is triggered through the `household_maintenance/trigger` command; a Home Assistant action for automations is planned.

### Statuses

Statuses compare calendar days in the Home Assistant time zone.

| Status | Meaning |
|---|---|
| `overdue` | Due on a day before today. |
| `due_today` | Due today (even if the time of day has passed). |
| `upcoming` | Due within `advance_notice_days` days. |
| `scheduled` | Due later than the notice window. |
| `unscheduled` | A `once` task without a due date. |
| `dormant` | A `triggered` task that has not been triggered. |
| `done` | A completed `once` task. |

### Computed order

`sort: "computed"` (the default) orders tasks as follows:

1. Tasks with `concrete_risk` that are `overdue` or `due_today`.
2. Other `overdue` tasks, most late first *relative to their frequency*: days late ÷ `days` for `interval` tasks, days late ÷ 7 otherwise.
3. `due_today` tasks.
4. Short `upcoming` tasks (`estimated_minutes` ≤ 10).
5. Everything else by `due_at` ascending, tasks without a due date last.
6. `dormant`, then `done` tasks.

Ties are broken by title (case-insensitive). `sort: "due"` orders by `due_at` only (no due date last, `done` at the end).

### Migration from storage version 1

Version 1 stores are migrated automatically when the integration loads, through the `Store` migration mechanism:

- `recurrence_days` becomes `{"type": "interval", "days": …}`;
- `priority` `critical` or `high` becomes `concrete_risk: true`, any other value `false`; `priority` is removed;
- a non-null `completed_at` becomes one history entry with `actual_minutes` and `user_id` set to null;
- new fields get their default values.

## Permissions

- Every authenticated Home Assistant user, whatever their role, can see the panel, list tasks, subscribe to updates, and mark **any** task as done, including a task assigned to someone else. The history entry records who completed it.
- Creating, updating, triggering and deleting tasks requires a Home Assistant administrator. Other users receive the `unauthorized` error.
- There is no anonymous access: every command goes through the authenticated Home Assistant WebSocket connection.

## WebSocket API

| Command | Who | Parameters | Result |
|---|---|---|---|
| `household_maintenance/list` | any user | optional `status`: `all` (default, every task except `done`), `overdue`, `due_today`, `upcoming`, `scheduled`, `unscheduled`, `dormant`, `done`; optional `sort`: `computed` (default) or `due` | `{"tasks": [...], "panel_path": "household-maintenance"}` |
| `household_maintenance/complete` | any user | `task_id`, optional `actual_minutes` (integer 1–1440 or null) | the updated task |
| `household_maintenance/subscribe` | any user | — | an event message (`{"event_type": "household_maintenance_updated", "data": {"action", "task_id"}}`) after each change; cancel with `unsubscribe_events` |
| `household_maintenance/create` | admin | `title`, `recurrence`, plus any optional field from the data model | the created task |
| `household_maintenance/update` | admin | `task_id`, `changes` (object with any editable field from the data model) | the updated task |
| `household_maintenance/trigger` | admin | `task_id` of a `triggered` task | the updated task |
| `household_maintenance/delete` | admin | `task_id` | `{"task_id": ...}` |

The user recorded in a completion's history is always the authenticated user of the WebSocket connection; it cannot be supplied by the client.

Errors: `invalid_task` (invalid value, unknown area or user, unsupported field inside `changes`, triggering a non-triggered task, completing a task that is already done), `not_found` (unknown `task_id`), `unauthorized` (non-admin mutation), `not_loaded` (integration not configured), `invalid_format` (unknown command parameter, such as the removed `priority` on `create`).

Each successful change, completion included, fires the `household_maintenance_updated` event on the Home Assistant bus with `{"action", "task_id"}`. Home Assistant only lets administrators subscribe to custom events with `subscribe_events`; non-admin clients use `household_maintenance/subscribe` instead.

## Development and verification

The repository keeps the initial isolated prototype under `prototype/`; the Home Assistant runtime does **not** use its JSON file or HTTP demo API. Runtime data is owned by `homeassistant.helpers.storage.Store` under the integration storage key.

```bash
bash verify.sh
```

`verify.sh` runs the unit tests (including `tests/test_model_v2.py`, which tests the Home Assistant-free task model in `model.py`), checks repository structure and Python/JavaScript syntax, and runs the legacy prototype regression tests. `.github/workflows/validate.yml` also runs Hassfest and HACS validation, and a `home-assistant-runtime` job that starts a disposable Home Assistant Core 2024.7.4 container seeded with a version 1 store, then uses `scripts/verify_ha_runtime.py` to check the migration, the v2 WebSocket contract, the administrator/member permission split with a local non-admin user, and that tasks and completion history survive a restart.

For a disposable Home Assistant development instance, copy the repository's `custom_components/household_maintenance` directory into that instance's `config/custom_components/`, start Home Assistant, add the integration through Settings, create a task in the panel, restart the disposable instance, and confirm the task remains. Do not test against a production Home Assistant instance.

## License

MIT. See [LICENSE](LICENSE).

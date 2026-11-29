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

The integration loads the card automatically on every dashboard, in storage and YAML mode alike: no Lovelace resource is needed.

> If you added the resource `/household_maintenance/household-maintenance-card.js` by hand before version 1.1.0, you can delete it in **Settings → Dashboards → ⋮ → Resources**. Keeping it does no harm: the card is only defined once.

To add the card from the interface, open a dashboard, choose **Edit dashboard → Add card** and pick **Household Maintenance**. The card picker shows a live preview with your real tasks, or « Rien à faire bientôt » when none needs attention; the **Fait** button does nothing in the preview. The visual editor then sets every option below, and switching to the YAML editor and back keeps the configuration.

In YAML:

```yaml
type: custom:household-maintenance-card
title: Maison
limit: 5
statuses:
  - overdue
  - due_today
areas:
  - cuisine
  - salon
```

| Option | Default | Notes |
|---|---|---|
| `limit` | `3` | Number of tasks shown, an integer from 1 to 20, applied after the status and area filters. Any other value is rejected with a configuration error. |
| `title` | `Maintenance` | Card header text. `""` hides the whole header, task count included. |
| `statuses` | `[overdue, due_today, upcoming]` | Statuses to show: a non-empty list taken from `overdue`, `due_today` and `upcoming`. Any other value is rejected with a configuration error. |
| `areas` | `[]` | Home Assistant `area_id`s to show. An empty list shows every task, including tasks without an area; otherwise only tasks of these areas are shown. An area deleted from Home Assistant is ignored without an error. |

Existing configurations with only `type` and `limit` keep working with the defaults above.

The card shows the first `limit` tasks of the computed order that match the filters, each with its title, status, area and estimated duration. The count in the header (« N à surveiller ») counts the tasks that match the filters, before `limit`. Every task has a **Fait** button that any user can press. The small minutes field next to it is optional: type the actual duration (1 to 1440 minutes) before pressing **Fait** (or press Enter in the field), or leave it empty to complete the task without a duration. The link at the bottom opens the panel (`/household-maintenance`).

The card is a summary only: creating, editing, deleting and sorting tasks happen in the panel.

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
- **triggered** — the task has no due date (`dormant`) until something triggers it, which sets `due_at` to now. Triggering a task that is already pending keeps its original due date. Completing it returns it to `dormant`. A task is triggered by the `household_maintenance.trigger` action (from an automation, see [Automations](#automations)) or the `household_maintenance/trigger` WebSocket command.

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
- The [actions](#actions) follow the same split: any user may call `household_maintenance.complete`; `household_maintenance.trigger` is refused for a non-admin user and allowed for administrators and for calls without a user (automations, scripts run by Home Assistant itself).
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

## Automations

The integration sends no notification itself. It gives automations two actions and one sensor; reminders are automations you write from the sensor.

### Actions

| Action | Who | Fields | Effect |
|---|---|---|---|
| `household_maintenance.trigger` | administrators, and calls without a user (automations) | `task_id` (required) | Makes a `triggered` task due now. A task that is already pending keeps its original due date. |
| `household_maintenance.complete` | any user, and calls without a user | `task_id` (required), `actual_minutes` (optional, integer 1–1440) | Records a completion, exactly like the `household_maintenance/complete` command. |

- The `user_id` of the history entry is the user who called the action. It is null when the call comes from an automation, an NFC tag or a physical button, because those calls carry no user.
- A script started from a dashboard by a non-admin user runs as that user, so `household_maintenance.trigger` is refused there; an automation runs without a user and is allowed.
- An unknown `task_id`, or an invalid operation (triggering a task that is not `triggered`, completing a `once` task that is already done), makes the action fail with a readable validation error, and the automation step stops with that message in the log.
- Each successful call fires `household_maintenance_updated` with `{"action", "task_id"}`, like the WebSocket commands.

Task ids are UUIDs. They are returned by the `household_maintenance/list` command and appear in the `tasks` attribute of the sensor below while a task is due.

### Due sensor

`sensor.household_maintenance_due` (icon `mdi:broom`) belongs to the **Household Maintenance** service device.

- **State:** the number of tasks that are `overdue` or `due_today`.
- **`tasks` attribute:** the first three tasks of the [computed order](#computed-order) whose status is `overdue`, `due_today` or `upcoming`, each reduced to `id`, `title`, `status`, `due_at`, `area_id`, `estimated_minutes` and `concrete_risk`.
- **Updates:** after every task change, at midnight in the Home Assistant time zone, and every 15 minutes, because statuses depend on the time.

### Example: washing machine finished → trigger a task

The examples use the classic automation syntax, which every supported Home Assistant version (2024.7 and later) accepts. Add them to `automations.yaml`, or paste them in the YAML mode of the automation editor without the leading `- `. Replace the entity ids and the task id with your own.

```yaml
- alias: Laundry finished, hang it out
  trigger:
    - platform: state
      entity_id: sensor.washing_machine_status
      to: "finished"
  action:
    - service: household_maintenance.trigger
      data:
        task_id: 3f0c6a52-8f1e-4c1a-9a43-2d2f7c4b9e10
```

The task (recurrence `triggered`) becomes `due_today`, appears in the sensor, and returns to `dormant` once someone completes it. Completing it from an NFC tag works the same way with a `tag` trigger and the `household_maintenance.complete` action.

### Example: a reminder built from the sensor

```yaml
- alias: Household tasks reminder
  trigger:
    - platform: time
      at: "18:30:00"
  condition:
    - condition: numeric_state
      entity_id: sensor.household_maintenance_due
      above: 0
  action:
    - service: notify.mobile_app_my_phone
      data:
        title: "{{ states('sensor.household_maintenance_due') }} household task(s) to do"
        message: >-
          {% for task in state_attr('sensor.household_maintenance_due', 'tasks')
             if task.status != 'upcoming' %}{{ task.title }}{% if task.status == 'overdue' %} (overdue){% endif %}{% if not loop.last %}, {% endif %}{% endfor %}
```

The reminder runs at 18:30 only when at least one task is due and lists up to three of them in the computed order. Change the time, the condition or the `notify` target to suit your household.

## Development and verification

The repository keeps the initial isolated prototype under `prototype/`; the Home Assistant runtime does **not** use its JSON file or HTTP demo API. Runtime data is owned by `homeassistant.helpers.storage.Store` under the integration storage key.

```bash
bash verify.sh
```

`verify.sh` runs the unit tests (including `tests/test_model_v2.py` and `tests/test_sensor_projection.py`, which test the Home Assistant-free task model and due-sensor projection in `model.py`), checks repository structure and Python/JavaScript syntax, and runs the legacy prototype regression tests. `.github/workflows/validate.yml` also runs Hassfest and HACS validation, and a `home-assistant-runtime` job that starts a disposable Home Assistant Core 2024.7.4 container seeded with a version 1 store, then uses `scripts/verify_ha_runtime.py` to check the migration, the v2 WebSocket contract, the administrator/member permission split with a local non-admin user, the `trigger` and `complete` actions (through `call_service` and through seeded event-driven automations), the due sensor, and that tasks and completion history survive a restart.

For a disposable Home Assistant development instance, copy the repository's `custom_components/household_maintenance` directory into that instance's `config/custom_components/`, start Home Assistant, add the integration through Settings, create a task in the panel, restart the disposable instance, and confirm the task remains. Do not test against a production Home Assistant instance.

## Releases and versioning

The integration's [manifest](custom_components/household_maintenance/manifest.json) defines its version as `MAJOR.MINOR.PATCH`. Choose the bump from the Conventional Commits included in the release:

- **Patch** for compatible fixes (`fix:`).
- **Minor** for compatible features (`feat:`).
- **Major** for incompatible changes (`!` in the commit header or a `BREAKING CHANGE:` footer), such as an incompatible store format, WebSocket contract change or removed action.

To publish a release:

1. From a clean Git working tree with the release tags fetched, run `python3 scripts/bump_version.py patch` (or use `minor`, `major`, or an explicit `X.Y.Z`). Add `--dry-run` to preview the version and changelog entry.
2. Review the generated entry in [CHANGELOG.md](CHANGELOG.md), commit it with the manifest change, and open a PR targeting `main`.
3. Merge the PR after the required checks pass. GitHub Actions creates the `vX.Y.Z` tag and [GitHub release](https://github.com/Antonin-Bruzard/household-maintenance/releases) on the merged commit, using that version's changelog entry as the release notes.

HACS detects the published GitHub releases for this custom repository and offers available updates. Install the update from HACS and restart Home Assistant.

## License

MIT. See [LICENSE](LICENSE).

# Household Maintenance

Local-first Home Assistant custom integration for every household task: periodic maintenance (smoke detectors, filters, gutters) and everyday chores alike. It stores only task metadata in Home Assistant's local `.storage`, exposes domain WebSocket commands, and provides a management panel plus a Lovelace summary card. No cloud service, analytics, equipment control, credential, or token is used.

![Household Maintenance logo](assets/logo.svg)

Requires **Home Assistant 2024.12.0** or newer.

## Install with HACS

1. In **HACS → Integrations → ⋮ → Custom repositories**, add `Antonin-Bruzard/household-maintenance` with category **Integration**.
2. Install **Household Maintenance** and restart Home Assistant.
3. Go to **Settings → Devices & services → Add integration**, search for **Household Maintenance**, and complete the single local setup flow.
4. Open the **Maintenance** sidebar panel. It appears for every Home Assistant user, administrator or not.

In the panel, every user can:

- see the tasks in the computed order (see [Computed order](#computed-order)) or sorted by due date, each with its display icon;
- search by title and filter by status and by area;
- open a task's details, including its completion history with the household member and the postponements;
- mark any task as done (**Fait**), optionally choosing the household member and the actual duration in minutes, and undo it within 60 seconds;
- postpone a dated task (**Reporter**), and undo the postponement within 60 seconds.

Tasks can also be linked to one or more Home Assistant NFC tags: scanning a linked tag completes the task (early if needed, with a confirmation on the phone that scanned), and a daily reminder at 20:00 (configurable) reminds the phones at home when a tagged task is due or late. See [NFC tags](#nfc-tags).

Only administrators see the controls to create, edit, delete and trigger tasks; they are not shown to other users (see [Permissions](#permissions)). The task form covers every field of the [data model](#data-model): title, description, area, recurrence, due date, advance notice, ideal window, estimated duration, effort, assignees, concrete risk and display icon and, when editing, a "last time done" date recorded as a [declared completion](#declared-completions). Assignees are picked from the Home Assistant users; leaving none selected keeps the task unassigned. Assignee names are shown when they are known, and no per-person lateness statistics are displayed. A third **Membres** tab, shown to administrators only, manages the [household members](#household-members) (create, edit, archive).

A task activated from the [catalog](#task-catalog) shows a **Recommendations** block in its details, visible to every user, with the template's current "why", steps, materials and precautions, even when the template is retired. When the template's recommended frequency has changed, administrators also see a banner offering to adopt or ignore the new interval (see [Frequency proposals](#frequency-proposals)).

### Catalog tab

Administrators get a second tab, **Catalogue**, hidden for other users. It lists the [task catalog](#task-catalog) in the user's language, with a category filter and a title search; retired templates are hidden. Each template shows its purpose, numbered steps, materials, precautions (highlighted), the recommended frequency with its reason, and the default effort, estimated duration and concrete risk. A badge **Actif ×N** shows how many tasks already link to the template, with the concerned areas.

An administrator activates a template either one at a time or in a group:

- **Activation unitaire** — **Activer** opens a form pre-filled with the template defaults: one or more areas (a multi-select of checkboxes; none checked means "no area" and creates a single task without an area), an optional due date, an optional "last time done", the frequency (interval templates only, with the recommended range shown alongside), and the editable title, estimated duration and assignees.
- **Activation groupée** — checking several templates and pressing **Activer la sélection** shows one row per template with one or more selectable areas, due date, "last time done" and frequency, validated with a single `household_maintenance/activate` carrying every item. The other fields of a row (due date, "last time done", frequency or fixed days) apply to every task of that row. The operation is all-or-nothing: on error no task is created, the error is shown and the table is kept.
- **Une tâche par zone** — for a template with N selected areas, N identical items are sent, each with its own `area_id`, in a single `household_maintenance/activate` call. If the total across all rows exceeds 50 items, validation is blocked and a message states how many tasks there are (« 54 tâches, le maximum est 50 par activation »).
- **Échéance laissée vide** — the date is computed by the backend (last time done plus frequency, otherwise now for a concrete-risk template, otherwise now plus frequency). The form shows this rule as help; nothing is computed on the client.
- A non-blocking warning appears for every checked area where the template is already active (for example « Déjà actif dans Salon, Cuisine »); validation stays possible. The submit button states the total (« Créer N tâches »).

The panel and the card refresh after every change through the `household_maintenance/subscribe` command, and every five minutes because statuses depend on the date. The panel and the card are bilingual: labels are in French or English, chosen by the Home Assistant language (`fr*` gives French, anything else English), and dates and numbers use the user's locale (`Intl`). The frontend is plain JavaScript served by the integration: it loads nothing from the network.

A GitHub Release is not required for a HACS custom repository. This integration is not submitted to the default HACS catalog.

## Sidebar entry

The **Maintenance** entry in the Home Assistant sidebar can be renamed and given another icon from **Settings → Devices & services → Household Maintenance → Configure**. Set the name (1 to 40 characters, spaces at the start and end are removed) and pick an icon; the change applies to the sidebar immediately, without restarting Home Assistant, and is kept across restarts. The panel's address (`/household-maintenance`) does not change.

## Lovelace card

The integration loads the card automatically on every dashboard, in storage and YAML mode alike: no Lovelace resource is needed.

> If you added the resource `/household_maintenance/household-maintenance-card.js` by hand before version 1.1.0, you can delete it in **Settings → Dashboards → ⋮ → Resources**. Keeping it does no harm: the card is only defined once.

The integration requests the panel and the card with a `?v=<version>` query string taken from `manifest.json`, so a browser or the Home Assistant frontend service worker never keeps an old copy after an update. The static files themselves stay at the bare `/household_maintenance/panel.js` and `/household_maintenance/household-maintenance-card.js` paths.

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
show:
  recurrence: true   # show the recurrence again
  postpone: false    # hide the Reporter button
```

| Option | Default | Notes |
|---|---|---|
| `limit` | `3` | Number of tasks shown, an integer from 1 to 20, applied after the status and area filters. Any other value is rejected with a configuration error. |
| `title` | `Maintenance` | Card header text. `""` hides the whole header, task count included. |
| `statuses` | `[overdue, due_today, due, upcoming]` | Statuses to show: a non-empty list taken from `overdue`, `due_today`, `due` and `upcoming`. Any other value is rejected with a configuration error. |
| `areas` | `[]` | Home Assistant `area_id`s to show. An empty list shows every task, including tasks without an area; otherwise only tasks of these areas are shown. An area deleted from Home Assistant is ignored without an error. |
| `show` | see below | Object of booleans choosing what each task row shows. Any unknown key, or a value that is not `true`/`false`, is rejected with a configuration error. Keys you omit keep their default. |

`show` keys and defaults (the card is light by default: icon, title, status, relative due date, area and duration, plus the buttons):

```yaml
show:
  status: true       # status pill
  due: true          # relative due date: "3 d late" (overdue tasks only, counted from the end of the ideal range), "due 2 d ago" (task still to do), "in 2 days"; beyond 14 days, a short date in the Home Assistant format; the full date is the tooltip. Nothing is added for a task due today (the status pill already says it)
  area: true         # area pill
  duration: true     # estimated duration ("≈ 15 min")
  recurrence: false  # recurrence text
  trigger: false     # linked sensor
  postpone: true     # Reporter button
```

The visual editor has a **Contenu affiché** section with one switch per key.

Existing configurations with only `type` and `limit` keep working with the defaults above.

The card, its visual editor and the card picker entry are bilingual, like the panel: French or English from the Home Assistant language. The card shows the first `limit` tasks of the computed order that match the filters, each with its display icon, title, status, relative due date, area and estimated duration (see `show`). The count in the header (« N à surveiller ») counts the tasks that match the filters, before `limit`. Every task has a **Fait** button that any user can press: it opens the same popup as the panel (household member and actual duration), and the result can be undone within 60 seconds. A dated task also has a **Reporter** button. The link at the bottom opens the panel (`/household-maintenance`).

The card is a summary only: creating, editing, deleting and sorting tasks happen in the panel.

## Data model

Tasks are stored locally with `homeassistant.helpers.storage.Store` under the key `household_maintenance.tasks` (storage version 8). A task contains:

| Field | Type | Notes |
|---|---|---|
| `id` | string | Generated UUID. |
| `title` | string | Required, trimmed. |
| `description` | string or null | Optional free text. |
| `area_id` | string or null | Id of a Home Assistant area (area registry). Null means no area. Unknown ids are rejected. |
| `recurrence` | object | `{"type": "interval", "days": N}` (N ≥ 1), `{"type": "weekly", "weekdays": [...], "every_weeks": N, "time": "HH:MM"}`, `{"type": "once"}` or `{"type": "triggered"}`. Required on create. |
| `trigger` | object or null | Only on `triggered` tasks. Either `{"type": "state", "entity_id": "domain.object", "to": "value"}` (fires on a transition to `to`) or `{"type": "cycle_end", "entity_id": "sensor.power", "start_above_w": X, "start_for_min": N, "end_below_w": Y, "end_for_min": Z, "end_count": 1, "max_minutes": 0}` (starts above X W for N minutes, fires after staying below Y W for Z minutes, see [Cycle end settings](#cycle-end-settings)). The entity must exist and a non-`triggered` task refuses a trigger (`invalid_task`). |
| `notify` | object or null | Optional [notification](#notifications) settings. Null (the default) never notifies. |
| `due_at` | ISO 8601 string with timezone, or null | Stored in UTC. Required for `interval`; computed as the next occurrence for `weekly` when absent; optional for `once`; set only by triggering for `triggered`. |
| `anchor` | ISO date (`YYYY-MM-DD`) or null | For `weekly` only: the Monday of the reference week, set automatically at creation or activation so `every_weeks > 1` stays stable. Null for every other type. |
| `advance_notice_days` | integer ≥ 0 | Default 7. Width of the "upcoming" window. |
| `grace_days` | integer 0–365 | Default 0. Ideal window after `due_at` during which the task is still `due` rather than `overdue`. Activated `interval` tasks default to `max(0, max_days - days)` of their template. |
| `estimated_minutes` | integer 1–600 or null | Expected duration. Tasks of 10 minutes or less are surfaced earlier. |
| `effort` | `low`, `medium`, `high` | Default `medium`. |
| `assignees` | list of Home Assistant user ids | Default empty, meaning unassigned. Never filled automatically. Unknown ids are rejected. |
| `concrete_risk` | boolean | Default false. True when skipping the task has a real consequence (safety, damage). |
| `icon` | string or null | Optional display icon (`mdi:<name>`). Null by default; falls back to the template, the area or `mdi:broom` (see `display_icon` below). |
| `tags` | list of strings | Home Assistant NFC tag ids linked to the task. Empty by default; a tag can be linked to several tasks, and removing it from a task never deletes it from Home Assistant. Known tag ids are validated on `create`/`update`; a tag already linked stays accepted (and removable) if it is later deleted from Home Assistant. |
| `template_id` | string or null | Id of the [catalog](#task-catalog) template the task was activated from. Null for a task created by hand. Set only by activation. |
| `template_revision_seen` | integer or null | Last template revision whose frequency was offered for this task (see [Frequency proposals](#frequency-proposals)). Null when `template_id` is null. |
| `history` | list | Chronological entries, each tagged with a `kind`: `completed` entries carry `{"completed_at", "actual_minutes", "user_id", "member_id", "declared"}` and `postponed` entries carry `{"at", "from_due", "to_due", "member_id", "user_id"}`. `declared` is false for a completion recorded by the integration and true for a "last time done" date declared by an administrator (see [Declared completions](#declared-completions)). `member_id` is the [household member](#household-members) chosen in the popup (or null), while `user_id` is always the Home Assistant account that submitted the action. |
| `done_at` | ISO string or null | Set when a `once` task is completed. |
| `trigger_state` | object | Persisted trigger state: `phase` (`idle` or `started`), `since`, `last_fired_at`, `unavailable`, plus internal timekeeping fields. It is read-only for clients and survives a restart. |
| `created_at`, `updated_at` | ISO strings | Maintained by the integration. |

The API projection adds five computed fields: `status`, `last_completed_at` (the latest `completed_at` of the history, declared entries included, or null), `frequency_proposal` (an object or null, see [Frequency proposals](#frequency-proposals)), `trigger_state` (for `triggered` tasks: read-only `{phase, since, last_fired_at, unavailable, end_passes, last_cycle}`; the internal timekeeping fields are never sent) and `display_icon` (the task's `icon`, else the linked template's icon, else the Home Assistant area icon, else `mdi:broom`). Every history entry of the projection carries `kind`; `postponed` entries never count as a completion. No per-person lateness statistics are computed or exposed.

### Declared completions

An administrator can tell the integration when a task was last done before it was tracked, with `last_done_at` on [activation](#activation) or in the `changes` of `household_maintenance/update`:

- it adds one history entry `{"kind": "completed", "completed_at": <last_done_at>, "actual_minutes": null, "user_id": null, "member_id": null, "declared": true}`, in chronological order (the same declared date is not added twice);
- for an `interval` task, `due_at` becomes the latest completion (declared or not) plus `days`, unless the same request also sets `due_at`; the result may be in the past, which makes the task overdue;
- for `once` and `triggered` tasks it only adds the history entry;
- a date in the future is refused with `invalid_task`.

Declared entries count as the last time a task was done (`last_completed_at`), but they are not measurements: they have no duration and no user. Any actual-duration, workload or per-person computation must leave them out. `model.measured_history(task)` returns only the non-declared entries for that purpose.

### Recurrence types

- **interval** — completing the task sets `due_at` to the completion time plus `days`.
- **weekly** — the task is due on fixed weekdays, on a calendar schedule that does not depend on when it was completed (for example every Monday at 18:00, or every other Tuesday at 07:30). The recurrence is `{"type": "weekly", "weekdays": [0..6], "every_weeks": 1..4, "time": "HH:MM"}` with `0` = Monday … `6` = Sunday, the week starting on Monday. `every_weeks` defaults to `1` and `time` to `"08:00"`; everything is interpreted in the Home Assistant time zone, including at daylight-saving transitions. The task stores an `anchor` (the Monday of the reference week) so `every_weeks > 1` stays aligned to the calendar. At creation without a `due_at`, the due date is the next occurrence from now (inclusive when it falls later today); completing the task sets `due_at` to the first occurrence strictly after the current due date, or after now when several occurrences were missed, so doing the task early (on Sunday for a Monday) counts for that Monday.
- **once** — completing the task marks it `done`. It keeps its history but is no longer listed by default.
- **triggered** — the task has no due date (`dormant`) until something triggers it, which sets `due_at` to now. Triggering a task that is already pending keeps its original due date. Completing it returns it to `dormant`. A task is triggered by the `household_maintenance.trigger` action (from an automation, see [Automations](#automations)), the `household_maintenance/trigger` WebSocket command, or its optional [`trigger`](#data-model) that links it directly to a Home Assistant entity. A `state` trigger counts only a real transition (an entity already in the target state at start-up does nothing); a `cycle_end` trigger starts above `start_above_w` W for `start_for_min` minutes and fires after staying below `end_below_w` W for `end_for_min` minutes. An `unavailable` or `unknown` entity, or a non-numeric value, freezes the cycle until a valid value returns; the phase and its timestamps are persisted in the store across restarts.

### Statuses

Statuses compare calendar days in the Home Assistant time zone.

| Status | Meaning |
|---|---|
| `overdue` | Due before today, outside its ideal window. |
| `due_today` | Due today (even if the time of day has passed). |
| `due` | Past its due date but still inside its ideal window (`due_at + grace_days`). |
| `upcoming` | Due within `advance_notice_days` days. |
| `scheduled` | Due later than the notice window. |
| `unscheduled` | A `once` task without a due date. |
| `dormant` | A `triggered` task that has not been triggered. |
| `done` | A completed `once` task. |

### Computed order

`sort: "computed"` (the default) orders tasks as follows:

1. Tasks with `concrete_risk` that are `overdue`, `due_today` or `due`.
2. Other `overdue` tasks, most late first *relative to their frequency*: days late ÷ `days` for `interval` tasks, days late ÷ `7 × every_weeks ÷ len(weekdays)` for `weekly` tasks, days late ÷ 7 otherwise. Days late are counted from the end of the ideal window (`due_at + grace_days`).
3. `due_today` tasks.
4. `due` tasks, oldest due date first.
5. Short `upcoming` tasks (`estimated_minutes` ≤ 10).
6. Everything else by `due_at` ascending, tasks without a due date last.
7. `dormant`, then `done` tasks.

Ties are broken by title (case-insensitive). `sort: "due"` orders by `due_at` only (no due date last, `done` at the end).

### Migration from older storage versions

Older stores are migrated automatically when the integration loads, through the `Store` migration mechanism, and rewritten as version 8. A version 1 store goes through every step in order.

From version 1 to version 2:

- `recurrence_days` becomes `{"type": "interval", "days": …}`;
- `priority` `critical` or `high` becomes `concrete_risk: true`, any other value `false`; `priority` is removed;
- a non-null `completed_at` becomes one history entry with `actual_minutes` and `user_id` set to null;
- new fields get their default values.

From version 2 to version 3:

- every task gets `template_id: null` and `template_revision_seen: null`;
- every history entry gets `declared: false`;
- nothing else changes.

From version 3 to version 4:

- nothing changes: the `weekly` recurrence and its `anchor` field are new but optional, so the migration is a no-op that only validates the store.

From version 4 to version 5:

- every task gets `trigger: null` and an idle `trigger_state`;
- nothing else changes, so existing tasks keep their due dates and history.

From version 5 to version 6:

- the store gains `members: []` and `last_member_id: null`;
- every task gets `icon: null` and `grace_days` (for an `interval` task linked to a known template, `max(0, max_days - days)`, else 0);
- every existing history entry becomes `kind: "completed"` with `member_id: null`.

From version 6 to version 7:

- every task gets `notify: null` (no existing task starts notifying) and an empty internal notification state;
- every `cycle_end` trigger gets `end_count: 1` and `max_minutes: 0`, so it behaves as before.

From version 7 to version 8:

- every task gets `tags: []`; existing tasks are otherwise unchanged.

## Household members

The integration tracks the people of the household separately from Home Assistant users. A member is `{id, name, icon, color, person_entity_id, archived}`:

- `name` is 1 to 40 characters (surrounding spaces removed) and unique, ignoring case, among non-archived members; at most 20 non-archived members;
- `icon` is an optional `mdi:<name>` (at most 64 characters) and `color` an optional `#RRGGBB`;
- `person_entity_id` optionally links the member to a Home Assistant `person.*` entity;
- removing a member **archives** it: it is never deleted, so past history keeps its name.

The `household_maintenance/members` command returns every member, archived ones included with their `archived` flag, plus `last_member_id` (the last member to have completed a task, used to pre-select the member in the popup on every device). Creating, updating and archiving members require an administrator.

When a task is completed or postponed, the client may pass a `member_id` naming the member who did it (chosen in the popup). When at least one active member exists, `member_id` is required for the `complete` and `postpone` commands and must name an active member; the Home Assistant `complete` action keeps `member_id` optional so automations and NFC tags may omit it. The history entry records both the `member_id` and the `user_id` of the Home Assistant account that submitted the action; the account is always taken from the session or the call context and can never be supplied by the client.

## Undo (60 seconds)

Every successful `complete` and `postpone` returns an `undo_token` (a random, non-guessable `secrets.token_urlsafe` value). The server keeps in memory, for 60 seconds, the exact state of the task before the action. The `household_maintenance/undo {undo_token}` command restores that state exactly (due date, history without the added entry, trigger state, and `last_member_id` if needed).

An undo is refused when more than 60 seconds have passed, when the task changed since the action (compared by `updated_at`), or when the requester is neither the author of the action nor an administrator. A token is single-use, and expired tokens are purged lazily without a blocking timer. In-memory undo snapshots are lost on restart, which is accepted.

## Permissions

- Every authenticated Home Assistant user, whatever their role, can see the panel, list tasks, subscribe to updates, read the [household members](#household-members), and mark **any** task as done or postpone it, including a task assigned to someone else. The history entry records who completed it and which member did it.
- Every authenticated user can read the [task catalog](#task-catalog), so household members see the recommendations of the tasks linked to it.
- Creating, updating, triggering and deleting tasks, activating catalog templates, answering frequency proposals and creating/updating/archiving household members require a Home Assistant administrator. Other users receive the `unauthorized` error.
- The [actions](#actions) follow the same split: any user may call `household_maintenance.complete`; `household_maintenance.trigger` is refused for a non-admin user and allowed for administrators and for calls without a user (automations, scripts run by Home Assistant itself).
- Undoing a completion or a postpone requires the author of the action or an administrator.
- Notification settings and NFC tag links (the task `notify` and `tags` fields, the integration options, `scan_tag` and `scan_tag_cancel`) require an administrator, like every other change. Reading the known tags list (`household_maintenance/tags`) is open to any authenticated user, like the task list.
- There is no anonymous access: every command goes through the authenticated Home Assistant WebSocket connection.

## WebSocket API

| Command | Who | Parameters | Result |
|---|---|---|---|
| `household_maintenance/list` | any user | optional `status`: `all` (default, every task except `done`), `overdue`, `due_today`, `upcoming`, `scheduled`, `unscheduled`, `dormant`, `done`; optional `sort`: `computed` (default) or `due` | `{"tasks": [...], "panel_path": "household-maintenance"}` |
| `household_maintenance/complete` | any user | `task_id`, optional `actual_minutes` (integer 1–1440 or null), optional `member_id` (required when members exist) | the updated task with an `undo_token` |
| `household_maintenance/postpone` | any user | `task_id`, `until` (date or timezone-aware datetime), optional `member_id` (required when members exist) | the updated task with an `undo_token` |
| `household_maintenance/undo` | author or admin | `undo_token` | the restored task |
| `household_maintenance/members` | any user | — | `{"members": [...], "last_member_id": ...}` |
| `household_maintenance/member_create` | admin | `name`, optional `icon`, `color`, `person_entity_id` | the created member |
| `household_maintenance/member_update` | admin | `member_id`, `changes` | the updated member |
| `household_maintenance/member_archive` | admin | `member_id` | the archived member |
| `household_maintenance/subscribe` | any user | — | an event message (`{"event_type": "household_maintenance_updated", "data": {"action", "task_id"}}`) after each change; cancel with `unsubscribe_events` |
| `household_maintenance/catalog` | any user | optional `language` (default: the Home Assistant server language) | `{"language", "schema_version", "templates": [...]}`, see [Task catalog](#task-catalog) |
| `household_maintenance/create` | admin | `title`, `recurrence`, plus any optional field from the data model | the created task |
| `household_maintenance/activate` | admin | `items` (1 to 50 activation items), optional `language` | `{"tasks": [...]}`, the created tasks in item order, see [Activation](#activation) |
| `household_maintenance/update` | admin | `task_id`, `changes` (object with any editable field from the data model, plus optional `last_done_at`) | the updated task |
| `household_maintenance/frequency_proposal` | admin | `task_id`, `accept` (boolean) | the updated task, see [Frequency proposals](#frequency-proposals) |
| `household_maintenance/trigger` | admin | `task_id` of a `triggered` task | the updated task |
| `household_maintenance/delete` | admin | `task_id` | `{"task_id": ...}` |
| `household_maintenance/tags` | any user | — | `{"tags": [{"id", "name"}, ...]}`: known Home Assistant NFC tags (id when unnamed) |
| `household_maintenance/scan_tag` | admin | — | waits up to 60 s for the next `tag_scanned` event and returns `{"tag_id": ...}` (null on timeout); a scan consumed this way is not used to validate a task |
| `household_maintenance/scan_tag_cancel` | admin | — | cancels a pending `scan_tag`, which returns `{"tag_id": null}` |

The account recorded in a completion's or postpone's history is always the authenticated user of the WebSocket connection; it cannot be supplied by the client. The `member_id` (which household member did the task) is supplied by the client but validated server-side against the active members.

Editable fields are `title`, `description`, `area_id`, `recurrence`, `due_at`, `advance_notice_days`, `grace_days`, `estimated_minutes`, `effort`, `assignees`, `concrete_risk`, `icon`, `tags` and `notify`. `template_id` and `template_revision_seen` are not editable.

Errors: `invalid_task` (invalid value, unknown area, user, member or entity, unsupported field inside `changes`, triggering a non-triggered task, completing a task that is already done, unknown or retired template, future `last_done_at`, no current frequency proposal, a `member_id` that does not name an active member, or an invalid `until`), `not_found` (unknown `task_id` or `member_id`), `unauthorized` (non-admin mutation, or a non-author non-admin `undo`), `not_loaded` (integration not configured), `invalid_format` (unknown command parameter, such as the removed `priority` on `create` or an unknown key in an activation item, or an `items` list that is empty or longer than 50).

Each successful change, completion included, fires the `household_maintenance_updated` event on the Home Assistant bus with `{"action", "task_id"}`. An activation fires a single event `{"action": "activate", "task_ids": [...]}` for the whole batch, and a tag scan that completes tasks fires `{"action": "tag_scan", "task_ids": [...]}`. Home Assistant only lets administrators subscribe to custom events with `subscribe_events`; non-admin clients use `household_maintenance/subscribe` instead.

## Task catalog

The integration ships a read-only catalog of task templates, in French and English, so an administrator can start from recommended household tasks instead of typing every one. Templates are distinct from tasks: they are never written to the task store and cannot be edited from Home Assistant. Activating a template creates an ordinary task that keeps a link to it (`template_id`); a template can be activated several times, for example once per area.

### Files

The catalog lives in `custom_components/household_maintenance/catalog/`:

- `fr.json` and `en.json`, one file per language;
- `ids.lock`, one template id per line, sorted, listing every id that ever existed. An id is never removed from it.

The files are read once when the integration loads, outside the Home Assistant event loop. If the directory has no language file, the catalog is empty and the integration works normally. If the files are present but invalid (bad JSON, schema violation, languages that disagree, an id missing from `ids.lock`), Home Assistant logs an explicit error naming the file and the template, and the catalog is empty; tasks keep working.

### Schema

Each language file is:

```json
{
  "schema_version": 1,
  "language": "en",
  "templates": [
    {
      "id": "kitchen-hood-filter",
      "revision": 1,
      "trigger_hint": {"type": "cycle_end", "start_above_w": 10, "start_for_min": 5, "end_below_w": 3, "end_for_min": 5},
      "retired": false,
      "category": "kitchen",
      "room_kinds": ["kitchen"],
      "defaults": {
        "title": "Clean the cooker hood filter",
        "description": null,
        "recurrence": {"type": "interval", "days": 45},
        "advance_notice_days": 7,
        "estimated_minutes": 15,
        "effort": "low",
        "concrete_risk": false
      },
      "frequency": {"min_days": 30, "max_days": 60, "reason": "Built-up grease is a fire risk and reduces suction."},
      "recommendations": {
        "why": "One sentence.",
        "steps": ["3 to 6 short steps"],
        "materials": ["..."],
        "precautions": ["..."]
      },
      "sources": [
        {"title": "...", "url": "https://...", "covers": ["frequency", "precautions"]}
      ]
    }
  ]
}
```

Validation is strict: every key shown is required, and any other key is rejected.

| Field | Rule |
|---|---|
| `schema_version` | `1`. |
| `language` | `fr` in `fr.json`, `en` in `en.json`. |
| `id` | See [Identifiers](#identifiers). Unique in the file. |
| `revision` | Integer ≥ 1, incremented whenever `frequency`, `defaults.recurrence` or `trigger_hint` changes. |
| `trigger_hint` | Optional, `triggered` templates only. Same shape and bounds as the task `trigger` but without `entity_id`: `{"type": "state", "to": ...}` or `{"type": "cycle_end", "start_above_w", "start_for_min", "end_below_w", "end_for_min"}`. Pre-fills the trigger section of the activation form. |
| `retired` | Boolean. A retired template cannot be activated but still resolves for the tasks linked to it. |
| `category` | `kitchen`, `bathroom`, `floors`, `laundry`, `waste`, `outdoor`, `equipment`, `safety` or `pets`. |
| `room_kinds` | List, possibly empty, without duplicates, of `kitchen`, `bathroom`, `toilet`, `bedroom`, `living_room`, `entrance`, `laundry_room`, `garage`, `garden`, `whole_home`. |
| `defaults.title` | Non-empty text. |
| `defaults.description` | Non-empty text or null. |
| `defaults.recurrence` | `{"type": "interval", "days": N}` (N ≥ 1), `{"type": "weekly"}` (optionally with `every_weeks` 1–4 and `time` `"HH:MM"`, but no `weekdays`, which depend on the household), `{"type": "once"}` or `{"type": "triggered"}`. |
| `defaults.advance_notice_days` | Integer ≥ 0. |
| `defaults.estimated_minutes` | Integer 1–600 or null. |
| `defaults.effort` | `low`, `medium` or `high`. |
| `defaults.concrete_risk` | Boolean. |
| `defaults` (forbidden keys) | `area_id`, `assignees` and `due_at` belong to a household and are rejected. |
| `frequency` | Required for `interval`: `min_days` and `max_days` (integers ≥ 1, `min_days ≤ max_days ≤ 2 × min_days`) and a non-empty `reason`; `defaults.recurrence.days` must be the midpoint `(min_days + max_days) / 2` rounded to an integer (when the midpoint ends in .5, either neighbouring integer is accepted). An optional `basis` takes `source` (the default) or `usage`; with `source` at least one source must cover `frequency`, with `usage` no frequency source is required because the range reflects common usage rather than a reliable standard. `null` for `weekly`, `once` and `triggered`. |
| `recommendations` | `why`: one sentence on one line; `steps`: 3 to 6 non-empty texts; `materials` and `precautions`: lists of non-empty texts, possibly empty. |
| `sources` | At least one `{"title", "url", "covers"}`; `url` starts with `https://`; `covers` lists what the source supports among `frequency`, `steps` and `precautions`. When `frequency` is set with `basis` `source`, a source must cover `frequency`; when `precautions` is not empty, a source must cover `precautions`. |

Texts must not start or end with whitespace. Sources justify the content; they are never sent to Home Assistant clients.

### Identifiers

- An id is an English ASCII slug: lowercase letters and digits in words separated by single hyphens (`[a-z0-9]+(-[a-z0-9]+)*`), such as `kitchen-hood-filter`.
- An id is stable: it is never renamed, never reused for another task, and never removed. To withdraw a template, set `"retired": true`.
- `ids.lock` lists every id that ever existed, sorted, one per line. The test suite fails if an id of `ids.lock` is missing from either language file, or if a file contains an id that is not in `ids.lock`.

### Languages

`fr.json` and `en.json` must list the same ids in the same order. Everything that does not depend on the language must be identical in both: `revision`, `trigger_hint`, `retired`, `category`, `room_kinds`, `defaults` except `title` and `description`, `frequency.min_days`, `frequency.max_days` and `frequency.basis`, and for each source its `url` and `covers`. Only texts differ.

Clients choose a language with the `language` parameter: a value starting with `fr` (such as `fr` or `fr-FR`) selects French, anything else selects English. Without the parameter the Home Assistant server language is used the same way.

### Reading the catalog

`household_maintenance/catalog` is available to every authenticated user. It returns every template of the selected language, retired ones included with their `retired` flag, without `sources`. Each template has an extra `active` list, `[{"task_id", "area_id"}]`, of the existing tasks linked to it, so a client can show how many times a template is active and warn before activating it again in the same area.

### Activation

`household_maintenance/activate` (administrators) takes `items`, a list of 1 to 50 objects:

| Key | Notes |
|---|---|
| `template_id` | Required. A template of the catalog that is not retired. |
| `area_id` | Optional Home Assistant area. |
| `due_at` | Optional first due date (ISO 8601 with timezone). |
| `last_done_at` | Optional "last time done" date, not in the future. Recorded as a [declared completion](#declared-completions). |
| `recurrence_days` | Optional interval in days, `interval` templates only. |
| `recurrence` | Optional, `weekly` templates only. Completes the template recurrence with `weekdays` (required), `every_weeks` and `time`. Without `weekdays` the item is refused (`invalid_task`) and the whole batch fails. |
| `trigger` | Optional, `triggered` templates only. A full trigger with the chosen `entity_id` and thresholds, usually pre-filled from `trigger_hint`. |
| `title` | Optional title; default: the template title in the selected language. |
| `estimated_minutes` | Optional, 1–600 or null; default: the template value. |
| `assignees` | Optional Home Assistant user ids. |

Every item is validated before any task is created: if one item is invalid, the command fails with `invalid_task` naming the item (`items[2]: ...`) and nothing is created. On success every task is saved at once and returned in item order.

A created task takes `description`, `recurrence`, `advance_notice_days`, `estimated_minutes`, `effort` and `concrete_risk` from the template defaults, then the item values. `description` stays free text the administrator can change. The task keeps `template_id` and `template_revision_seen` (the current template revision). The recommendations shown for the task are always those of the current catalog, looked up by `template_id`.

Default `due_at` when the item gives none:

1. `interval` with `last_done_at`: `last_done_at` plus the interval days. It may be in the past, which makes the task overdue.
2. `interval` from a `concrete_risk` template without `last_done_at`: now.
3. Any other `interval`: now plus the interval days.
4. `weekly`: the next occurrence from now (the `last_done_at`, when given, only adds a declared history entry; the due date still follows the calendar).
5. `once`: no due date (`unscheduled`).
6. `triggered`: no due date (`dormant`); a `due_at` is refused. An optional `trigger` (copied from the item) may link it to an entity.

### Frequency proposals

When a template's recommended frequency changes, its `revision` increases. For a linked `interval` task, the `household_maintenance/list` projection then sets `frequency_proposal` to `{"template_revision": R, "recommended_days": D}` when:

- the template `revision` R is greater than the task's `template_revision_seen`;
- the template recurrence is `interval` and its `days` D differ from the task's `days`.

Otherwise `frequency_proposal` is null. Retired templates still produce proposals for their tasks.

An administrator answers with `household_maintenance/frequency_proposal` (`task_id`, `accept`):

- `accept: true` sets the task's interval to D. If the task has a completion (declared or not), `due_at` becomes the latest completion plus D; otherwise `due_at` is kept.
- `accept: false` keeps the task as it is.

In both cases `template_revision_seen` becomes R, so the same proposal is offered only once. A later revision with a different frequency produces a new proposal. Without a current proposal the command fails with `invalid_task`. Nothing changes a task's frequency unless an administrator accepts.

## Notifications

Notifications are available on two kinds of tasks: a **`triggered`** task notifies when it is **triggered** (by its `state` or `cycle_end` trigger, the `trigger` action or the `trigger` command), and a task linked to at least one **NFC tag** can receive its daily reminder at the configured time and the scan confirmation. The Notification section of the task form is shown when the task is `triggered` or has at least one tag. Nothing is sent for any task until you enable it.

### Defaults for the whole integration

**Settings → Devices & services → Household Maintenance → Configure**:

| Option | Default | Notes |
|---|---|---|
| Recipient devices | none | Devices of the `mobile_app` integration, at most 10. Sent through `notify.mobile_app_<device>`. |
| Time window | enabled, 09:00–23:00 | In the Home Assistant time zone. It may cross midnight; the same start and end means all day. |
| Only devices at home | off | Companion phone → `mobile_app` config entry user → linked `person.*`: requires `person.state == "home"`. Falls back to the device's own `device_tracker` (`home`) only when no person is linked to that user. Applies to triggered notifications and tag reminders; the tag-scan confirmation is always sent to the phone that scanned, regardless of presence (the scanner is standing at the tag). |
| Android channel | `Maintenance` | At most 64 characters. |
| Reminder time | `20:00` | Daily Home Assistant local time of the reminder for tasks linked to an NFC tag (see [NFC tags](#nfc-tags)). `HH:MM`. |

### Per task

In the **Notification** section of the task form, or the `notify` field of `create` / `update`:

```json
{"enabled": true, "devices": null, "title": null, "message": null, "channel": null, "home_only": null}
```

Only `enabled` is required. A null or empty value inherits the default: the recipient devices, **an empty title is the task name**, an empty message is `Task due.` (`Tâche à faire.` when Home Assistant is in French), then the channel and the presence filter of the options. `title` is at most 100 characters, `message` at most 500. Both are **plain text**: Jinja is never evaluated. Companion app commands (`clear_notification`, `command_…`, `tts`…) are refused as messages.

`notify` is refused (`invalid_task`: `notify is allowed only on triggered tasks or tasks linked to tags`) on a task that is neither triggered nor linked to a tag. **Removing the last tag from a dated task, or changing a triggered task to a dated recurrence without tags, removes its `notify` settings.**

### Behaviour

- **Outside the time window the notification is dropped**, never sent later. The task stays due.
- **Once per trigger.** Triggering a pending task again, or undoing a completion, does not notify again.
- Enabling the notification on a task that is already pending does not notify; the next trigger does.
- A postponed task is not notified again when the new date arrives.
- **Completing, postponing or deleting a task clears the notification** on the phones that received it (tag `household_maintenance_<task_id>`). The notification is sticky and uses the task icon.
- A notify service that fails (removed phone…) is logged as a warning and never blocks the change.
- **Tagged tasks** also receive the daily reminder (title `"<task> n'est pas faite"`, message `"Scannez le tag pour la valider."`, same notification tag) only on phones at home, and a scan validation sends `"✓ <task> validée"` only to the phone that scanned (always, without presence filter), replacing any reminder already displayed (see [NFC tags](#nfc-tags)).

## NFC tags

A task can be linked to one or more Home Assistant NFC tags (`tags` field). The task form has a **Tags NFC** section after the recurrence: chips with the `mdi:nfc-variant` icon and a remove cross, a drop-down **Ajouter un tag…** listing the tags known to Home Assistant by name (or id when unnamed), the help text and a **Scanner pour lier** button. A tag already linked but deleted from Home Assistant shows as **Tag inconnu** and can still be removed. Nothing is saved until **Enregistrer**.

Scanning to link waits for the next tag scanned within 60 seconds on any phone, with a countdown and **Annuler**; success adds the chip and shows « Tag « X » ajouté à la tâche. », failure after 60 s shows « Aucun tag scanné. » with **Réessayer**. One tag may be linked to several tasks and a task to several tags; removing a tag from a task never deletes it from Home Assistant. A task with at least one tag shows a **NFC** badge on the panel task row (and on the Lovelace card), **NFC ×N** when it has several tags.

### Tag registry and scan events

The known tags list is read **on the backend** from the Home Assistant `tag` component storage collection (`hass.data`), with names resolved from the entity registry, and exposed through `household_maintenance/tags`. This is the same data as the frontend `tag/list` command but works for non-administrator users and avoids depending on the admin-only WebSocket. Scanning to link uses `household_maintenance/scan_tag` / `scan_tag_cancel`.

The integration listens to the Home Assistant **`tag_scanned`** event (`tag_id`, `device_id` fields). The phone is mapped to a Home Assistant user through its `mobile_app` config entry (`data.user_id`); that user is mapped to a household member through the `person.*` entity whose `user_id` attribute matches, and the member whose `person_entity_id` is that entity. When no person/member matches (or the scan comes from a reader without a device), the completion is still recorded with `member_id: null` and `user_id: null`.

### Validation by scan

- If one or more tasks linked to the scanned tag are due today, due or overdue, **all of them** are completed; otherwise only the linked task with the nearest due date is completed early (dormant triggered tasks and completed `once` tasks are ignored).
- The history entry has `actual_minutes: null`, `user_id` equal to the Home Assistant user of the scanning phone, and `member_id` equal to the linked household member (or `null`). The next due date is recomputed exactly like a manual completion.
- The phone that scanned always receives a confirmation notification « ✓ <task> validée » through its `notify.mobile_app_*` service, with the same tag `household_maintenance_<task_id>` as the reminder, replacing it; this confirmation is not filtered by presence (scanning means standing at the tag).
- A double scan of the same tag within 60 seconds is ignored and creates no second completion.

### Daily reminder

Every evening at the configured reminder time (default **20:00**, Home Assistant local time), each task linked to at least one tag, due today or late and not validated, sends a notification to the task's notification devices (task override or global options). Only phones at home receive it; when nobody is home nothing is sent and nothing is deferred. The reminder repeats every evening while the task stays late and stops as soon as the task is completed (scan or panel). A task completed before the reminder time triggers nothing. The text is fixed by the product decision: title « <task> n'est pas faite », message « Scannez le tag pour la valider. » (English: « <task> is not done », « Scan the tag to validate it. »). The existing notification time window applies to triggered-task notifications, not to the daily reminder whose time is its own option.

## Automations

The integration can [notify phones](#notifications) itself. It also gives automations two actions and one sensor, for reminders you write yourself.

### Actions

| Action | Who | Fields | Effect |
|---|---|---|---|
| `household_maintenance.trigger` | administrators, and calls without a user (automations) | `task_id` (required) | Makes a `triggered` task due now. A task that is already pending keeps its original due date. |
| `household_maintenance.complete` | any user, and calls without a user | `task_id` (required), `actual_minutes` (optional, integer 1–1440), `member_id` (optional) | Records a completion, exactly like the `household_maintenance/complete` command. The optional `member_id` names the household member who did it; automations and NFC tags may omit it. |

- The `user_id` of the history entry is the user who called the action. It is null when the call comes from an automation, an NFC tag or a physical button, because those calls carry no user. The `member_id`, when given, is the household member named by the caller.
- A script started from a dashboard by a non-admin user runs as that user, so `household_maintenance.trigger` is refused there; an automation runs without a user and is allowed.
- An unknown `task_id`, or an invalid operation (triggering a task that is not `triggered`, completing a `once` task that is already done), makes the action fail with a readable validation error, and the automation step stops with that message in the log.
- Each successful call fires `household_maintenance_updated` with `{"action", "task_id"}`, like the WebSocket commands.

### Trigger a task from an entity without an automation

A `triggered` task can be linked directly to a Home Assistant entity in the task form (or through `household_maintenance/create` / `household_maintenance/update`): choose **State** to wake the task when an entity transitions to a value (for example an `input_boolean` turning `on`), or **Cycle end** to wake it at the end of an appliance cycle. The panel shows, for every user, the linked entity and its live state (`Cycle running since …`, `Waiting`, `Entity unavailable`, last trigger date). The entity must exist when the trigger is saved. The trigger engine is server-side: hiding the form is not an access control, and only administrators may set or change a trigger.

#### Cycle end settings

| Setting | Range | Default | Effect |
|---|---|---|---|
| `end_count` | 1–10 | 1 | The task fires on the N-th pass below `end_below_w` held for `end_for_min`. A new pass counts only after the power went back to `end_below_w` or above. |
| `max_minutes` | 0–1440 | 0 (off) | When a cycle reaches this duration **the task is triggered anyway**, even without a detected end, and the cycle goes back to idle (logged at info level). A machine still above `start_above_w` afterwards does **not** start a new cycle: the start detector is re-armed only after the power stayed below `end_below_w` for `end_for_min`, so one wash is never detected twice. Time spent `unavailable` does not count. |

`trigger_state.end_passes` is the number of passes counted in the running cycle. After a cycle, `trigger_state.last_cycle` (`{"ended_at", "end_passes", "reason": "end" | "max_minutes"}`) keeps its result until the next one starts, and the panel shows it (`Finished – 2/2 passes`). Example: a dishwasher with an automatic door has a long 3–4 W drying phase before a last peak when the door opens. With `start_above_w: 30`, `start_for_min: 1`, `end_below_w: 10`, `end_for_min: 5`, `end_count: 2`, the task fires 5 minutes after the door peak instead of at the start of drying.

Task ids are UUIDs. They are returned by the `household_maintenance/list` command and appear in the `tasks` attribute of the sensor below while a task is due.

### Due sensor

`sensor.household_maintenance_due` (icon `mdi:broom`) belongs to the **Household Maintenance** service device.

- **State:** the number of tasks that are `overdue`, `due_today` or `due`.
- **`tasks` attribute:** the first three tasks of the [computed order](#computed-order) whose status is `overdue`, `due_today`, `due` or `upcoming`, each reduced to `id`, `title`, `status`, `due_at`, `area_id`, `estimated_minutes` and `concrete_risk`.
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

`verify.sh` runs the unit tests, checks repository structure and Python/JavaScript syntax, and runs the legacy prototype regression tests. The unit tests need no Home Assistant:

- `tests/test_model_v2.py`, `tests/test_model_catalog.py`, `tests/test_model_weekly.py`, `tests/test_members.py`, `tests/test_grace.py` and `tests/test_sensor_projection.py` test the task model and due-sensor projection in `model.py`, including activation due dates, declared completions, frequency proposals, the v1 → v2 → v3 → v4 migrations, household members, `member_id`, the 60-second undo, `postpone`, `display_icon` and the `grace_days` ideal window;
- `tests/test_cycle_passes.py` replays a dishwasher power profile and tests `end_count` and `max_minutes`; `tests/test_notifications.py` tests the notification rules, time window, texts and the v6 → v7 migration;
- `tests/test_catalog.py` tests the catalog loader in `catalog.py` against the fixtures in `tests/fixtures/catalog/`: every schema rule, fr/en consistency, `ids.lock`, language choice, and the empty catalog when the files are absent or invalid;
- `tests/test_catalog_files.py` validates the shipped `catalog/*.json` files when they exist and checks that every id of `ids.lock` is present in both languages.

The checks run on the maintainer's own machine and are reported as `ci/*` commit statuses: Hassfest, a local HACS compatibility check that is a partial equivalent of the official HACS Action (structure and metadata checks), and a `home-assistant-runtime` check that runs `scripts/verify_ha_runtime.py` against a matrix of two disposable Home Assistant Core containers — the minimum supported version `2024.12.0` and the production version `2026.11.3`, both with exact image tags — seeded with a version 1 store and with the fixture catalog copied into the CI copy of the integration. The script checks the v1 → v7 migration, the WebSocket contract, the administrator/member permission split with a local non-admin user, the catalog for both users, grouped activation (default due dates, declared completions, all-or-nothing validation, a single event), `last_done_at` on update, the `trigger` and `complete` actions (through `call_service` and through seeded event-driven automations), the due sensor, that tasks, history and catalog links survive a restart, the notifications through a disposable companion app (plain text, one per trigger, clearing, time window, triggered tasks only), the two-pass `cycle_end` trigger, and finally the migration of seeded version 2 and 3 stores.

For a disposable Home Assistant development instance, copy the repository's `custom_components/household_maintenance` directory into that instance's `config/custom_components/`, start Home Assistant, add the integration through Settings, create a task in the panel, restart the disposable instance, and confirm the task remains. Do not test against a production Home Assistant instance.

## Releases and versioning

The integration's [manifest](custom_components/household_maintenance/manifest.json) defines its version as `MAJOR.MINOR.PATCH`. Choose the bump from the Conventional Commits included in the release:

- **Patch** for compatible fixes (`fix:`).
- **Minor** for compatible features (`feat:`).
- **Major** for incompatible changes (`!` in the commit header or a `BREAKING CHANGE:` footer), such as an incompatible store format, WebSocket contract change or removed action.

To publish a release:

1. From a clean Git working tree with the release tags fetched, run `python3 scripts/bump_version.py patch` (or use `minor`, `major`, or an explicit `X.Y.Z`). Add `--dry-run` to preview the version and changelog entry.
2. Review the generated entry in [CHANGELOG.md](CHANGELOG.md), commit it with the manifest change, and open a PR targeting `main`.
3. Merge the PR after the required checks pass. The release pipeline then creates the `vX.Y.Z` tag and [GitHub release](https://github.com/Antonin-Bruzard/household-maintenance/releases) on the merged commit, using that version's changelog entry as the release notes. The checks run on the maintainer's own machine and are reported as `ci/*` commit statuses.

HACS detects the published GitHub releases for this custom repository and offers available updates. Install the update from HACS and restart Home Assistant.

## License

MIT. See [LICENSE](LICENSE).

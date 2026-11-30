# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project follows [Semantic Versioning](https://semver.org/).

## [1.1.0] - 2026-11-29

### Features
- feat: add the Lovelace card to the card picker with a visual editor
- The integration loads the Lovelace card automatically with `add_extra_js_url`: the manual Lovelace resource is no longer needed. A resource added by hand before 1.1.0 can be deleted, and keeping it does no harm.
- The card appears in **Add card** with a live preview of the real tasks, and opens a visual editor.
- New card options `title` (`""` hides the header), `statuses` and `areas`. `limit` now applies after these filters, and the header count shows the filtered tasks.

## [1.0.0] - 2026-11-29

### Added

- Task model v2 with Home Assistant areas, interval, once and triggered recurrence, estimated duration, effort, assignees, concrete risk, completion history and computed task ordering.
- The Maintenance panel is available to every Home Assistant user. Any user can complete any task. The Lovelace card includes a **Fait** button with optional actual duration.
- Home Assistant actions `household_maintenance.trigger` and `household_maintenance.complete`, and the `sensor.household_maintenance_due` sensor for reminders and automations.

### Changed

- Existing task stores migrate automatically from v1 to v2, preserving recurring tasks and recorded completion timestamps.

# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project follows [Semantic Versioning](https://semver.org/).

## [1.0.0] - 2026-11-29

### Added

- Task model v2 with Home Assistant areas, interval, once and triggered recurrence, estimated duration, effort, assignees, concrete risk, completion history and computed task ordering.
- The Maintenance panel is available to every Home Assistant user. Any user can complete any task. The Lovelace card includes a **Fait** button with optional actual duration.
- Home Assistant actions `household_maintenance.trigger` and `household_maintenance.complete`, and the `sensor.household_maintenance_due` sensor for reminders and automations.

### Changed

- Existing task stores migrate automatically from v1 to v2, preserving recurring tasks and recorded completion timestamps.

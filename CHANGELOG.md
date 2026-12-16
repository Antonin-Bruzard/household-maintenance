# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project follows [Semantic Versioning](https://semver.org/).

## [1.8.0] - 2026-12-16

### Features
- **Tâches liées à des tags NFC.** Chaque tâche peut être liée à un ou plusieurs tags Home Assistant : section « Tags NFC » dans l'éditeur après la récurrence (puces avec icône `mdi:nfc-variant` et croix, liste déroulante « Ajouter un tag… », aide, bouton « Scanner pour lier » avec décompte de 60 s et Annuler ; un tag supprimé de HA mais lié s'affiche « Tag inconnu » et reste retirable). Rien n'est enregistré avant « Enregistrer ». Badge « NFC » ou « NFC ×N » sur la carte de tâche (panneau et carte Lovelace).
- **Validation par scan.** L'événement `tag_scanned` valide les tâches liées dues ou en retard, sinon la tâche liée à l'échéance la plus proche (validation en avance). L'historique enregistre `actual_minutes: null`, l'utilisateur HA du téléphone (`mobile_app`) et le membre lié à sa personne, ou `null` si inconnu. Le téléphone qui a scanné reçoit « ✓ <tâche> validée » avec le même tag de notification que le rappel ; un double scan dans les 60 s est ignoré.
- **Rappel quotidien des tâches à tag.** À 20:00 par défaut (heure de Home Assistant, réglable via « Heure du rappel » dans les options), les téléphones des appareils de la tâche présents à la maison reçoivent « <tâche> n'est pas faite » / « Scannez le tag pour la valider. ». Répété chaque soir tant que la tâche reste en retard, arrêté dès la validation ; personne à la maison = aucun envoi, pas de report.
- **Notifications étendues aux tâches à tag.** La section Notification est visible pour une tâche déclenchée ou liée à au moins un tag ; le toggle devient « Rappeler si la tâche n'est pas faite » pour une tâche à tag.
- Nouvelles commandes WebSocket `household_maintenance/tags`, `household_maintenance/scan_tag` et `household_maintenance/scan_tag_cancel`.

### Other
- Changement : « seulement à la maison » se base désormais sur la présence de la personne liée au téléphone (repli sur le tracker du téléphone sans personne liée), pour toutes les notifications.
- Stockage version 8 : chaque tâche reçoit `tags: []` à la migration, sans autre modification.

## [1.7.2] - 2026-12-16

### Correctifs
- **Nouveau logo : une maison avec une coche** (tâche ménagère faite), à la place du rectangle bleu barré de jaune qui n'évoquait rien. Une seule couleur, fond transparent, lisible à 24 px sur thème clair comme sombre. Fichiers `brand/icon.png`, `icon@2x.png`, `logo.png`, `logo@2x.png`, `dark_logo.png`, `dark_logo@2x.png` et `assets/logo.svg` remplacés. L'icône de la barre latérale ne change pas.

## [1.7.1] - 2026-12-12

### Correctifs
- **Enchaîner les actions pendant la minute d'annulation.** Le rafraîchissement du bandeau « Annuler (N s) » ne reconstruit plus la carte ni le panneau : les fenêtres « Fait » et « Reporter » restent ouvertes, donc une autre tâche peut être validée ou reportée sans attendre la fin du compte à rebours.
- Plusieurs annulations simultanées restent affichées et chacune peut être annulée indépendamment.

## [1.7.0] - 2026-12-09

### Features
- **Mobile notifications.** The integration can notify companion app phones when a `triggered` task is triggered (dated tasks never notify), and clears the notification when it is completed. Off by default for every task. Defaults (devices, time window 09:00–23:00, presence filter, Android channel) are in the integration options, overrides in the task form. Outside the window a notification is dropped, never deferred.
- **`cycle_end` with several passes.** `end_count` (1–10) fires on the N-th pass below the end threshold; `max_minutes` (0–1440, 0 = off) triggers the task when a cycle runs that long without a detected end. The panel keeps the result of the last cycle (`Finished – 2/2 passes`) until the next one starts.
- After a `max_minutes` timeout, a machine that stays above the start threshold does not trigger the same cycle again: a new cycle needs the power to drop below the end threshold first.
- Storage version 7, migrated automatically; existing triggers and tasks behave as before.

### Other
- Releases are now always marked as the latest GitHub release.

## [1.6.0] - 2026-12-03

### Features
- **Lighter card, configurable content.** Each task row now shows the icon, title, status pill, a short relative due date ("3 d late" for overdue tasks only, "due 2 d ago" for tasks still to do, "in 2 days", a short date beyond 14 days; the full date is the tooltip), the area pill and the estimated duration, plus the **Fait** and **Reporter** buttons. The recurrence, the linked sensor and the absolute due date are hidden by default.
- **New `show` option.** Booleans `status`, `due`, `area`, `duration`, `recurrence`, `trigger` and `postpone` choose what the card shows; the visual editor has a "Contenu affiché" section. Unknown keys and non-boolean values are rejected with a configuration error. Configurations without `show` use the defaults above.

### Fixes
- The English "Linked to {name}" label of the linked sensor was missing.

## [1.5.4] - 2026-12-03

### Fixes
- **Dates follow the Home Assistant profile.** Every date shown by the panel and the card now uses the profile's date format (`dd/mm/yyyy`, `mm/dd/yyyy`, `yyyy/mm/dd`, or the language's numeric format) and time format (12 h or 24 h), in the Home Assistant time zone. The card now shows the due date of each task.
- **Activating a template from the Catalog works again.** The activation dialog threw an undeclared-variable error (`trigger`) as soon as it was opened, so nothing could be activated one at a time.
- **Members tab.** The literal text "nullnull" no longer appears when there are no archived members, and each active member now shows their avatar (person picture, otherwise icon, otherwise initial).

## [1.5.3] - 2026-12-03

### Features
- **Area pill on every task.** The panel and the card now show the task's area (room) as a pill next to the status pill, using the area's Home Assistant icon (falling back to `mdi:home-outline`), with the name truncated past ~16 characters. A task without an area shows a muted "No area" pill in the panel and no area pill in the card.

## [1.5.2] - 2026-12-03

### Features
- **Member selection as tiles.** The **Fait** and **Reporter** popups now show the household members as a row of tiles instead of a drop-down: the avatar when the linked `person.*` entity has a picture, otherwise the icon, otherwise the first initial, with the first name underneath. Tiles are keyboard-friendly (arrow keys, Space/Enter) and wrap on narrow screens.

## [1.5.1] - 2026-12-03

### Fixes
- The **Undo (NN s)** button now lives in its own banner (one entry per pending action) instead of on the task row, so it stays visible after a **Fait** or a postpone removes the task from the card or the active panel list.

## [1.5.0] - 2026-12-02

### Features
- **Household members.** The panel gets a new **Members** tab (administrators only) to add, edit and archive the people of the household, each with a name, an icon, a colour and an optional link to a Home Assistant `person.*` entity. Archived members are never deleted, so their name stays in the history.
- **"Fait" popup.** Pressing **Fait** now opens a popup instead of completing immediately: choose the household member (pre-selected with the last member to have completed a task) and an optional actual duration with quick shortcuts (5, 10, 15, 30 minutes). The member is required when at least one active member exists.
- **Undo (60 seconds).** Every completion or postponement can be undone for 60 seconds with an **Undo (NN s)** button shown right on the task, in the panel and on the card.
- **Postpone.** A dated task gets a **Reporter** button (panel and card) with shortcuts **Tomorrow**, **+3 days**, **+1 week** or a custom date, starting from today at the task's due time.
- **Task icons.** Every task now shows a display icon, and the admin task form (and activation form) accepts an optional icon; empty means automatic (template, then area, then the default broom). The catalog templates each carry a matching icon.
- **"To do" status and the ideal window.** A task that is past its due date but still inside its ideal window is now **À faire / To do** (orange) instead of overdue, with "Overdue from …" once the window ends. The ideal window is editable in the task form (0–365 days after the due date) and pre-filled when activating an interval template.
- **New status colours.** "Due today" is now dark blue; the other statuses keep their colour (overdue red, upcoming blue, scheduled green, grey otherwise).

### Other
- The stored format is migrated automatically to version 6 (household members, per-task icon and ideal window); no manual action is needed.

## [1.4.0] - 2026-12-02

### Features
- **Trigger a task from an entity.** A task with the **On trigger** recurrence can now be linked to a Home Assistant entity, without writing an automation.
  - **State**: the task wakes up when an entity switches to a chosen value (for example an `input_boolean` turning `on`). Only a real change counts; an entity already in that state when Home Assistant starts does not trigger the task.
  - **Cycle end**: follow a power sensor through an appliance cycle. The task starts when the power stays above a threshold, then wakes up when it stays below the end threshold for the chosen duration. A washing machine, dishwasher or tumble dryer plug works this way.
  - The entity is chosen with the native Home Assistant entity picker. Thresholds are bounded (0–100 000 W, 0–240 min) and the end threshold must be below the start threshold.
- **Live trigger state.** Every household member sees "Linked to …" on the task, plus "Cycle running since HH:MM", "Waiting", "Entity unavailable" and the last trigger date. A cycle phase survives a Home Assistant restart, and an unavailable entity freezes it until a valid value returns.
- **Catalog hints.** The dishwasher, laundry-hang and dryer-lint templates now pre-fill the trigger form with sensible cycle thresholds when activated.

### Fixes
- The panel and the Lovelace card URLs now include the integration version (`?v=…`), so browsers and the Home Assistant frontend service worker load the new files immediately after an update instead of a cached copy.

### Other
- The stored format is migrated automatically to version 5; no manual action is needed.
- Documentation covers the new trigger fields, catalog hints and storage migration.

## [1.3.2] - 2026-12-02

### Fixes
- Fixed: the Lovelace card stayed on "Loading…" when a task used a recurrence.

## [1.3.1] - 2026-12-02

### Fixes
- Fixed: the Configure (options) dialog failed with a 500 error on recent Home Assistant versions.

## [1.3.0] - 2026-12-02

Sidebar name and icon can be customised from the integration options.

## [1.2.0] - 2026-12-02

### Features
- A catalog of 44 task templates in French and English, each with recommendations (why, steps, materials, precautions) and suggested frequencies.
- A new **Catalog** tab: activate templates one by one or in bulk, across **multiple areas** (one task per area), track a "last done" date, and get suggested new frequencies after a catalog update.
- Fixed-day recurrence (for example "every Monday at 18:00"), in addition to "every N days", one-off and triggered recurrence.
- A French and English interface for the panel, the card and the card editor.
- Usage-based frequency, a Pets category, and bounded ranges for every catalog value.

### Fixes
- Fixed catalog source URLs that were dead or bot-blocked.
- Fixed the weekly recurrence anchor year and migrated the store automatically to version 4.
- Widened grouped-activation table columns and improved the display of ranges, due help and warnings.

### Other
- Architecture and security audit, and documentation updates.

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

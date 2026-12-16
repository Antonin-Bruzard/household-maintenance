DOMAIN = "household_maintenance"
STORAGE_KEY = f"{DOMAIN}.tasks"
# Version 2: recurrence object, area, effort, assignees, concrete risk and
# completion history. Version 3: catalog link (template_id,
# template_revision_seen) and declared history entries. Version 4: the
# "weekly" recurrence and its "anchor" field (no required field added, so the
# v3 -> v4 migration is a no-op). Version 5: optional entity ``trigger`` and the
# persisted trigger state. Version 6: household ``members``, ``last_member_id``
# and the per-task ``icon`` field (history entries gain ``kind`` and
# ``member_id``). Version 7: per-task ``notify`` and ``notify_state``, and the
# ``end_count`` / ``max_minutes`` settings of ``cycle_end`` triggers. Version 8: per-task
# ``tags`` (lists of Home Assistant NFC tag ids, empty by default). Older stores are
# migrated on load (see store.py).
STORAGE_VERSION = 8
DATA_STORE = "store"
# Read-only task template catalog shipped with the integration (see catalog.py).
CATALOG_DIRECTORY = "catalog"
PANEL_URL = "/household_maintenance/panel.js"
CARD_URL = "/household_maintenance/household-maintenance-card.js"
PANEL_COMPONENT = "household-maintenance-panel"
PANEL_PATH = "household-maintenance"
PANEL_TITLE = "Maintenance"
PANEL_ICON = "mdi:toolbox-outline"
# Options flow keys: the sidebar panel name and icon, customisable per entry.
CONF_SIDEBAR_TITLE = "sidebar_title"
CONF_SIDEBAR_ICON = "sidebar_icon"
EVENT_UPDATED = f"{DOMAIN}_updated"
# Home Assistant event fired by the tag component on every NFC tag scan.
EVENT_TAG_SCANNED = "tag_scanned"
# Daily reminder default time, used when the options cannot be read.
DEFAULT_REMINDER_TIME = "20:00"
SERVICE_TRIGGER = "trigger"
SERVICE_COMPLETE = "complete"
ATTR_TASK_ID = "task_id"
ATTR_ACTUAL_MINUTES = "actual_minutes"
ATTR_MEMBER_ID = "member_id"
SENSOR_DUE_KEY = "due"
SENSOR_DUE_ICON = "mdi:broom"
# Statuses depend on time, so the due sensor is recomputed at least this often.
SENSOR_REFRESH_MINUTES = 15

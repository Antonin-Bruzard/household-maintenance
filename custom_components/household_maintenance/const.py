DOMAIN = "household_maintenance"
STORAGE_KEY = f"{DOMAIN}.tasks"
# Version 2: recurrence object, area, effort, assignees, concrete risk and
# completion history. Version 1 stores are migrated on load (see store.py).
STORAGE_VERSION = 2
DATA_STORE = "store"
PANEL_URL = "/household_maintenance/panel.js"
CARD_URL = "/household_maintenance/household-maintenance-card.js"
PANEL_COMPONENT = "household-maintenance-panel"
PANEL_PATH = "household-maintenance"
PANEL_TITLE = "Maintenance"
PANEL_ICON = "mdi:toolbox-outline"
EVENT_UPDATED = f"{DOMAIN}_updated"

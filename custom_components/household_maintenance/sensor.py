"""Sensor counting the household tasks that are due."""
from __future__ import annotations

from datetime import timedelta
from typing import Any

from homeassistant.components.sensor import SensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.event import async_track_time_change, async_track_time_interval

from .const import (
    DATA_STORE,
    DOMAIN,
    EVENT_UPDATED,
    SENSOR_DUE_ICON,
    SENSOR_DUE_KEY,
    SENSOR_REFRESH_MINUTES,
)
from .store import MaintenanceStore


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback) -> None:
    """Add the due-tasks sensor of the single local task store."""
    async_add_entities([HouseholdMaintenanceDueSensor(hass.data[DOMAIN][DATA_STORE], entry)])


class HouseholdMaintenanceDueSensor(SensorEntity):
    """Number of overdue and due-today tasks, with the first tasks to do.

    The state and the ``tasks`` attribute come from ``model.due_summary``.
    They are recomputed after every task change, at local midnight, and every
    ``SENSOR_REFRESH_MINUTES`` minutes because statuses depend on time.
    """

    _attr_has_entity_name = True
    _attr_translation_key = SENSOR_DUE_KEY
    _attr_icon = SENSOR_DUE_ICON
    _attr_should_poll = False

    def __init__(self, store: MaintenanceStore, entry: ConfigEntry) -> None:
        self._store = store
        self._attr_unique_id = f"{DOMAIN}_{SENSOR_DUE_KEY}"
        # Fixed id so automations can rely on it whatever the UI language.
        self.entity_id = f"sensor.{DOMAIN}_{SENSOR_DUE_KEY}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name="Household Maintenance",
            entry_type=DeviceEntryType.SERVICE,
        )
        self._summary: dict[str, Any] = store.due_summary()

    @property
    def native_value(self) -> int:
        return self._summary["count"]

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return {"tasks": self._summary["tasks"]}

    async def async_added_to_hass(self) -> None:
        self._summary = self._store.due_summary()
        self.async_on_remove(self.hass.bus.async_listen(EVENT_UPDATED, self._async_refresh))
        # async_track_time_change uses the Home Assistant local time zone.
        self.async_on_remove(async_track_time_change(self.hass, self._async_refresh, hour=0, minute=0, second=0))
        self.async_on_remove(
            async_track_time_interval(self.hass, self._async_refresh, timedelta(minutes=SENSOR_REFRESH_MINUTES))
        )

    @callback
    def _async_refresh(self, *_: Any) -> None:
        self._summary = self._store.due_summary()
        self.async_write_ha_state()

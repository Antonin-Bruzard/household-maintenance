"""Config and options flows for the local Household Maintenance integration."""
from __future__ import annotations

from typing import Any

import voluptuous as vol
from homeassistant import config_entries
from homeassistant.helpers import selector

from .const import (
    CONF_SIDEBAR_ICON,
    CONF_SIDEBAR_TITLE,
    DOMAIN,
    PANEL_ICON,
    PANEL_TITLE,
)
from .model import validate_notify_options, validate_sidebar_title


class HouseholdMaintenanceConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """One local instance; production behaviour is intentionally out of scope."""

    VERSION = 1

    async def async_step_user(self, user_input=None):
        await self.async_set_unique_id(DOMAIN)
        self._abort_if_unique_id_configured()
        return self.async_create_entry(title="Maintenance domestique", data={})

    @staticmethod
    def async_get_options_flow(
        config_entry: config_entries.ConfigEntry,
    ) -> config_entries.OptionsFlow:
        """Return the options flow that customises the sidebar entry."""
        return HouseholdMaintenanceOptionsFlow()


class HouseholdMaintenanceOptionsFlow(config_entries.OptionsFlow):
    """Sidebar entry and notification defaults, applied without a restart."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None):
        errors: dict[str, str] = {}
        if user_input is not None:
            try:
                user_input[CONF_SIDEBAR_TITLE] = validate_sidebar_title(
                    user_input.get(CONF_SIDEBAR_TITLE)
                )
            except ValueError:
                errors[CONF_SIDEBAR_TITLE] = "invalid_title"
            try:
                user_input.update(validate_notify_options(user_input))
            except ValueError as exc:
                errors[str(exc)] = "invalid_notify"
            if not errors:
                return self.async_create_entry(data=user_input)

        options = self.config_entry.options
        if user_input is not None:
            # Show the refused input again, not the saved options.
            options = {**options, **user_input}
        try:
            notify = validate_notify_options(options)
        except ValueError:
            notify = validate_notify_options({})
        return self.async_show_form(
            step_id="init",
            data_schema=vol.Schema(
                {
                    vol.Required(
                        CONF_SIDEBAR_TITLE,
                        default=options.get(CONF_SIDEBAR_TITLE, PANEL_TITLE),
                    ): str,
                    vol.Required(
                        CONF_SIDEBAR_ICON,
                        default=options.get(CONF_SIDEBAR_ICON, PANEL_ICON),
                    ): selector.IconSelector(),
                    # Suggested values, not defaults, so the field can be emptied.
                    vol.Optional(
                        "notify_devices",
                        description={"suggested_value": notify["notify_devices"]},
                    ): selector.DeviceSelector(
                        selector.DeviceSelectorConfig(integration="mobile_app", multiple=True)
                    ),
                    vol.Optional(
                        "notify_window_enabled", default=notify["notify_window_enabled"]
                    ): selector.BooleanSelector(),
                    vol.Optional(
                        "notify_window_start", default=notify["notify_window_start"]
                    ): selector.TimeSelector(),
                    vol.Optional(
                        "notify_window_end", default=notify["notify_window_end"]
                    ): selector.TimeSelector(),
                    vol.Optional(
                        "notify_home_only", default=notify["notify_home_only"]
                    ): selector.BooleanSelector(),
                    vol.Optional(
                        "notify_channel",
                        description={"suggested_value": notify["notify_channel"]},
                    ): str,
                    vol.Optional(
                        "notify_reminder_time", default=notify["notify_reminder_time"]
                    ): selector.TimeSelector(),
                }
            ),
            errors=errors,
        )

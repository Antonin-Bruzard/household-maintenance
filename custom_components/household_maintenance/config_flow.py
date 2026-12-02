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
from .model import validate_sidebar_title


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
        return HouseholdMaintenanceOptionsFlow(config_entry)


class HouseholdMaintenanceOptionsFlow(config_entries.OptionsFlow):
    """Customise the sidebar panel name and icon without restarting Home Assistant."""

    def __init__(self, config_entry: config_entries.ConfigEntry) -> None:
        self.config_entry = config_entry

    async def async_step_init(self, user_input: dict[str, Any] | None = None):
        errors: dict[str, str] = {}
        if user_input is not None:
            try:
                user_input[CONF_SIDEBAR_TITLE] = validate_sidebar_title(
                    user_input.get(CONF_SIDEBAR_TITLE)
                )
            except ValueError:
                errors[CONF_SIDEBAR_TITLE] = "invalid_title"
            if not errors:
                return self.async_create_entry(data=user_input)

        options = self.config_entry.options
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
                }
            ),
            errors=errors,
        )

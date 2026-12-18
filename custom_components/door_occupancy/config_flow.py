"""Setup and options forms for Door Occupancy."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, override

import probatio
from homeassistant import config_entries
from homeassistant.core import callback
from homeassistant.helpers import selector

from .const import (
    CONF_DOOR_TRIGGER,
    CONF_INCLUDE_COVERS,
    CONF_INCLUDE_LOCKS,
    CONF_OCCUPANCY_TIMEOUT,
    DEFAULT_DOOR_TRIGGER,
    DEFAULT_INCLUDE_COVERS,
    DEFAULT_INCLUDE_LOCKS,
    DEFAULT_OCCUPANCY_TIMEOUT,
    DOMAIN,
    TRIGGER_BOTH,
    TRIGGER_OPENING,
)

if TYPE_CHECKING:
    from collections.abc import Mapping

    from homeassistant.config_entries import ConfigFlowResult


def _schema(settings: Mapping[str, Any]) -> probatio.Schema:
    return probatio.Schema(
        {
            probatio.Required(
                CONF_OCCUPANCY_TIMEOUT,
                default=settings.get(CONF_OCCUPANCY_TIMEOUT, DEFAULT_OCCUPANCY_TIMEOUT),
            ): probatio.All(probatio.Coerce(int), probatio.Range(min=1, max=600)),
            probatio.Required(
                CONF_INCLUDE_COVERS,
                default=settings.get(CONF_INCLUDE_COVERS, DEFAULT_INCLUDE_COVERS),
            ): selector.BooleanSelector(),
            probatio.Required(
                CONF_INCLUDE_LOCKS,
                default=settings.get(CONF_INCLUDE_LOCKS, DEFAULT_INCLUDE_LOCKS),
            ): selector.BooleanSelector(),
            probatio.Required(
                CONF_DOOR_TRIGGER,
                default=settings.get(CONF_DOOR_TRIGGER, DEFAULT_DOOR_TRIGGER),
            ): selector.SelectSelector(
                selector.SelectSelectorConfig(
                    options=[TRIGGER_OPENING, TRIGGER_BOTH],
                    translation_key=CONF_DOOR_TRIGGER,
                    mode=selector.SelectSelectorMode.DROPDOWN,
                )
            ),
        }
    )


class DoorOccupancyConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Handle the initial config flow for Door Occupancy."""

    VERSION = 1

    @override
    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Show the settings form and create the entry on submit."""
        await self.async_set_unique_id(DOMAIN)
        self._abort_if_unique_id_configured()

        if user_input is not None:
            return self.async_create_entry(title="Door Occupancy", data=user_input)

        return self.async_show_form(step_id="user", data_schema=_schema({}))

    @staticmethod
    @callback
    @override
    def async_get_options_flow(
        _config_entry: config_entries.ConfigEntry,
    ) -> DoorOccupancyOptionsFlow:
        """Return the options flow for an existing entry."""
        return DoorOccupancyOptionsFlow()


class DoorOccupancyOptionsFlow(config_entries.OptionsFlow):
    """Allow every setting to be changed after setup."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Show the options form pre-filled from the entry; save on submit."""
        if user_input is not None:
            # Reuse config entry data; its update listener reloads the entry.
            self.hass.config_entries.async_update_entry(
                self.config_entry, data=user_input
            )
            return self.async_create_entry(title="", data={})

        return self.async_show_form(
            step_id="init", data_schema=_schema(self.config_entry.data)
        )

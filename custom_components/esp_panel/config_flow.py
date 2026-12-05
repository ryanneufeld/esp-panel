"""Config and options flow for ESP Panel."""

from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlow,
)
from homeassistant.core import callback
from homeassistant.helpers import selector

from .const import (
    CONF_DEVICE_ID,
    CONF_NODE_NAME,
    CONF_SOURCE,
    DOMAIN,
    SOURCE_MANUAL,
)
from .esphome_link import ESPHOME_DOMAIN, EsphomeLink, async_get_link
from .options_flow import EspPanelOptionsFlow

class EspPanelConfigFlow(ConfigFlow, domain=DOMAIN):
    """Add a panel: pick an ESPHome device running the ESP Panel package."""

    VERSION = 1

    def __init__(self) -> None:
        self._device_id: str | None = None

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            self._device_id = user_input[CONF_DEVICE_ID]
            await self.async_set_unique_id(self._device_id)
            self._abort_if_unique_id_configured()
            return await self.async_step_check()

        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_DEVICE_ID): selector.DeviceSelector(
                        selector.DeviceSelectorConfig(integration=ESPHOME_DOMAIN)
                    )
                }
            ),
            errors=errors,
        )

    async def async_step_check(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Check the firmware and the "allow HA actions" switch. Re-run on Retry."""
        assert self._device_id is not None
        link = async_get_link(self.hass, self._device_id)
        if link is None:
            return self.async_abort(reason="not_esphome")
        if not self.hass.services.has_service(ESPHOME_DOMAIN, link.service("set_page")):
            return self.async_show_form(
                step_id="check",
                errors={"base": "no_set_page"},
                description_placeholders=self._placeholders(link),
            )
        if not link.allows_ha_actions:
            return self.async_show_form(
                step_id="check",
                errors={"base": "actions_not_allowed"},
                description_placeholders=self._placeholders(link),
            )
        return self.async_create_entry(
            title=link.device_name,
            data={
                CONF_DEVICE_ID: self._device_id,
                CONF_NODE_NAME: link.node_name,
                CONF_SOURCE: SOURCE_MANUAL,
            },
        )

    @staticmethod
    def _placeholders(link: EsphomeLink) -> dict[str, str]:
        return {
            "device": link.device_name,
            "service": f"esphome.{link.service('set_page')}",
        }

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return EspPanelOptionsFlow()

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
    CONF_DASHBOARD,
    CONF_DEVICE_ID,
    CONF_NODE_NAME,
    CONF_SOURCE,
    DOMAIN,
    SOURCE_DASHBOARD,
    SOURCE_MANUAL,
)
from .esphome_link import ESPHOME_DOMAIN, EsphomeLink, async_get_link
from .options_flow import EspPanelOptionsFlow, dashboard_selector
from .sources.dashboard import async_list_dashboards

class EspPanelConfigFlow(ConfigFlow, domain=DOMAIN):
    """Add a panel: pick an ESPHome device running the ESP Panel package."""

    VERSION = 1

    def __init__(self) -> None:
        self._device_id: str | None = None
        self._link: EsphomeLink | None = None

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
        self._link = link
        return await self.async_step_source()

    async def async_step_source(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Choose where the pages come from."""
        return self.async_show_menu(step_id="source", menu_options=["manual", "dashboard"])

    async def async_step_manual(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Pages are edited in the integration options."""
        return self._create(SOURCE_MANUAL)

    async def async_step_dashboard(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Pages come from a dashboard's views."""
        if user_input is not None:
            return self._create(SOURCE_DASHBOARD, {CONF_DASHBOARD: user_input[CONF_DASHBOARD]})
        dashboards = async_list_dashboards(self.hass)
        if not dashboards:
            return self.async_abort(reason="no_dashboards")
        return self.async_show_form(
            step_id="dashboard",
            data_schema=vol.Schema(
                {vol.Required(CONF_DASHBOARD): dashboard_selector(dashboards)}
            ),
        )

    def _create(self, source: str, extra: dict[str, Any] | None = None) -> ConfigFlowResult:
        assert self._link is not None
        return self.async_create_entry(
            title=self._link.device_name,
            data={
                CONF_DEVICE_ID: self._link.device_id,
                CONF_NODE_NAME: self._link.node_name,
                CONF_SOURCE: source,
                **(extra or {}),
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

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
    CONF_BRIGHTNESS_STEP,
    CONF_DEVICE_ID,
    CONF_ENTITY,
    CONF_NODE_NAME,
    CONF_PAGES,
    CONF_REPEAT,
    CONF_ROWS,
    CONF_SOURCE,
    CONF_TITLE,
    DEFAULT_BRIGHTNESS_STEP,
    DEFAULT_REPEAT,
    DOMAIN,
    MAX_ROWS,
    SOURCE_MANUAL,
)
from .esphome_link import ESPHOME_DOMAIN, EsphomeLink, async_get_link

# The simple M2 editor offers this many pages. M3 replaces it with a full editor.
SIMPLE_PAGES = 3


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


class EspPanelOptionsFlow(OptionsFlow):
    """Simple page editor: up to three pages of entities, plus button options."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            pages = []
            for i in range(1, SIMPLE_PAGES + 1):
                entities = user_input.get(f"page_{i}_entities") or []
                if not entities:
                    continue
                if len(entities) > MAX_ROWS:
                    errors[f"page_{i}_entities"] = "too_many_rows"
                    continue
                pages.append(
                    {
                        CONF_TITLE: user_input.get(f"page_{i}_title") or f"Page {len(pages) + 1}",
                        CONF_ROWS: [{CONF_ENTITY: e} for e in entities],
                    }
                )
            if not errors:
                return self.async_create_entry(
                    data={
                        **self.config_entry.options,
                        CONF_PAGES: pages,
                        CONF_BRIGHTNESS_STEP: int(user_input[CONF_BRIGHTNESS_STEP]),
                        CONF_REPEAT: user_input[CONF_REPEAT],
                    }
                )

        options = self.config_entry.options
        current = options.get(CONF_PAGES) or []
        fields: dict[Any, Any] = {}
        for i in range(1, SIMPLE_PAGES + 1):
            page = current[i - 1] if i <= len(current) else {}
            fields[
                vol.Optional(f"page_{i}_title", description={"suggested_value": page.get(CONF_TITLE)})
            ] = selector.TextSelector()
            fields[
                vol.Optional(
                    f"page_{i}_entities",
                    description={
                        "suggested_value": [r[CONF_ENTITY] for r in page.get(CONF_ROWS, [])]
                    },
                )
            ] = selector.EntitySelector(selector.EntitySelectorConfig(multiple=True))
        fields[
            vol.Required(
                CONF_BRIGHTNESS_STEP,
                default=options.get(CONF_BRIGHTNESS_STEP, DEFAULT_BRIGHTNESS_STEP),
            )
        ] = selector.NumberSelector(
            selector.NumberSelectorConfig(min=1, max=50, step=1, mode=selector.NumberSelectorMode.SLIDER, unit_of_measurement="%")
        )
        fields[
            vol.Required(CONF_REPEAT, default=options.get(CONF_REPEAT, DEFAULT_REPEAT))
        ] = selector.BooleanSelector()
        return self.async_show_form(step_id="init", data_schema=vol.Schema(fields), errors=errors)

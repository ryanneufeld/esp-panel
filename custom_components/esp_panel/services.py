"""esp_panel.show_message, goto_page and refresh."""

from __future__ import annotations

import voluptuous as vol

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import config_validation as cv

from .const import DOMAIN
from .controller import PanelController

ATTR_PANEL = "panel"

PANEL = {vol.Required(ATTR_PANEL): cv.string}

SHOW_MESSAGE_SCHEMA = vol.Schema(
    {
        **PANEL,
        vol.Required("title"): cv.string,
        vol.Optional("body", default=""): cv.string,
        vol.Optional("seconds", default=5): vol.All(vol.Coerce(int), vol.Range(min=1, max=3600)),
    }
)
GOTO_PAGE_SCHEMA = vol.All(
    vol.Schema(
        {
            **PANEL,
            vol.Exclusive("index", "page"): vol.All(vol.Coerce(int), vol.Range(min=0)),
            vol.Exclusive("title", "page"): cv.string,
        }
    ),
    cv.has_at_least_one_key("index", "title"),
)
REFRESH_SCHEMA = vol.Schema(PANEL)


def _controller(hass: HomeAssistant, call: ServiceCall) -> PanelController:
    entry = hass.config_entries.async_get_entry(call.data[ATTR_PANEL])
    if entry is None or entry.domain != DOMAIN:
        raise ServiceValidationError(
            translation_domain=DOMAIN, translation_key="unknown_panel"
        )
    if entry.state is not ConfigEntryState.LOADED:
        raise ServiceValidationError(
            translation_domain=DOMAIN,
            translation_key="panel_not_loaded",
            translation_placeholders={"panel": entry.title},
        )
    return entry.runtime_data


def async_register_services(hass: HomeAssistant) -> None:
    async def show_message(call: ServiceCall) -> None:
        controller = _controller(hass, call)
        try:
            await controller.async_show_message(
                call.data["title"], call.data["body"], call.data["seconds"]
            )
        except HomeAssistantError as err:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="panel_offline",
                translation_placeholders={"panel": controller.entry.title},
            ) from err

    async def goto_page(call: ServiceCall) -> None:
        controller = _controller(hass, call)
        if "title" in call.data:
            index = controller.find_menu(call.data["title"])
            if index is None:
                raise ServiceValidationError(
                    translation_domain=DOMAIN,
                    translation_key="unknown_page",
                    translation_placeholders={"page": call.data["title"]},
                )
        else:
            index = call.data["index"]
            if index >= len(controller.menus):
                raise ServiceValidationError(
                    translation_domain=DOMAIN,
                    translation_key="unknown_page",
                    translation_placeholders={"page": str(index)},
                )
        await controller.async_goto_menu(index)

    async def refresh(call: ServiceCall) -> None:
        controller = _controller(hass, call)
        controller.online = True
        await controller.async_push_all()

    hass.services.async_register(DOMAIN, "show_message", show_message, SHOW_MESSAGE_SCHEMA)
    hass.services.async_register(DOMAIN, "goto_page", goto_page, GOTO_PAGE_SCHEMA)
    hass.services.async_register(DOMAIN, "refresh", refresh, REFRESH_SCHEMA)

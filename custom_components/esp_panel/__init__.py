"""ESP Panel: Home Assistant pages on cheap ESPHome displays with buttons."""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryNotReady

from .const import CONF_DEVICE_ID
from .controller import PanelController
from .esphome_link import async_get_link
from .sources.manual import pages_from_options

type EspPanelConfigEntry = ConfigEntry[PanelController]


async def async_setup_entry(hass: HomeAssistant, entry: EspPanelConfigEntry) -> bool:
    """Set up one panel."""
    link = async_get_link(hass, entry.data[CONF_DEVICE_ID])
    if link is None:
        raise ConfigEntryNotReady("ESPHome device for this panel not found")
    controller = PanelController(hass, entry, link, pages_from_options(entry.options))
    await controller.async_start()
    entry.runtime_data = controller
    entry.async_on_unload(entry.add_update_listener(_async_options_updated))
    return True


async def async_unload_entry(hass: HomeAssistant, entry: EspPanelConfigEntry) -> bool:
    """Unload a panel."""
    await entry.runtime_data.async_stop()
    return True


async def _async_options_updated(hass: HomeAssistant, entry: EspPanelConfigEntry) -> None:
    """Apply new pages without a reload."""
    await entry.runtime_data.async_set_pages(pages_from_options(entry.options))

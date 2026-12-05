"""ESP Panel: Home Assistant pages on cheap ESPHome displays with buttons."""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryNotReady

from .const import CONF_DEVICE_ID
from .controller import PanelController
from .esphome_link import async_get_link
from .sources import create_source

type EspPanelConfigEntry = ConfigEntry[PanelController]


async def async_setup_entry(hass: HomeAssistant, entry: EspPanelConfigEntry) -> bool:
    """Set up one panel."""
    link = async_get_link(hass, entry.data[CONF_DEVICE_ID])
    if link is None:
        raise ConfigEntryNotReady("ESPHome device for this panel not found")
    source = create_source(hass, entry)
    controller = PanelController(hass, entry, link, await source.async_load())
    await controller.async_start()
    source.async_listen(controller.async_set_pages)
    entry.runtime_data = controller
    entry.async_on_unload(source.async_stop)
    entry.async_on_unload(entry.add_update_listener(_async_options_updated))
    return True


async def async_unload_entry(hass: HomeAssistant, entry: EspPanelConfigEntry) -> bool:
    """Unload a panel."""
    await entry.runtime_data.async_stop()
    return True


async def _async_options_updated(hass: HomeAssistant, entry: EspPanelConfigEntry) -> None:
    """Rebuild source and pages. The page index is kept in storage."""
    await hass.config_entries.async_reload(entry.entry_id)

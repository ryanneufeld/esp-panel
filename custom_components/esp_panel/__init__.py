"""ESP Panel: Home Assistant pages on cheap ESPHome displays with buttons."""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryNotReady
from homeassistant.helpers import config_validation as cv, device_registry as dr
from homeassistant.helpers.typing import ConfigType

from .const import CONF_DEVICE_ID, DOMAIN
from .controller import PanelController
from .esphome_link import async_get_link
from .services import async_register_services
from .sources import create_source

type EspPanelConfigEntry = ConfigEntry[PanelController]

PLATFORMS = [Platform.SELECT, Platform.SENSOR]
CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Register services once for all panels."""
    async_register_services(hass)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: EspPanelConfigEntry) -> bool:
    """Set up one panel."""
    link = async_get_link(hass, entry.data[CONF_DEVICE_ID])
    if link is None:
        raise ConfigEntryNotReady("ESPHome device for this panel not found")
    source = create_source(hass, entry)
    controller = PanelController(hass, entry, link, await source.async_load())
    await controller.async_start()
    source.async_listen(controller.async_set_root)
    entry.runtime_data = controller
    entry.async_on_unload(source.async_stop)
    entry.async_on_unload(entry.add_update_listener(_async_options_updated))

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    # Show the panel's page entities under the ESPHome device in the UI.
    registry = dr.async_get(hass)
    for device in dr.async_entries_for_config_entry(registry, entry.entry_id):
        if device.via_device_id != link.device_id:
            registry.async_update_device(device.id, via_device_id=link.device_id)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: EspPanelConfigEntry) -> bool:
    """Unload a panel."""
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded:
        await entry.runtime_data.async_stop()
    return unloaded


async def _async_options_updated(hass: HomeAssistant, entry: EspPanelConfigEntry) -> None:
    """Rebuild source and menus. The current screen is kept in storage."""
    await hass.config_entries.async_reload(entry.entry_id)

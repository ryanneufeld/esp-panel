"""Base entity: one small device per panel, linked to its ESPHome device."""

from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity import Entity

from .const import DOMAIN
from .controller import PanelController


class PanelEntity(Entity):
    """Entity bound to a PanelController."""

    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(self, controller: PanelController, key: str) -> None:
        self.controller = controller
        entry_id = controller.entry.entry_id
        self._attr_unique_id = f"{entry_id}_{key}"
        self._attr_translation_key = key
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry_id)},
            name=controller.link.device_name,
            manufacturer="ESP Panel",
            model="Panel pages",
        )

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(self.controller.async_add_listener(self.async_write_ha_state))

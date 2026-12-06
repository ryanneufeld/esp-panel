"""Current menu sensor."""

from __future__ import annotations

from typing import Any

from homeassistant.components.sensor import SensorEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import EspPanelConfigEntry
from .entity import PanelEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: EspPanelConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_add_entities([PageSensor(entry.runtime_data, "page")])


class PageSensor(PanelEntity, SensorEntity):
    """Title of the menu the panel shows."""

    @property
    def native_value(self) -> str:
        return self.controller.screen.menu.title

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        screen = self.controller.screen
        return {
            "index": self.controller.menu_index,
            "count": len(self.controller.menus),
            "pages": self.controller.menu_titles,
            "screen": screen.id,
            "page": screen.page,
            "page_count": screen.pages,
        }

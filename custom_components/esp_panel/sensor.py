"""Current page sensor."""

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
    """Title of the page the panel shows."""

    @property
    def native_value(self) -> str:
        return self.controller.page.title

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return {
            "index": self.controller.page_index,
            "count": len(self.controller.pages),
            "pages": self.controller.page_titles,
        }

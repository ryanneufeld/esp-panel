"""Menu select: jump to a menu from HA or automations."""

from __future__ import annotations

from homeassistant.components.select import SelectEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import EspPanelConfigEntry
from .entity import PanelEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: EspPanelConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_add_entities([PageSelect(entry.runtime_data, "page_select")])


def unique_labels(titles: list[str]) -> list[str]:
    """Select options must be unique: "Home", "Home (2)", ..."""
    seen: dict[str, int] = {}
    labels = []
    for title in titles:
        seen[title] = seen.get(title, 0) + 1
        labels.append(title if seen[title] == 1 else f"{title} ({seen[title]})")
    return labels


class PageSelect(PanelEntity, SelectEntity):
    """Current menu, selectable."""

    @property
    def options(self) -> list[str]:
        return unique_labels(self.controller.menu_titles)

    @property
    def current_option(self) -> str:
        return self.options[self.controller.menu_index]

    async def async_select_option(self, option: str) -> None:
        await self.controller.async_goto_menu(self.options.index(option))

"""Menu sources: where a panel's menu tree comes from."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.helpers import issue_registry as ir

from ..const import (
    CONF_DASHBOARD,
    CONF_DEBUG,
    CONF_SOURCE,
    DOMAIN,
    SOURCE_DASHBOARD,
    SOURCE_MANUAL,
)
from ..model import MenuConfig
from .dashboard import (
    DEFAULT_DASHBOARD,
    DashboardError,
    async_load_dashboard,
    dashboard_key,
    menu_from_dashboard,
)
from .manual import menu_from_options

_LOGGER = logging.getLogger(__name__)

MenuCallback = Callable[[MenuConfig], Awaitable[None]]

EVENT_LOVELACE_UPDATED = "lovelace_updated"


def entry_source(entry: ConfigEntry) -> str:
    """Options override the source chosen at setup."""
    return entry.options.get(CONF_SOURCE) or entry.data.get(CONF_SOURCE) or SOURCE_MANUAL


def entry_dashboard(entry: ConfigEntry) -> str:
    return entry.options.get(CONF_DASHBOARD) or entry.data.get(CONF_DASHBOARD) or DEFAULT_DASHBOARD


def placeholder(notice: str) -> MenuConfig:
    return MenuConfig(title="ESP Panel", notice=notice)


class PageSource:
    """Base: produce the menu tree, and call back when it changes."""

    async def async_load(self) -> MenuConfig:
        raise NotImplementedError

    @callback
    def async_listen(self, on_change: MenuCallback) -> None:
        """Start watching for changes. Default: none."""

    @callback
    def async_stop(self) -> None:
        """Stop watching."""


class ManualSource(PageSource):
    """Menus from the options editor. Option changes reload the entry."""

    def __init__(self, entry: ConfigEntry) -> None:
        self.entry = entry

    async def async_load(self) -> MenuConfig:
        return menu_from_options(self.entry.options)


class DashboardSource(PageSource):
    """Menus from a Lovelace dashboard, rebuilt when it is saved."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self.hass = hass
        self.entry = entry
        self.key = entry_dashboard(entry)
        self._unsub: Callable[[], None] | None = None

    @property
    def _issue_id(self) -> str:
        return f"dashboard_{self.entry.entry_id}"

    async def async_load(self) -> MenuConfig:
        try:
            config = await async_load_dashboard(self.hass, self.key)
        except DashboardError as err:
            _LOGGER.error("%s: %s", self.entry.title, err)
            ir.async_create_issue(
                self.hass,
                DOMAIN,
                self._issue_id,
                is_fixable=False,
                severity=ir.IssueSeverity.ERROR,
                translation_key="dashboard_failed",
                translation_placeholders={
                    "panel": self.entry.title,
                    "dashboard": self.key,
                    "error": str(err),
                },
            )
            return placeholder("Dashboard unavailable")
        ir.async_delete_issue(self.hass, DOMAIN, self._issue_id)
        menu = menu_from_dashboard(
            config, debug=bool(self.entry.options.get(CONF_DEBUG)), name=self.key
        )
        return menu or placeholder("Dashboard has no usable views")

    @callback
    def async_listen(self, on_change: MenuCallback) -> None:
        async def _updated(event: Event) -> None:
            if dashboard_key(event.data.get("url_path")) == self.key:
                await on_change(await self.async_load())

        self._unsub = self.hass.bus.async_listen(EVENT_LOVELACE_UPDATED, _updated)

    @callback
    def async_stop(self) -> None:
        if self._unsub:
            self._unsub()
            self._unsub = None


def create_source(hass: HomeAssistant, entry: ConfigEntry) -> PageSource:
    if entry_source(entry) == SOURCE_DASHBOARD:
        return DashboardSource(hass, entry)
    return ManualSource(entry)

"""PanelController: one per panel. Lays the menu tree out as screens, pushes
them to the device, follows its navigation and acts on tile presses."""

from __future__ import annotations

from collections.abc import Callable
import logging
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import STATE_UNAVAILABLE
from homeassistant.core import Event, EventStateChangedData, HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import (
    area_registry as ar,
    device_registry as dr,
    entity_registry as er,
    issue_registry as ir,
)
from homeassistant.helpers.debounce import Debouncer
from homeassistant.helpers.event import async_track_state_change_event
from homeassistant.helpers.storage import Store
from homeassistant.helpers.translation import async_get_translations

from .const import DEFAULT_TILES_PER_SCREEN, DOMAIN, EVENT_PANEL, PROTOCOL_VERSION, PUSH_DEBOUNCE
from .esphome_link import ESPHOME_DOMAIN, EsphomeLink
from .icons import BUILTIN_MDI, MDI_BUILTIN, IconResolver, mdi_name
from .model import BackItem, MenuConfig, MenuItem, NoticeItem, Screen, TileConfig, build_screens
from .render import Translator, build_payload, render_tile, state_icon, tile_action

_LOGGER = logging.getLogger(__name__)

STORAGE_VERSION = 1


class PanelController:
    """Drive one ESP Panel device."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        link: EsphomeLink,
        root: MenuConfig,
    ) -> None:
        self.hass = hass
        self.entry = entry
        self.link = link
        self.root = root
        self.menus: list[MenuConfig] = list(root.walk())
        self.per_screen = DEFAULT_TILES_PER_SCREEN
        self.screens: list[Screen] = build_screens(root, self.per_screen)
        self.screen_index = 0
        self.online = True
        # Screens the device can cache (from its ready event)
        self.device_cache = 0
        self._dirty: set[int] = set()
        self._store: Store[dict[str, Any]] = Store(
            hass, STORAGE_VERSION, f"{DOMAIN}.{entry.entry_id}"
        )
        self._unsubs: list[Callable[[], None]] = []
        self._listeners: list[Callable[[], None]] = []
        self._unsub_tiles: Callable[[], None] | None = None
        self._debouncer = Debouncer(
            hass,
            _LOGGER,
            cooldown=PUSH_DEBOUNCE,
            immediate=False,
            function=self._async_flush,
        )

    # ------------------------------------------------------------------ setup

    @property
    def screen(self) -> Screen:
        return self.screens[self.screen_index]

    @property
    def menu_index(self) -> int:
        return self.screen.menu_index

    @property
    def menu_titles(self) -> list[str]:
        return [m.title for m in self.menus]

    @property
    def caching(self) -> bool:
        """Whether the device holds every screen, so HA keeps them all current."""
        return 0 < len(self.screens) <= self.device_cache

    async def async_start(self) -> None:
        """Restore state, start listening and push the current screen."""
        stored = await self._store.async_load() or {}
        self.device_cache = int(stored.get("device_cache", 0))
        self._layout(int(stored.get("tiles", DEFAULT_TILES_PER_SCREEN)))
        self.screen_index = int(stored.get("screen", 0))
        if self.screen_index >= len(self.screens):
            self.screen_index = 0

        self._unsubs.append(self.hass.bus.async_listen(EVENT_PANEL, self._handle_event))

        device_entities = [
            e.entity_id
            for e in er.async_entries_for_device(er.async_get(self.hass), self.link.device_id)
            if e.platform == ESPHOME_DOMAIN
        ]
        if device_entities:
            self.online = any(
                (s := self.hass.states.get(e)) is not None and s.state != STATE_UNAVAILABLE
                for e in device_entities
            )
            self._unsubs.append(
                async_track_state_change_event(
                    self.hass, device_entities, self._handle_device_state
                )
            )

        self._subscribe()
        if self.online:
            await self.async_push_all()

    async def async_stop(self) -> None:
        """Stop listening."""
        self._debouncer.async_cancel()
        if self._unsub_tiles:
            self._unsub_tiles()
            self._unsub_tiles = None
        while self._unsubs:
            self._unsubs.pop()()

    @callback
    def async_add_listener(self, listener: Callable[[], None]) -> Callable[[], None]:
        """Call `listener` when the menu or the menu tree changes."""
        self._listeners.append(listener)
        return lambda: self._listeners.remove(listener)

    @callback
    def _notify(self) -> None:
        for listener in list(self._listeners):
            listener()

    @callback
    def _save(self) -> None:
        self._store.async_delay_save(
            lambda: {
                "screen": self.screen_index,
                "device_cache": self.device_cache,
                "tiles": self.per_screen,
            },
            1,
        )

    @callback
    def _layout(self, per_screen: int) -> None:
        self.per_screen = max(1, per_screen)
        self.screens = build_screens(self.root, self.per_screen)

    def find_menu(self, title: str) -> int | None:
        """Index of the first menu with this title (case-insensitive)."""
        wanted = title.strip().casefold()
        return next(
            (i for i, m in enumerate(self.menus) if m.title.strip().casefold() == wanted), None
        )

    def first_screen(self, menu_index: int) -> int:
        return next(s.id for s in self.screens if s.menu_index == menu_index)

    async def async_show_message(self, title: str, body: str, seconds: int) -> None:
        """Full-screen message on the device."""
        await self.hass.services.async_call(
            ESPHOME_DOMAIN,
            self.link.service("show_message"),
            {"title": title, "body": body, "seconds": seconds},
            blocking=True,
        )

    # ------------------------------------------------------------------ events

    @callback
    def _handle_device_state(self, event: Event[EventStateChangedData]) -> None:
        """Pause pushes while the ESPHome device is unavailable."""
        new = event.data["new_state"]
        if new is not None and new.state == STATE_UNAVAILABLE and self.online:
            _LOGGER.debug("%s went unavailable; pausing pushes", self.link.node_name)
            self.online = False

    @callback
    def _handle_event(self, event: Event) -> None:
        data = event.data
        if data.get("panel") != self.link.node_name:
            return
        kind = data.get("type")
        if kind == "ready":
            _LOGGER.debug("%s ready (%s)", self.link.node_name, data)
            self.online = True
            self.hass.async_create_task(self._async_ready(data), eager_start=True)
        elif kind == "page":
            self._handle_device_page(data.get("index"))
        elif kind == "press":
            self.hass.async_create_task(
                self.async_press(str(data.get("tile", ""))), eager_start=True
            )
        # Raw button events are for automations; the device navigates itself.

    @callback
    def _check_version(self, data: dict[str, Any]) -> bool:
        issue_id = f"firmware_{self.entry.entry_id}"
        if str(data.get("v")) == str(PROTOCOL_VERSION):
            ir.async_delete_issue(self.hass, DOMAIN, issue_id)
            return True
        _LOGGER.warning(
            "%s runs ESP Panel firmware with protocol v%s; this integration needs v%s",
            self.link.node_name, data.get("v"), PROTOCOL_VERSION,
        )
        ir.async_create_issue(
            self.hass,
            DOMAIN,
            issue_id,
            is_fixable=False,
            severity=ir.IssueSeverity.ERROR,
            translation_key="firmware_outdated",
            translation_placeholders={"panel": self.entry.title},
        )
        return False

    async def _async_ready(self, data: dict[str, Any]) -> None:
        """Device (re)connected: learn its grid and cache size, send it everything."""
        if not self._check_version(data):
            return
        try:
            self.device_cache = max(0, int(data.get("cache") or 0))
        except ValueError:
            self.device_cache = 0
        try:
            tiles = int(data.get("tiles") or DEFAULT_TILES_PER_SCREEN)
        except ValueError:
            tiles = DEFAULT_TILES_PER_SCREEN
        if tiles != self.per_screen:
            menu = self.menu_index
            self._layout(tiles)
            self.screen_index = self.first_screen(menu)
        try:
            shown = int(data.get("index") or "")
        except ValueError:
            shown = None
        # Follow navigation the device did while HA could not hear it.
        if shown is not None and 0 <= shown < len(self.screens):
            self.screen_index = shown
        self._save()
        self._subscribe()
        self._notify()
        await self.async_push_all()

    @callback
    def _handle_device_page(self, raw: Any) -> None:
        """The device moved to this screen. Follow; send it if it may be stale."""
        try:
            index = int(raw)
        except (TypeError, ValueError):
            return
        if not 0 <= index < len(self.screens):
            return
        self._set_index(index)
        if not self.caching:
            self._dirty.discard(index)
            self.hass.async_create_task(self._async_send(index), eager_start=True)

    @callback
    def _set_index(self, index: int) -> None:
        if index == self.screen_index:
            return
        menu_changed = self.screens[index].menu_index != self.menu_index
        self.screen_index = index
        self._save()
        if not self.caching:
            self._subscribe()
        if menu_changed:
            self._notify()

    async def async_press(self, entity_id: str) -> None:
        """A tile was activated on the device. Only entities on this panel count."""
        if entity_id not in self.root.all_entity_ids():
            _LOGGER.debug("Ignoring press on unknown tile %r", entity_id)
            return
        action = tile_action(self.hass.states.get(entity_id))
        if action is None:
            _LOGGER.debug("%s has no tile action", entity_id)
            return
        _, domain, service = action
        await self.hass.services.async_call(
            domain, service, {"entity_id": entity_id}, blocking=False
        )

    async def async_goto_menu(self, menu_index: int) -> None:
        """Show a menu's first screen."""
        index = self.first_screen(menu_index)
        self._set_index(index)
        self._debouncer.async_cancel()
        self._dirty.discard(index)
        await self._async_send(index, show=True)

    async def async_set_root(self, root: MenuConfig) -> None:
        """Replace the menu tree (e.g. options or dashboard changed)."""
        menu = self.menu_index
        self.root = root
        self.menus = list(root.walk())
        self._layout(self.per_screen)
        self.screen_index = self.first_screen(menu) if menu < len(self.menus) else 0
        self._save()
        self._subscribe()
        self._notify()
        await self.async_push_all()

    @callback
    def _subscribe(self) -> None:
        """Track entities on every screen while caching, else on the current one."""
        if self._unsub_tiles:
            self._unsub_tiles()
            self._unsub_tiles = None
        entity_ids = self.root.all_entity_ids() if self.caching else self.screen.entity_ids
        if entity_ids:
            self._unsub_tiles = async_track_state_change_event(
                self.hass, entity_ids, self._handle_tile_state
            )

    @callback
    def _handle_tile_state(self, event: Event[EventStateChangedData]) -> None:
        entity_id = event.data["entity_id"]
        if self.caching:
            self._dirty.update(s.id for s in self.screens if entity_id in s.entity_ids)
        elif entity_id in self.screen.entity_ids:
            self._dirty.add(self.screen_index)
        self.hass.async_create_task(self._debouncer.async_call(), eager_start=True)

    async def _async_flush(self) -> None:
        """Send screens whose entities changed (debounced). Current screen last."""
        dirty, self._dirty = self._dirty, set()
        if not self.caching:
            dirty &= {self.screen_index}
        for index in sorted(dirty, key=lambda i: i == self.screen_index):
            if index < len(self.screens):
                await self._async_send(index)

    # ------------------------------------------------------------------ render + push

    async def _async_translator(self, entity_ids: set[str]) -> Translator:
        domains = {e.split(".", 1)[0] for e in entity_ids}
        if not domains:
            return lambda *_: None
        strings = await async_get_translations(
            self.hass, self.hass.config.language, "entity_component", domains
        )

        def translate(domain: str, device_class: str | None, state: str) -> str | None:
            for cls in (device_class, "_"):
                if cls and (
                    text := strings.get(
                        f"component.{domain}.entity_component.{cls}.state.{state}"
                    )
                ):
                    return text
            return None

        return translate

    def _precision(self, entity_id: str) -> int | None:
        entry = er.async_get(self.hass).async_get(entity_id)
        if entry is None or not entity_id.startswith("sensor."):
            return None
        sensor_opts = entry.options.get("sensor", {})
        if (p := sensor_opts.get("display_precision")) is not None:
            return int(p)
        if (p := sensor_opts.get("suggested_display_precision")) is not None:
            return int(p)
        private = entry.options.get("sensor.private", {})
        if (p := private.get("suggested_display_precision")) is not None:
            return int(p)
        return None

    def _name_prefixes(self, entity_id: str, menu_title: str) -> list[str | None]:
        """Names to drop from the front of an entity's name: its device, its
        area and the menu it is on. Tiles are small; "Garage Light" in the
        Garage menu is just "Light"."""
        entry = er.async_get(self.hass).async_get(entity_id)
        device = (
            dr.async_get(self.hass).async_get(entry.device_id)
            if entry is not None and entry.device_id
            else None
        )
        area_id = (entry.area_id if entry else None) or (device.area_id if device else None)
        area = ar.async_get(self.hass).async_get_area(area_id) if area_id else None
        return [
            (device.name_by_user or device.name) if device else None,
            area.name if area else None,
            menu_title,
        ]

    async def async_render(
        self, index: int | None = None, *, show: bool = False, reset: bool = False
    ) -> str:
        """Render a screen (default: the current one) to a protocol v2 payload."""
        screen = self.screens[self.screen_index if index is None else index]
        translate = await self._async_translator(screen.entity_ids)
        icons = await IconResolver.async_create(self.hass, screen.entity_ids)

        def fixed(tile: dict[str, Any], icon: str | None, default: str) -> dict[str, Any]:
            """Menu, Back and notice tiles: an MDI or built-in icon, else `default`."""
            name = mdi_name(icon) or BUILTIN_MDI[default]
            tile["icon"] = MDI_BUILTIN.get(name, default)
            if glyph := icons.glyph(name):
                tile["glyph"] = glyph
            return tile

        tiles: list[dict[str, Any]] = []
        for item in screen.items:
            if isinstance(item, BackItem):
                tiles.append(fixed({"back": True, "label": "Back"}, None, "back"))
            elif isinstance(item, MenuItem):
                tiles.append(fixed({"label": item.menu.title, "go": item.target}, item.menu.icon, "folder"))
            elif isinstance(item, NoticeItem):
                tiles.append(fixed({"label": item.text, "color": "muted"}, None, "info"))
            elif isinstance(item, TileConfig):
                state = self.hass.states.get(item.entity_id)
                if item.icon == "none":
                    name, builtin = None, "none"
                else:
                    name = icons.entity_icon(state, item.entity_id, item.icon)
                    guess = state_icon(state) if state is not None else None
                    if name is None and guess:
                        name = BUILTIN_MDI.get(guess)
                    builtin = MDI_BUILTIN.get(name or "") or guess
                tiles.append(
                    render_tile(
                        state,
                        entity_id=item.entity_id,
                        label=item.label,
                        icon=builtin,
                        glyph=icons.glyph(name),
                        translate=translate,
                        precision=self._precision(item.entity_id),
                        strip=self._name_prefixes(item.entity_id, screen.menu.title),
                    )
                )
        extra: dict[str, Any] = {}
        if show:
            extra["show"] = True
        if reset:
            extra["reset"] = True
        return build_payload(
            screen_id=screen.id,
            count=len(self.screens),
            title=screen.menu.title,
            tiles=tiles,
            page=screen.page,
            pages=screen.pages,
            prev=screen.prev,
            next_=screen.next,
            up=screen.up,
            up_focus=screen.up_focus,
            extra=extra,
        )

    async def async_push(self) -> None:
        """Resend the current screen."""
        await self._async_send(self.screen_index)

    async def async_push_all(self) -> None:
        """Replace the device's screens: every screen when it can cache them
        all, else just the current one. The first payload clears its cache; the
        current screen goes last and is shown."""
        self._dirty.clear()
        order = [i for i in range(len(self.screens)) if i != self.screen_index] if self.caching else []
        order.append(self.screen_index)
        for n, index in enumerate(order):
            await self._async_send(index, show=index == self.screen_index, reset=n == 0)

    async def _async_send(self, index: int, *, show: bool = False, reset: bool = False) -> None:
        if not self.online:
            _LOGGER.debug("%s offline; not pushing", self.link.node_name)
            return
        service = self.link.service("set_page")
        if not self.hass.services.has_service(ESPHOME_DOMAIN, service):
            _LOGGER.debug("esphome.%s not registered yet", service)
            return
        payload = await self.async_render(index, show=show, reset=reset)
        try:
            await self.hass.services.async_call(
                ESPHOME_DOMAIN, service, {"payload": payload}, blocking=True
            )
        except HomeAssistantError as err:
            _LOGGER.debug("Push to %s failed: %s", self.link.node_name, err)
            self.online = False

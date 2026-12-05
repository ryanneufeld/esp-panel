"""PanelController: one per panel. Owns the page index, pushes pages, handles buttons."""

from __future__ import annotations

from collections.abc import Callable
import logging
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import STATE_UNAVAILABLE
from homeassistant.core import Event, EventStateChangedData, HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.debounce import Debouncer
from homeassistant.helpers.event import async_track_state_change_event
from homeassistant.helpers.storage import Store
from homeassistant.helpers.translation import async_get_translations

from .const import (
    CONF_BRIGHTNESS_STEP,
    CONF_REPEAT,
    DEFAULT_BRIGHTNESS_STEP,
    DEFAULT_REPEAT,
    DOMAIN,
    EVENT_PANEL,
    PUSH_DEBOUNCE,
    TOGGLEABLE_DOMAINS,
)
from .esphome_link import ESPHOME_DOMAIN, EsphomeLink
from .model import PageConfig
from .render import Translator, build_payload, render_row

_LOGGER = logging.getLogger(__name__)

STORAGE_VERSION = 1


class PanelController:
    """Drive one ESP Panel device."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        link: EsphomeLink,
        pages: list[PageConfig],
    ) -> None:
        self.hass = hass
        self.entry = entry
        self.link = link
        self.pages = pages
        self.page_index = 0
        self.online = True
        # Pages the device can cache (from its ready event); 0 = HA does all paging.
        self.device_cache = 0
        self._dirty: set[int] = set()
        self._store: Store[dict[str, Any]] = Store(
            hass, STORAGE_VERSION, f"{DOMAIN}.{entry.entry_id}"
        )
        self._unsubs: list[Callable[[], None]] = []
        self._listeners: list[Callable[[], None]] = []
        self._unsub_page: Callable[[], None] | None = None
        self._debouncer = Debouncer(
            hass,
            _LOGGER,
            cooldown=PUSH_DEBOUNCE,
            immediate=False,
            function=self._async_flush,
        )

    # ------------------------------------------------------------------ setup

    @property
    def page(self) -> PageConfig:
        return self.pages[self.page_index]

    @property
    def _step(self) -> int:
        return int(self.entry.options.get(CONF_BRIGHTNESS_STEP, DEFAULT_BRIGHTNESS_STEP))

    @property
    def _repeat(self) -> bool:
        return bool(self.entry.options.get(CONF_REPEAT, DEFAULT_REPEAT))

    async def async_start(self) -> None:
        """Restore state, start listening and push the current page."""
        stored = await self._store.async_load() or {}
        self.page_index = int(stored.get("page_index", 0)) % len(self.pages)
        self.device_cache = int(stored.get("device_cache", 0))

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
        if self._unsub_page:
            self._unsub_page()
            self._unsub_page = None
        while self._unsubs:
            self._unsubs.pop()()

    @callback
    def async_add_listener(self, listener: Callable[[], None]) -> Callable[[], None]:
        """Call `listener` when the page or the page list changes."""
        self._listeners.append(listener)
        return lambda: self._listeners.remove(listener)

    @callback
    def _notify(self) -> None:
        for listener in list(self._listeners):
            listener()

    @property
    def caching(self) -> bool:
        """Whether the device holds every page and pages through them itself."""
        return 0 < len(self.pages) <= self.device_cache

    @callback
    def _save(self) -> None:
        self._store.async_delay_save(
            lambda: {"page_index": self.page_index, "device_cache": self.device_cache}, 1
        )

    @property
    def page_titles(self) -> list[str]:
        return [p.title for p in self.pages]

    def find_page(self, title: str) -> int | None:
        """Index of the first page with this title (case-insensitive)."""
        wanted = title.strip().casefold()
        return next(
            (i for i, p in enumerate(self.pages) if p.title.strip().casefold() == wanted), None
        )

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
        if data.get("type") == "ready":
            _LOGGER.debug("%s ready (%s)", self.link.node_name, data)
            self.online = True
            self.hass.async_create_task(self._async_ready(data), eager_start=True)
            return
        if data.get("type") == "page":
            self._handle_device_page(data.get("index"))
            return
        button, action = data.get("button"), data.get("action")
        if button == "TOUCH" and action:
            self.hass.async_create_task(
                self.async_handle_touch(str(action), str(data.get("row", ""))), eager_start=True
            )
            return
        if button and action:
            self.hass.async_create_task(
                self.async_handle_button(str(button), str(action)), eager_start=True
            )

    async def async_handle_button(self, button: str, action: str) -> None:
        """Apply the button table from the spec."""
        if action == "click":
            if button == "A":
                await self.async_set_page(self.page_index - 1)
            elif button == "C":
                await self.async_set_page(self.page_index + 1)
            elif button == "B":
                await self._async_toggle()
            return
        if action == "repeat" and not self._repeat:
            return
        if action in ("hold", "repeat") and button in ("A", "C"):
            await self._async_dim(-self._step if button == "A" else self._step)

    async def async_handle_touch(self, action: str, row: str) -> None:
        """Touch on a page row (touch boards only, see docs/protocol.md).

        click: toggle the row's entity if its domain is toggleable. Anything else
        (hold, other domains, unknown rows) is ignored for now.
        """
        entity_id = self._touch_entity(row)
        if action != "click" or entity_id is None:
            _LOGGER.debug("Ignoring touch %s on row %r", action, row)
            return
        if entity_id.split(".", 1)[0] not in TOGGLEABLE_DOMAINS:
            _LOGGER.debug("Touched %s is not toggleable", entity_id)
            return
        await self.hass.services.async_call(
            "homeassistant", "toggle", {"entity_id": entity_id}, blocking=False
        )

    def _touch_entity(self, row: str) -> str | None:
        """Entity for a TOUCH row id: an entity on one of this panel's pages, or a
        row index on the current page (devices send the index for rows without an id)."""
        if any(row in page.entity_ids for page in self.pages):
            return row
        if row.isdigit() and int(row) < len(self.page.entity_ids):
            return self.page.entity_ids[int(row)]
        return None

    async def _async_toggle(self) -> None:
        target = self.page.resolved_ok_target()
        if target is None:
            _LOGGER.debug("No OK target on page %s", self.page.title)
            return
        await self.hass.services.async_call(
            "homeassistant", "toggle", {"entity_id": target}, blocking=False
        )

    async def _async_dim(self, step: int) -> None:
        target = self.page.resolved_hold_target()
        if target is None or not target.startswith("light."):
            _LOGGER.debug("No light hold target on page %s", self.page.title)
            return
        await self.hass.services.async_call(
            "light",
            "turn_on",
            {"entity_id": target, "brightness_step_pct": step},
            blocking=False,
        )

    # ------------------------------------------------------------------ pages

    async def _async_ready(self, data: dict[str, Any]) -> None:
        """Device (re)connected: learn its cache size and send it everything."""
        try:
            self.device_cache = max(0, int(data.get("cache") or 0))
        except ValueError:
            self.device_cache = 0
        try:
            shown = int(data.get("index") or "")
        except ValueError:
            shown = None
        # Follow pages the device switched to while HA could not hear it.
        if self.caching and shown is not None and 0 <= shown < len(self.pages):
            self._set_index(shown)
        self._save()
        self._subscribe()
        await self.async_push_all()

    @callback
    def _handle_device_page(self, raw: Any) -> None:
        """The device already shows this page; just follow it."""
        try:
            index = int(raw)
        except (TypeError, ValueError):
            return
        if not 0 <= index < len(self.pages):
            return
        if not self.caching:
            # Device and HA disagree on the page list: take over again.
            self.hass.async_create_task(self.async_set_page(index), eager_start=True)
            return
        self._set_index(index)

    @callback
    def _set_index(self, index: int) -> None:
        if index == self.page_index:
            return
        self.page_index = index
        self._save()
        if not self.caching:
            self._subscribe()
        self._notify()

    async def async_set_page(self, index: int) -> None:
        """Switch page (wrapping), persist it and push immediately."""
        self._set_index(index % len(self.pages))
        self._debouncer.async_cancel()
        self._dirty.discard(self.page_index)
        await self.async_push()

    async def async_set_pages(self, pages: list[PageConfig]) -> None:
        """Replace the page list (e.g. options or dashboard changed)."""
        self.pages = pages
        self.page_index %= len(pages)
        self._subscribe()
        self._notify()
        await self.async_push_all()

    @callback
    def _subscribe(self) -> None:
        """Track entities on the current page, or on every page while caching."""
        if self._unsub_page:
            self._unsub_page()
            self._unsub_page = None
        pages = self.pages if self.caching else [self.page]
        entity_ids = {e for p in pages for e in p.entity_ids}
        if entity_ids:
            self._unsub_page = async_track_state_change_event(
                self.hass, entity_ids, self._handle_page_state
            )

    @callback
    def _handle_page_state(self, event: Event[EventStateChangedData]) -> None:
        entity_id = event.data["entity_id"]
        if self.caching:
            self._dirty.update(i for i, p in enumerate(self.pages) if entity_id in p.entity_ids)
        else:
            self._dirty.add(self.page_index)
        self.hass.async_create_task(self._debouncer.async_call(), eager_start=True)

    async def _async_flush(self) -> None:
        """Send pages whose entities changed (debounced)."""
        dirty, self._dirty = self._dirty, set()
        if not self.caching:
            await self.async_push()
            return
        # Current page last (see async_push_all).
        for index in sorted(dirty, key=lambda i: i == self.page_index):
            if index < len(self.pages):
                await self._async_send(index)

    # ------------------------------------------------------------------ render + push

    async def _async_translator(self, page: PageConfig) -> Translator:
        domains = {e.split(".", 1)[0] for e in page.entity_ids}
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

    async def async_render(self, index: int | None = None) -> str:
        """Render a page (default: the current one) to a protocol v1 payload."""
        if index is None:
            index = self.page_index
        page = self.pages[index]
        translate = await self._async_translator(page)
        rows = [
            render_row(
                self.hass.states.get(row.entity_id),
                entity_id=row.entity_id,
                label=row.label,
                icon=row.icon,
                translate=translate,
                precision=self._precision(row.entity_id),
                row_id=row.entity_id,
            )
            for row in page.rows
        ]
        many = len(self.pages) > 1
        hints = {
            "a": "<" if many else None,
            "b": "Toggle" if page.resolved_ok_target() else None,
            "c": ">" if many else None,
        }
        extra = {"cache": True, "show": index == self.page_index} if self.caching else None
        return build_payload(
            title=page.title,
            index=index,
            count=len(self.pages),
            rows=rows,
            hints=hints,
            notice=page.notice,
            extra=extra,
        )

    async def async_push(self) -> None:
        """Send the current page to the device, unless it is offline."""
        await self._async_send(self.page_index)

    async def async_push_all(self) -> None:
        """Send every page when the device caches, else just the current one.

        The current page goes last: firmware that ignores "show" then still ends
        up drawing the right page.
        """
        if self.caching:
            for index in range(len(self.pages)):
                if index != self.page_index:
                    await self._async_send(index)
        await self._async_send(self.page_index)

    async def _async_send(self, index: int) -> None:
        if not self.online:
            _LOGGER.debug("%s offline; not pushing", self.link.node_name)
            return
        service = self.link.service("set_page")
        if not self.hass.services.has_service(ESPHOME_DOMAIN, service):
            _LOGGER.debug("esphome.%s not registered yet", service)
            return
        payload = await self.async_render(index)
        try:
            await self.hass.services.async_call(
                ESPHOME_DOMAIN, service, {"payload": payload}, blocking=True
            )
        except HomeAssistantError as err:
            _LOGGER.debug("Push to %s failed: %s", self.link.node_name, err)
            self.online = False

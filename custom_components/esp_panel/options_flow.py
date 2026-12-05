"""Options flow: menu-driven page and row editor for the manual source.

Edits happen on a working copy of the options. Nothing is stored until the
user picks "Save" in the main menu; closing the dialog discards changes.
"""

from __future__ import annotations

import copy
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigFlowResult, OptionsFlow
from homeassistant.helpers import selector

from .const import (
    CONF_BRIGHTNESS_STEP,
    CONF_DASHBOARD,
    CONF_DEBUG,
    CONF_SOURCE,
    SOURCE_DASHBOARD,
    SOURCE_MANUAL,
    CONF_ENTITY,
    CONF_HOLD_TARGET,
    CONF_ICON,
    CONF_LABEL,
    CONF_OK_TARGET,
    CONF_PAGES,
    CONF_REPEAT,
    CONF_ROWS,
    CONF_TITLE,
    DEFAULT_BRIGHTNESS_STEP,
    DEFAULT_REPEAT,
    ICONS,
    MAX_ROWS,
    TOGGLEABLE_DOMAINS,
)
from .sources import entry_dashboard, entry_source
from .sources.dashboard import (
    DashboardError,
    async_list_dashboards,
    async_load_dashboard,
    pages_from_dashboard,
)

CONF_ENTITIES = "entities"
CONF_PAGE = "page"
CONF_ROW = "row"
ICON_AUTO = "auto"


def _suggested(value: Any) -> dict[str, Any]:
    return {"suggested_value": value}


def _icon_selector() -> selector.SelectSelector:
    return selector.SelectSelector(
        selector.SelectSelectorConfig(
            options=[ICON_AUTO, *ICONS],
            mode=selector.SelectSelectorMode.DROPDOWN,
            translation_key="icon",
        )
    )


def dashboard_selector(dashboards: dict[str, str]) -> selector.SelectSelector:
    return selector.SelectSelector(
        selector.SelectSelectorConfig(
            options=[
                selector.SelectOptionDict(value=key, label=title)
                for key, title in dashboards.items()
            ],
            mode=selector.SelectSelectorMode.DROPDOWN,
        )
    )


def _move(items: list[Any], index: int, delta: int) -> int:
    """Move items[index] by delta (clamped). Return the new index."""
    new = max(0, min(len(items) - 1, index + delta))
    if new != index:
        items.insert(new, items.pop(index))
    return new


class EspPanelOptionsFlow(OptionsFlow):
    """Pages: list, add, edit, delete, reorder. Rows likewise."""

    def __init__(self) -> None:
        self._options: dict[str, Any] | None = None
        self._page = 0
        self._row = 0
        self._dirty = False

    # ------------------------------------------------------------------ helpers

    @property
    def opts(self) -> dict[str, Any]:
        if self._options is None:
            self._options = copy.deepcopy(dict(self.config_entry.options))
            self._options.setdefault(CONF_PAGES, [])
        return self._options

    @property
    def pages(self) -> list[dict[str, Any]]:
        return self.opts[CONF_PAGES]

    @property
    def page(self) -> dict[str, Any]:
        return self.pages[self._page]

    @property
    def rows(self) -> list[dict[str, Any]]:
        return self.page.setdefault(CONF_ROWS, [])

    def _changed(self) -> None:
        self._dirty = True

    def _row_name(self, row: dict[str, Any]) -> str:
        entity_id = row[CONF_ENTITY]
        if row.get(CONF_LABEL):
            return f"{row[CONF_LABEL]} ({entity_id})"
        state = self.hass.states.get(entity_id)
        name = state.attributes.get("friendly_name") if state else None
        return f"{name} ({entity_id})" if name else entity_id

    def _page_summary(self) -> str:
        page = self.page
        lines = [f"**{page.get(CONF_TITLE) or 'Untitled'}**, page {self._page + 1} of {len(self.pages)}"]
        lines += [f"{i}. {self._row_name(r)}" for i, r in enumerate(self.rows, 1)] or ["No rows yet."]
        lines.append(f"B toggles: {page.get(CONF_OK_TARGET) or 'first toggleable row'}")
        lines.append(f"Hold dims: {page.get(CONF_HOLD_TARGET) or 'first light'}")
        return "\n".join(lines)

    # ------------------------------------------------------------------ main menu

    @property
    def source(self) -> str:
        return self.opts.get(CONF_SOURCE) or entry_source(self.config_entry)

    @property
    def dashboard(self) -> str:
        return self.opts.get(CONF_DASHBOARD) or entry_dashboard(self.config_entry)

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        unsaved = "**Unsaved changes.**" if self._dirty else ""
        if self.source == SOURCE_DASHBOARD:
            return self.async_show_menu(
                step_id="init_dashboard",
                menu_options=["source", "settings", "save"],
                description_placeholders={
                    "dashboard": async_list_dashboards(self.hass).get(self.dashboard, self.dashboard),
                    "pages": await self._dashboard_preview(),
                    "unsaved": unsaved,
                },
            )
        menu = ["add_page"]
        if self.pages:
            menu.append("select_page")
        menu += ["source", "settings", "save"]
        listing = "\n".join(
            f"{i}. {p.get(CONF_TITLE) or 'Untitled'} ({len(p.get(CONF_ROWS, []))} rows)"
            for i, p in enumerate(self.pages, 1)
        )
        return self.async_show_menu(
            step_id="init",
            menu_options=menu,
            description_placeholders={"pages": listing or "No pages yet.", "unsaved": unsaved},
        )

    async def _dashboard_preview(self) -> str:
        try:
            config = await async_load_dashboard(self.hass, self.dashboard)
        except DashboardError as err:
            return f"**Problem:** {err}"
        pages = pages_from_dashboard(config)
        if not pages:
            return "No usable views."
        return "\n".join(f"{i}. {p.title} ({len(p.rows)} rows)" for i, p in enumerate(pages, 1))

    async def async_step_source(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        dashboards = async_list_dashboards(self.hass)
        if user_input is not None:
            source = user_input[CONF_SOURCE]
            dashboard = user_input.get(CONF_DASHBOARD)
            if source == SOURCE_DASHBOARD and not dashboard:
                errors[CONF_DASHBOARD] = "dashboard_required"
            else:
                self.opts[CONF_SOURCE] = source
                if dashboard:
                    self.opts[CONF_DASHBOARD] = dashboard
                self._changed()
                return await self.async_step_init()
        fields: dict[Any, Any] = {
            vol.Required(CONF_SOURCE, default=self.source): selector.SelectSelector(
                selector.SelectSelectorConfig(
                    options=[SOURCE_MANUAL, SOURCE_DASHBOARD],
                    mode=selector.SelectSelectorMode.LIST,
                    translation_key="source",
                )
            )
        }
        if dashboards:
            current = self.dashboard if self.dashboard in dashboards else None
            fields[vol.Optional(CONF_DASHBOARD, description=_suggested(current))] = (
                dashboard_selector(dashboards)
            )
        return self.async_show_form(
            step_id="source", data_schema=vol.Schema(fields), errors=errors
        )

    # Menu step ids must exist as methods; the dashboard menu reuses these.
    async_step_init_dashboard = async_step_init

    async def async_step_save(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        return self.async_create_entry(data=self.opts)

    async def async_step_settings(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        if user_input is not None:
            self.opts[CONF_BRIGHTNESS_STEP] = int(user_input[CONF_BRIGHTNESS_STEP])
            self.opts[CONF_REPEAT] = user_input[CONF_REPEAT]
            self.opts[CONF_DEBUG] = user_input.get(CONF_DEBUG, False)
            self._changed()
            return await self.async_step_init()
        return self.async_show_form(
            step_id="settings",
            data_schema=vol.Schema(
                {
                    vol.Required(
                        CONF_BRIGHTNESS_STEP,
                        default=self.opts.get(CONF_BRIGHTNESS_STEP, DEFAULT_BRIGHTNESS_STEP),
                    ): selector.NumberSelector(
                        selector.NumberSelectorConfig(
                            min=1,
                            max=50,
                            step=1,
                            mode=selector.NumberSelectorMode.SLIDER,
                            unit_of_measurement="%",
                        )
                    ),
                    vol.Required(
                        CONF_REPEAT, default=self.opts.get(CONF_REPEAT, DEFAULT_REPEAT)
                    ): selector.BooleanSelector(),
                    vol.Required(
                        CONF_DEBUG, default=self.opts.get(CONF_DEBUG, False)
                    ): selector.BooleanSelector(),
                }
            ),
        )

    # ------------------------------------------------------------------ pages

    async def async_step_add_page(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            entities = user_input.get(CONF_ENTITIES) or []
            if len(entities) > MAX_ROWS:
                errors[CONF_ENTITIES] = "too_many_rows"
            else:
                self.pages.append(
                    {
                        CONF_TITLE: user_input[CONF_TITLE],
                        CONF_ROWS: [{CONF_ENTITY: e} for e in entities],
                    }
                )
                self._page = len(self.pages) - 1
                self._changed()
                return await self.async_step_page()
        return self.async_show_form(
            step_id="add_page",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_TITLE): selector.TextSelector(),
                    vol.Optional(CONF_ENTITIES): selector.EntitySelector(
                        selector.EntitySelectorConfig(multiple=True)
                    ),
                }
            ),
            errors=errors,
        )

    async def async_step_select_page(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        if user_input is not None:
            self._page = int(user_input[CONF_PAGE])
            return await self.async_step_page()
        options = [
            selector.SelectOptionDict(
                value=str(i), label=f"{i + 1}. {p.get(CONF_TITLE) or 'Untitled'}"
            )
            for i, p in enumerate(self.pages)
        ]
        return self.async_show_form(
            step_id="select_page",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_PAGE, default=str(min(self._page, len(self.pages) - 1))): selector.SelectSelector(
                        selector.SelectSelectorConfig(
                            options=options, mode=selector.SelectSelectorMode.LIST
                        )
                    )
                }
            ),
        )

    async def async_step_page(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        menu = ["edit_page"]
        if len(self.rows) < MAX_ROWS:
            menu.append("add_rows")
        if self.rows:
            menu.append("select_row")
        if self._page > 0:
            menu.append("move_page_up")
        if self._page < len(self.pages) - 1:
            menu.append("move_page_down")
        menu += ["delete_page", "init"]
        return self.async_show_menu(
            step_id="page",
            menu_options=menu,
            description_placeholders={"summary": self._page_summary()},
        )

    async def async_step_edit_page(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        if user_input is not None:
            page = self.page
            page[CONF_TITLE] = user_input[CONF_TITLE]
            for key in (CONF_OK_TARGET, CONF_HOLD_TARGET):
                if user_input.get(key):
                    page[key] = user_input[key]
                else:
                    page.pop(key, None)
            self._changed()
            return await self.async_step_page()
        page = self.page
        return self.async_show_form(
            step_id="edit_page",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_TITLE, default=page.get(CONF_TITLE, "")): selector.TextSelector(),
                    vol.Optional(
                        CONF_OK_TARGET, description=_suggested(page.get(CONF_OK_TARGET))
                    ): selector.EntitySelector(
                        selector.EntitySelectorConfig(domain=sorted(TOGGLEABLE_DOMAINS))
                    ),
                    vol.Optional(
                        CONF_HOLD_TARGET, description=_suggested(page.get(CONF_HOLD_TARGET))
                    ): selector.EntitySelector(selector.EntitySelectorConfig(domain="light")),
                }
            ),
        )

    async def async_step_move_page_up(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        self._page = _move(self.pages, self._page, -1)
        self._changed()
        return await self.async_step_page()

    async def async_step_move_page_down(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        self._page = _move(self.pages, self._page, 1)
        self._changed()
        return await self.async_step_page()

    async def async_step_delete_page(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        if user_input is not None:
            if user_input.get("confirm"):
                self.pages.pop(self._page)
                self._page = max(0, min(self._page, len(self.pages) - 1))
                self._changed()
                return await self.async_step_init()
            return await self.async_step_page()
        return self.async_show_form(
            step_id="delete_page",
            data_schema=vol.Schema({vol.Required("confirm", default=False): selector.BooleanSelector()}),
            description_placeholders={"title": self.page.get(CONF_TITLE) or "Untitled"},
        )

    # ------------------------------------------------------------------ rows

    async def async_step_add_rows(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        room = MAX_ROWS - len(self.rows)
        if user_input is not None:
            entities = user_input.get(CONF_ENTITIES) or []
            if len(entities) > room:
                errors[CONF_ENTITIES] = "too_many_rows"
            else:
                self.rows.extend({CONF_ENTITY: e} for e in entities)
                if entities:
                    self._changed()
                return await self.async_step_page()
        return self.async_show_form(
            step_id="add_rows",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_ENTITIES): selector.EntitySelector(
                        selector.EntitySelectorConfig(multiple=True)
                    )
                }
            ),
            description_placeholders={"room": str(room)},
            errors=errors,
        )

    async def async_step_select_row(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        if user_input is not None:
            self._row = int(user_input[CONF_ROW])
            return await self.async_step_row()
        options = [
            selector.SelectOptionDict(value=str(i), label=f"{i + 1}. {self._row_name(r)}")
            for i, r in enumerate(self.rows)
        ]
        return self.async_show_form(
            step_id="select_row",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_ROW, default="0"): selector.SelectSelector(
                        selector.SelectSelectorConfig(
                            options=options, mode=selector.SelectSelectorMode.LIST
                        )
                    )
                }
            ),
        )

    async def async_step_row(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        menu = ["edit_row"]
        if self._row > 0:
            menu.append("move_row_up")
        if self._row < len(self.rows) - 1:
            menu.append("move_row_down")
        menu += ["delete_row", "page"]
        return self.async_show_menu(
            step_id="row",
            menu_options=menu,
            description_placeholders={
                "row": self._row_name(self.rows[self._row]),
                "position": f"{self._row + 1} of {len(self.rows)}",
            },
        )

    async def async_step_edit_row(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        row = self.rows[self._row]
        if user_input is not None:
            row[CONF_ENTITY] = user_input[CONF_ENTITY]
            if label := (user_input.get(CONF_LABEL) or "").strip():
                row[CONF_LABEL] = label
            else:
                row.pop(CONF_LABEL, None)
            icon = user_input.get(CONF_ICON, ICON_AUTO)
            if icon and icon != ICON_AUTO:
                row[CONF_ICON] = icon
            else:
                row.pop(CONF_ICON, None)
            self._changed()
            return await self.async_step_row()
        return self.async_show_form(
            step_id="edit_row",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_ENTITY, default=row[CONF_ENTITY]): selector.EntitySelector(),
                    vol.Optional(CONF_LABEL, description=_suggested(row.get(CONF_LABEL))): selector.TextSelector(),
                    vol.Optional(CONF_ICON, default=row.get(CONF_ICON, ICON_AUTO)): _icon_selector(),
                }
            ),
        )

    async def async_step_move_row_up(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        self._row = _move(self.rows, self._row, -1)
        self._changed()
        return await self.async_step_row()

    async def async_step_move_row_down(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        self._row = _move(self.rows, self._row, 1)
        self._changed()
        return await self.async_step_row()

    async def async_step_delete_row(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        self.rows.pop(self._row)
        self._row = 0
        self._changed()
        return await self.async_step_page()

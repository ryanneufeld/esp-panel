"""Options flow: the menu and tile editor."""

from __future__ import annotations

import json

from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType

from .conftest import FakePanel, setup_panel


class Editor:
    """Drive the options flow one step at a time."""

    def __init__(self, hass: HomeAssistant, entry) -> None:
        self.hass = hass
        self.entry = entry
        self.flow_id: str | None = None
        self.result = None

    async def open(self):
        self.result = await self.hass.config_entries.options.async_init(self.entry.entry_id)
        self.flow_id = self.result["flow_id"]
        return self.result

    async def menu(self, step: str):
        assert self.result["type"] is FlowResultType.MENU, self.result
        assert step in self.result["menu_options"], (step, self.result["menu_options"])
        return await self.submit({"next_step_id": step})

    def opts_pages(self) -> list[dict]:
        flow = self.hass.config_entries.options._progress[self.flow_id]
        return flow.pages

    async def submit(self, data: dict):
        self.result = await self.hass.config_entries.options.async_configure(self.flow_id, data)
        return self.result


async def _editor(hass: HomeAssistant, panel: FakePanel, options: dict | None = None) -> Editor:
    entry = await setup_panel(hass, panel, options)
    ed = Editor(hass, entry)
    await ed.open()
    return ed


def _strip_ids(pages: list[dict]) -> list[dict]:
    return [{k: v for k, v in p.items() if k != "id"} for p in pages]


async def test_add_menus_tiles_and_save(hass: HomeAssistant, fake_panel: FakePanel) -> None:
    ed = await _editor(hass, fake_panel)
    assert ed.result["menu_options"] == ["add_page", "source", "settings", "save"]

    await ed.menu("add_page")
    assert "parent" not in ed.result["data_schema"].schema  # nothing to nest in yet
    await ed.submit({"title": "Home", "entities": ["light.garage", "binary_sensor.door"]})
    assert ed.result["step_id"] == "page"
    assert "Home" in ed.result["description_placeholders"]["summary"]

    await ed.menu("add_rows")
    assert ed.result["description_placeholders"]["room"] == "46"
    await ed.submit({"entities": [f"sensor.s{i}" for i in range(47)]})
    assert ed.result["errors"] == {"entities": "too_many_rows"}
    await ed.submit({"entities": ["sensor.temp"]})

    await ed.menu("init")
    assert "Unsaved" in ed.result["description_placeholders"]["unsaved"]
    await ed.menu("add_page")
    home_id = ed.opts_pages()[0]["id"]
    await ed.submit({"title": "Office", "parent": home_id})
    assert "in Home" in ed.result["description_placeholders"]["summary"]
    await ed.menu("init")
    assert ed.result["description_placeholders"]["pages"] == "- Home (3 tiles)\n  - Office (0 tiles)"
    await ed.menu("save")
    assert ed.result["type"] is FlowResultType.CREATE_ENTRY
    pages = ed.entry.options["pages"]
    assert _strip_ids(pages) == [
        {
            "title": "Home",
            "rows": [
                {"entity": "light.garage"},
                {"entity": "binary_sensor.door"},
                {"entity": "sensor.temp"},
            ],
        },
        {"title": "Office", "rows": [], "parent": home_id},
    ]
    await hass.async_block_till_done()
    # The panel picked up the new menus: Home is the root with Office as a tile.
    last = json.loads(fake_panel.set_page_calls[-1].data["payload"])
    assert (last["title"], last["count"]) == ("Home", 2)
    assert last["tiles"][0] == {"label": "Office", "go": 1, "icon": "folder", "glyph": "F024B"}


OPTIONS = {
    "pages": [
        {"title": "One", "rows": [{"entity": "light.a"}, {"entity": "light.b"}, {"entity": "switch.c"}]},
        {"title": "Two", "rows": []},
        {"title": "Three", "rows": []},
    ],
    "brightness_step": 10,
}


async def _open_page(ed: Editor, index: int) -> None:
    await ed.menu("select_page")
    await ed.submit({"page": str(index)})
    assert ed.result["step_id"] == "page"


async def test_legacy_pages_get_ids_and_nest(hass: HomeAssistant, fake_panel: FakePanel) -> None:
    ed = await _editor(hass, fake_panel, OPTIONS)
    await _open_page(ed, 1)  # Two
    await ed.menu("edit_page")
    parent_options = [o["value"] for o in ed.result["data_schema"].schema["parent"].config["options"]]
    assert parent_options == ["top", "p0", "p2"]  # not itself
    await ed.submit({"title": "Two", "icon": "mdi:sofa", "parent": "p0"})
    await ed.menu("init")
    await _open_page(ed, 0)  # One: Two (its child) can't become its parent
    await ed.menu("edit_page")
    parent_options = [o["value"] for o in ed.result["data_schema"].schema["parent"].config["options"]]
    assert parent_options == ["top", "p2"]
    await ed.submit({"title": "One", "parent": "top"})
    await ed.menu("init")
    await ed.menu("save")
    pages = ed.entry.options["pages"]
    assert [(p["id"], p.get("parent"), p.get("icon")) for p in pages] == [
        ("p0", None, None), ("p1", "p0", "mdi:sofa"), ("p2", None, None)
    ]


async def test_reorder_and_delete_menus(hass: HomeAssistant, fake_panel: FakePanel) -> None:
    options = {**OPTIONS, "pages": [*OPTIONS["pages"][:2], {**OPTIONS["pages"][2], "id": "p2", "parent": "p1"}]}
    ed = await _editor(hass, fake_panel, options)
    await _open_page(ed, 0)
    assert "move_page_up" not in ed.result["menu_options"]
    await ed.menu("move_page_down")
    await ed.menu("move_page_down")
    assert "move_page_down" not in ed.result["menu_options"]
    await ed.menu("move_page_up")

    await ed.menu("init")
    await _open_page(ed, 0)  # Two (now first)
    await ed.menu("delete_page")
    await ed.submit({"confirm": False})  # cancelled
    assert ed.result["step_id"] == "page"
    await ed.menu("delete_page")
    await ed.submit({"confirm": True})
    assert ed.result["step_id"] == "init"
    await ed.menu("save")
    pages = ed.entry.options["pages"]
    assert [(p["title"], p.get("parent")) for p in pages] == [("One", None), ("Three", None)]
    assert ed.entry.options["brightness_step"] == 10  # untouched keys kept


async def test_edit_reorder_delete_tiles(hass: HomeAssistant, fake_panel: FakePanel) -> None:
    hass.states.async_set("light.a", "on", {"friendly_name": "Lamp A"})
    ed = await _editor(hass, fake_panel, OPTIONS)
    await _open_page(ed, 0)
    await ed.menu("select_row")
    await ed.submit({"row": "0"})
    assert ed.result["description_placeholders"]["row"] == "Lamp A (light.a)"

    await ed.menu("edit_row")
    await ed.submit({"entity": "light.a", "label": " Desk ", "icon": "mdi:desk-lamp"})
    await ed.menu("move_row_down")
    assert ed.result["description_placeholders"]["position"] == "2 of 3"
    await ed.menu("page")

    await ed.menu("select_row")
    await ed.submit({"row": "2"})
    await ed.menu("delete_row")
    await ed.menu("select_row")
    await ed.submit({"row": "1"})
    await ed.menu("edit_row")
    await ed.submit({"entity": "light.a", "label": ""})  # clear overrides
    await ed.menu("page")
    await ed.menu("init")
    await ed.menu("save")
    assert ed.entry.options["pages"][0]["rows"] == [{"entity": "light.b"}, {"entity": "light.a"}]


async def test_settings(hass: HomeAssistant, fake_panel: FakePanel) -> None:
    ed = await _editor(hass, fake_panel, OPTIONS)
    await ed.menu("settings")
    await ed.submit({"debug": True})
    await ed.menu("save")
    assert ed.entry.options["debug"] is True


async def test_close_without_save_discards(hass: HomeAssistant, fake_panel: FakePanel) -> None:
    ed = await _editor(hass, fake_panel, OPTIONS)
    await _open_page(ed, 0)
    await ed.menu("delete_page")
    await ed.submit({"confirm": True})
    hass.config_entries.options.async_abort(ed.flow_id)
    assert len(ed.entry.options["pages"]) == 3

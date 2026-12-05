"""Options flow: the menu-driven page editor."""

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

    async def submit(self, data: dict):
        self.result = await self.hass.config_entries.options.async_configure(self.flow_id, data)
        return self.result


async def _editor(hass: HomeAssistant, panel: FakePanel, options: dict | None = None) -> Editor:
    entry = await setup_panel(hass, panel, options)
    ed = Editor(hass, entry)
    await ed.open()
    return ed


async def test_add_pages_rows_and_save(hass: HomeAssistant, fake_panel: FakePanel) -> None:
    ed = await _editor(hass, fake_panel)
    assert ed.result["menu_options"] == ["add_page", "source", "settings", "save"]

    await ed.menu("add_page")
    await ed.submit({"title": "Garage", "entities": ["light.garage", "binary_sensor.door"]})
    assert ed.result["step_id"] == "page"
    assert "Garage" in ed.result["description_placeholders"]["summary"]

    await ed.menu("add_rows")
    assert ed.result["description_placeholders"]["room"] == "4"
    await ed.submit({"entities": [f"sensor.s{i}" for i in range(5)]})
    assert ed.result["errors"] == {"entities": "too_many_rows"}
    await ed.submit({"entities": ["sensor.temp"]})

    await ed.menu("init")
    assert "Unsaved" in ed.result["description_placeholders"]["unsaved"]
    await ed.menu("add_page")
    await ed.submit({"title": "Office"})
    await ed.menu("init")
    await ed.menu("save")
    assert ed.result["type"] is FlowResultType.CREATE_ENTRY
    assert ed.entry.options["pages"] == [
        {
            "title": "Garage",
            "rows": [
                {"entity": "light.garage"},
                {"entity": "binary_sensor.door"},
                {"entity": "sensor.temp"},
            ],
        },
        {"title": "Office", "rows": []},
    ]
    await hass.async_block_till_done()
    # The controller picked up the new pages without a reload.
    last = json.loads(fake_panel.set_page_calls[-1].data["payload"])
    assert (last["title"], last["count"]) == ("Garage", 2)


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


async def test_reorder_and_delete_pages(hass: HomeAssistant, fake_panel: FakePanel) -> None:
    ed = await _editor(hass, fake_panel, OPTIONS)
    await _open_page(ed, 0)
    assert "move_page_up" not in ed.result["menu_options"]
    await ed.menu("move_page_down")
    await ed.menu("move_page_down")
    assert "move_page_down" not in ed.result["menu_options"]
    await ed.menu("move_page_up")

    await ed.menu("init")
    await _open_page(ed, 2)
    await ed.menu("delete_page")
    await ed.submit({"confirm": False})  # cancelled
    assert ed.result["step_id"] == "page"
    await ed.menu("delete_page")
    await ed.submit({"confirm": True})
    assert ed.result["step_id"] == "init"
    await ed.menu("save")
    assert [p["title"] for p in ed.entry.options["pages"]] == ["Two", "One"]
    assert ed.entry.options["brightness_step"] == 10  # untouched keys kept


async def test_edit_reorder_delete_rows(hass: HomeAssistant, fake_panel: FakePanel) -> None:
    hass.states.async_set("light.a", "on", {"friendly_name": "Lamp A"})
    ed = await _editor(hass, fake_panel, OPTIONS)
    await _open_page(ed, 0)
    await ed.menu("select_row")
    await ed.submit({"row": "0"})
    assert ed.result["description_placeholders"]["row"] == "Lamp A (light.a)"

    await ed.menu("edit_row")
    await ed.submit({"entity": "light.a", "label": " Desk ", "icon": "bulb"})
    await ed.menu("move_row_down")
    assert ed.result["description_placeholders"]["position"] == "2 of 3"
    await ed.menu("page")

    await ed.menu("select_row")
    await ed.submit({"row": "2"})
    await ed.menu("delete_row")
    await ed.menu("select_row")
    await ed.submit({"row": "1"})
    await ed.menu("edit_row")
    await ed.submit({"entity": "light.a", "label": "", "icon": "auto"})  # clear overrides
    await ed.menu("page")
    await ed.menu("init")
    await ed.menu("save")
    assert ed.entry.options["pages"][0]["rows"] == [{"entity": "light.b"}, {"entity": "light.a"}]


async def test_page_targets_and_settings(hass: HomeAssistant, fake_panel: FakePanel) -> None:
    ed = await _editor(hass, fake_panel, OPTIONS)
    await _open_page(ed, 0)
    await ed.menu("edit_page")
    await ed.submit({"title": "Lounge", "ok_target": "switch.c", "hold_target": "light.b"})
    assert "switch.c" in ed.result["description_placeholders"]["summary"]
    await ed.menu("edit_page")
    await ed.submit({"title": "Lounge", "hold_target": "light.b"})  # clear OK target
    await ed.menu("init")
    await ed.menu("settings")
    await ed.submit({"brightness_step": 25, "repeat": False, "debug": False})
    await ed.menu("save")
    page = ed.entry.options["pages"][0]
    assert page["title"] == "Lounge"
    assert "ok_target" not in page
    assert page["hold_target"] == "light.b"
    assert (ed.entry.options["brightness_step"], ed.entry.options["repeat"]) == (25, False)


async def test_close_without_save_discards(hass: HomeAssistant, fake_panel: FakePanel) -> None:
    ed = await _editor(hass, fake_panel, OPTIONS)
    await _open_page(ed, 0)
    await ed.menu("delete_page")
    await ed.submit({"confirm": True})
    hass.config_entries.options.async_abort(ed.flow_id)
    assert len(ed.entry.options["pages"]) == 3


async def test_full_page_hides_add_rows(hass: HomeAssistant, fake_panel: FakePanel) -> None:
    full = {"pages": [{"title": "Full", "rows": [{"entity": f"light.l{i}"} for i in range(6)]}]}
    ed = await _editor(hass, fake_panel, full)
    await _open_page(ed, 0)
    assert "add_rows" not in ed.result["menu_options"]

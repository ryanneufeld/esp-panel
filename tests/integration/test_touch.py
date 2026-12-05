"""Touch boards: rows[].id in payloads and TOUCH events from the device."""

from __future__ import annotations

import json

from pytest_homeassistant_custom_component.common import async_mock_service

from homeassistant.core import HomeAssistant, State

from custom_components.esp_panel.const import EVENT_PANEL
from custom_components.esp_panel.render import render_row

from .conftest import NODE, FakePanel, setup_panel

OPTIONS = {
    "pages": [
        {
            "title": "Garage",
            "rows": [
                {"entity": "light.garage"},
                {"entity": "sensor.temp"},
                {"entity": "switch.fan"},
            ],
        },
        {"title": "Office", "rows": [{"entity": "input_boolean.guest"}]},
    ]
}


def _states(hass: HomeAssistant) -> None:
    hass.states.async_set("light.garage", "on", {"supported_color_modes": ["onoff"]})
    hass.states.async_set("sensor.temp", "4.5", {"unit_of_measurement": "°C"})
    hass.states.async_set("switch.fan", "off")
    hass.states.async_set("input_boolean.guest", "off")


async def _touch(hass: HomeAssistant, action: str, row: str, panel: str = NODE) -> None:
    hass.bus.async_fire(
        EVENT_PANEL,
        {"v": "1", "panel": panel, "button": "TOUCH", "action": action, "row": row,
         "x": "160", "y": "56"},
    )
    await hass.async_block_till_done()


def test_render_row_id() -> None:
    assert render_row(State("switch.a", "on"), row_id="switch.a")["id"] == "switch.a"
    assert render_row(None, entity_id="switch.gone", row_id="switch.gone")["id"] == "switch.gone"
    assert "id" not in render_row(State("switch.a", "on"))


async def test_payload_rows_carry_entity_id(hass: HomeAssistant, fake_panel: FakePanel) -> None:
    _states(hass)
    await setup_panel(hass, fake_panel, OPTIONS)
    rows = json.loads(fake_panel.set_page_calls[-1].data["payload"])["rows"]
    assert [r["id"] for r in rows] == ["light.garage", "sensor.temp", "switch.fan"]


async def test_touch_click_toggles_toggleable_rows_only(
    hass: HomeAssistant, fake_panel: FakePanel
) -> None:
    _states(hass)
    toggles = async_mock_service(hass, "homeassistant", "toggle")
    await setup_panel(hass, fake_panel, OPTIONS)
    pushes = len(fake_panel.set_page_calls)

    await _touch(hass, "click", "switch.fan")
    await _touch(hass, "click", "sensor.temp")  # not toggleable: ignored
    await _touch(hass, "click", "0")  # row index fallback (row without id)
    await _touch(hass, "click", "7")  # no such row
    await _touch(hass, "click", "switch.not_on_panel")  # not on any page: ignored
    await _touch(hass, "click", "input_boolean.guest")  # on another page: allowed
    assert [c.data["entity_id"] for c in toggles] == [
        "switch.fan",
        "light.garage",
        "input_boolean.guest",
    ]
    assert len(fake_panel.set_page_calls) == pushes  # touch never changes page


async def test_touch_hold_and_other_panels_ignored(
    hass: HomeAssistant, fake_panel: FakePanel
) -> None:
    _states(hass)
    toggles = async_mock_service(hass, "homeassistant", "toggle")
    turn_on = async_mock_service(hass, "light", "turn_on")
    await setup_panel(hass, fake_panel, OPTIONS)
    pushes = len(fake_panel.set_page_calls)

    await _touch(hass, "hold", "light.garage")
    await _touch(hass, "click", "switch.fan", panel="other")
    assert toggles == []
    assert turn_on == []
    assert len(fake_panel.set_page_calls) == pushes

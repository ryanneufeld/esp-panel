"""PanelController behaviour against a fake ESPHome panel."""

from __future__ import annotations

from datetime import timedelta
import json

from pytest_homeassistant_custom_component.common import async_fire_time_changed, async_mock_service

from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util

from custom_components.esp_panel.const import EVENT_PANEL

from .conftest import NODE, FakePanel, setup_panel

OPTIONS = {
    "pages": [
        {
            "title": "Garage",
            "rows": [
                {"entity": "light.garage"},
                {"entity": "binary_sensor.door", "label": "Door"},
            ],
        },
        {"title": "Climate", "rows": [{"entity": "sensor.temp"}]},
        {"title": "Office", "rows": [{"entity": "switch.fan"}]},
    ]
}


def _pages(panel: FakePanel) -> list[dict]:
    return [json.loads(c.data["payload"]) for c in panel.set_page_calls]


def _states(hass: HomeAssistant) -> None:
    hass.states.async_set(
        "light.garage",
        "on",
        {"friendly_name": "Garage light", "brightness": 128, "supported_color_modes": ["brightness"]},
    )
    hass.states.async_set("binary_sensor.door", "off", {"device_class": "door"})
    hass.states.async_set("sensor.temp", "4.46", {"unit_of_measurement": "°C", "friendly_name": "Temp"})
    hass.states.async_set("switch.fan", "off", {"friendly_name": "Fan"})


async def _event(hass: HomeAssistant, **data) -> None:
    hass.bus.async_fire(EVENT_PANEL, {"v": "1", "panel": NODE, **data})
    await hass.async_block_till_done()


async def test_pushes_on_setup_and_ready(hass: HomeAssistant, fake_panel: FakePanel) -> None:
    _states(hass)
    await setup_panel(hass, fake_panel, OPTIONS)
    page = _pages(fake_panel)[-1]
    assert page["title"] == "Garage"
    assert (page["index"], page["count"]) == (0, 3)
    assert page["rows"][0] == {
        "label": "Garage light", "value": "On", "color": "warn", "level": 50, "icon": "bulb",
        "id": "light.garage",
    }
    assert page["rows"][1]["label"] == "Door"
    assert page["rows"][1]["value"] == "Closed"  # HA translation for door/off
    assert page["hints"] == {"a": "<", "b": "Toggle", "c": ">"}

    fake_panel.set_page_calls.clear()
    await _event(hass, type="ready")
    assert len(fake_panel.set_page_calls) == 1


async def test_events_for_other_panels_ignored(hass: HomeAssistant, fake_panel: FakePanel) -> None:
    await setup_panel(hass, fake_panel, OPTIONS)
    fake_panel.set_page_calls.clear()
    hass.bus.async_fire(EVENT_PANEL, {"v": "1", "panel": "other", "button": "C", "action": "click"})
    await hass.async_block_till_done()
    assert fake_panel.set_page_calls == []


async def test_click_a_c_changes_page_and_wraps(hass: HomeAssistant, fake_panel: FakePanel) -> None:
    _states(hass)
    await setup_panel(hass, fake_panel, OPTIONS)
    await _event(hass, button="C", action="click")
    assert _pages(fake_panel)[-1]["title"] == "Climate"
    await _event(hass, button="C", action="click")
    await _event(hass, button="C", action="click")
    assert _pages(fake_panel)[-1]["title"] == "Garage"
    await _event(hass, button="A", action="click")
    assert _pages(fake_panel)[-1]["title"] == "Office"
    assert _pages(fake_panel)[-1]["index"] == 2


async def test_b_toggles_ok_target(hass: HomeAssistant, fake_panel: FakePanel) -> None:
    _states(hass)
    toggles = async_mock_service(hass, "homeassistant", "toggle")
    await setup_panel(hass, fake_panel, OPTIONS)
    await _event(hass, button="B", action="click")
    assert [c.data["entity_id"] for c in toggles] == ["light.garage"]

    # Page without a toggleable entity: ignored, and no Toggle hint.
    await _event(hass, button="C", action="click")
    assert _pages(fake_panel)[-1]["hints"]["b"] is None
    await _event(hass, button="B", action="click")
    assert len(toggles) == 1


async def test_hold_dims_and_no_page_change(hass: HomeAssistant, fake_panel: FakePanel) -> None:
    _states(hass)
    turn_on = async_mock_service(hass, "light", "turn_on")
    entry = await setup_panel(hass, fake_panel, OPTIONS)
    pushes = len(fake_panel.set_page_calls)
    await _event(hass, button="C", action="hold")
    await _event(hass, button="C", action="repeat")
    await _event(hass, button="C", action="release")
    await _event(hass, button="A", action="hold")
    assert [c.data["brightness_step_pct"] for c in turn_on] == [10, 10, -10]
    assert {c.data["entity_id"] for c in turn_on} == {"light.garage"}
    assert len(fake_panel.set_page_calls) == pushes  # no page change

    hass.config_entries.async_update_entry(entry, options={**OPTIONS, "repeat": False, "brightness_step": 25})
    await hass.async_block_till_done()
    turn_on.clear()
    await _event(hass, button="C", action="hold")
    await _event(hass, button="C", action="repeat")
    assert [c.data["brightness_step_pct"] for c in turn_on] == [25]


async def test_state_change_pushes_debounced_current_page_only(
    hass: HomeAssistant, fake_panel: FakePanel
) -> None:
    _states(hass)
    await setup_panel(hass, fake_panel, OPTIONS)
    fake_panel.set_page_calls.clear()

    hass.states.async_set("light.garage", "off", {"supported_color_modes": ["brightness"]})
    hass.states.async_set("binary_sensor.door", "on", {"device_class": "door"})
    await hass.async_block_till_done()
    assert fake_panel.set_page_calls == []  # still debouncing
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=1))
    await hass.async_block_till_done()
    assert len(fake_panel.set_page_calls) == 1
    rows = _pages(fake_panel)[-1]["rows"]
    assert rows[0]["level"] == 0
    assert rows[1]["value"] == "Open"

    # Entity on another page: no push.
    fake_panel.set_page_calls.clear()
    hass.states.async_set("sensor.temp", "9")
    await hass.async_block_till_done()
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=2))
    await hass.async_block_till_done()
    assert fake_panel.set_page_calls == []


async def test_display_precision(hass: HomeAssistant, fake_panel: FakePanel) -> None:
    reg = er.async_get(hass)
    reg.async_get_or_create("sensor", "test", "temp", suggested_object_id="temp")
    reg.async_update_entity_options("sensor.temp", "sensor", {"display_precision": 1})
    _states(hass)
    await setup_panel(hass, fake_panel, {"pages": [OPTIONS["pages"][1]]})
    row = _pages(fake_panel)[-1]["rows"][0]
    assert (row["value"], row["unit"]) == ("4.5", "°C")
    assert _pages(fake_panel)[-1]["hints"] == {"a": None, "b": None, "c": None}


async def test_pause_while_unavailable_resume_on_ready(
    hass: HomeAssistant, fake_panel: FakePanel
) -> None:
    _states(hass)
    reg = er.async_get(hass)
    reg.async_get_or_create(
        "light", "esphome", "backlight", device_id=fake_panel.device_id,
        suggested_object_id="m5_panel_backlight",
    )
    hass.states.async_set("light.m5_panel_backlight", "on")
    await setup_panel(hass, fake_panel, OPTIONS)
    fake_panel.set_page_calls.clear()

    hass.states.async_set("light.m5_panel_backlight", "unavailable")
    await hass.async_block_till_done()
    await _event(hass, button="C", action="click")
    assert fake_panel.set_page_calls == []

    await _event(hass, type="ready")
    assert _pages(fake_panel)[-1]["title"] == "Climate"


async def test_page_index_survives_restart(hass: HomeAssistant, fake_panel: FakePanel) -> None:
    _states(hass)
    entry = await setup_panel(hass, fake_panel, OPTIONS)
    await _event(hass, button="C", action="click")
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=5))  # flush delayed save
    await hass.async_block_till_done()

    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert _pages(fake_panel)[-1]["title"] == "Climate"


async def test_placeholder_page_without_options(hass: HomeAssistant, fake_panel: FakePanel) -> None:
    await setup_panel(hass, fake_panel)
    page = _pages(fake_panel)[-1]
    assert page["title"] == "ESP Panel"
    assert page["notice"]
    assert page["rows"] == []

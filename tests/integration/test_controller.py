"""PanelController behaviour against a fake ESPHome panel (protocol v2)."""

from __future__ import annotations

from datetime import timedelta
import json

from pytest_homeassistant_custom_component.common import async_fire_time_changed, async_mock_service

from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er, issue_registry as ir
from homeassistant.util import dt as dt_util

from custom_components.esp_panel.const import DOMAIN, EVENT_PANEL

from .conftest import NODE, FakePanel, setup_panel

# Home (root, 2 submenus + 1 tile) > Garage (3 tiles) > Workshop (1 tile); Climate (1 tile)
OPTIONS = {
    "pages": [
        {"id": "home", "title": "Home", "rows": [{"entity": "switch.fan"}]},
        {
            "id": "garage",
            "title": "Garage",
            "parent": "home",
            "icon": "garage",
            "rows": [
                {"entity": "light.garage"},
                {"entity": "binary_sensor.door", "label": "Door"},
                {"entity": "lock.side"},
            ],
        },
        {"id": "climate", "title": "Climate", "parent": "home", "rows": [{"entity": "sensor.temp"}]},
        {"id": "shop", "title": "Workshop", "parent": "garage", "rows": [{"entity": "scene.work"}]},
    ]
}
# Screens with 6 tiles: 0 Home, 1 Garage, 2 Workshop, 3 Climate


def _sent(panel: FakePanel) -> list[dict]:
    return [json.loads(c.data["payload"]) for c in panel.set_page_calls]


def _states(hass: HomeAssistant) -> None:
    hass.states.async_set(
        "light.garage",
        "on",
        {"friendly_name": "Garage light", "brightness": 128, "supported_color_modes": ["brightness"]},
    )
    hass.states.async_set("binary_sensor.door", "off", {"device_class": "door"})
    hass.states.async_set("lock.side", "unlocked", {"friendly_name": "Side door"})
    hass.states.async_set("sensor.temp", "4.46", {"unit_of_measurement": "°C", "friendly_name": "Temp"})
    hass.states.async_set("switch.fan", "off", {"friendly_name": "Fan"})
    hass.states.async_set("scene.work", "unknown", {"friendly_name": "Work"})


async def _event(hass: HomeAssistant, **data) -> None:
    hass.bus.async_fire(EVENT_PANEL, {"v": "2", "panel": NODE, **data})
    await hass.async_block_till_done()


async def _panel(hass: HomeAssistant, panel: FakePanel, cache: str = "24", options=OPTIONS):
    _states(hass)
    entry = await setup_panel(hass, panel, options)
    panel.set_page_calls.clear()
    await _event(hass, type="ready", cache=cache, tiles="6", index="")
    return entry


async def test_setup_pushes_root_screen(hass: HomeAssistant, fake_panel: FakePanel) -> None:
    _states(hass)
    await setup_panel(hass, fake_panel, OPTIONS)
    root = _sent(fake_panel)[-1]
    assert {k: root[k] for k in ("v", "id", "count", "title", "page", "pages", "prev", "next", "up")} == {
        "v": 2, "id": 0, "count": 4, "title": "Home", "page": 0, "pages": 1, "prev": 0, "next": 0, "up": -1,
    }
    assert (root["show"], root["reset"]) == (True, True)
    assert root["tiles"] == [
        {"label": "Garage", "go": 1, "icon": "garage", "glyph": "F06D9"},
        {"label": "Climate", "go": 3, "icon": "folder", "glyph": "F024B"},
        # HA's switch icon for "off" (toggle-switch-variant-off); 2.0 firmware gets "power"
        {"label": "Fan", "value": "Off", "color": "ok", "icon": "power", "glyph": "F1A26",
         "id": "switch.fan", "act": "Toggle"},
    ]


async def test_ready_sends_every_screen_current_last(hass: HomeAssistant, fake_panel: FakePanel) -> None:
    await _panel(hass, fake_panel)
    sent = _sent(fake_panel)
    assert [(p["id"], p.get("show", False), p.get("reset", False)) for p in sent] == [
        (1, False, True), (2, False, False), (3, False, False), (0, True, False)
    ]
    garage, shop = sent[0], sent[1]
    assert (garage["up"], garage["up_focus"]) == (0, 0)
    assert garage["tiles"][0] == {"back": True, "label": "Back", "icon": "back", "glyph": "F004D"}
    assert garage["tiles"][1] == {"label": "Workshop", "go": 2, "icon": "folder", "glyph": "F024B"}
    assert garage["tiles"][2] == {
        "label": "Light", "value": "On", "color": "warn", "level": 50, "icon": "bulb",
        "glyph": "F0335", "id": "light.garage", "act": "Toggle",
    }  # "Garage light" in the Garage menu
    assert garage["tiles"][3]["label"] == "Door"
    assert garage["tiles"][3]["value"] == "Closed"  # HA translation for door/off
    assert "act" not in garage["tiles"][3]
    assert garage["tiles"][4]["act"] == "Lock"  # unlocked lock: lock only
    assert (shop["up"], shop["up_focus"]) == (1, 1)
    assert shop["tiles"][1]["act"] == "Run"


async def test_small_cache_sends_current_and_follows_on_demand(
    hass: HomeAssistant, fake_panel: FakePanel
) -> None:
    await _panel(hass, fake_panel, cache="2")
    assert [(p["id"], p["show"], p["reset"]) for p in _sent(fake_panel)] == [(0, True, True)]
    fake_panel.set_page_calls.clear()
    await _event(hass, type="page", index="3")
    assert [(p["id"], p.get("show", False)) for p in _sent(fake_panel)] == [(3, False)]


async def test_page_events_followed_without_resend_when_caching(
    hass: HomeAssistant, fake_panel: FakePanel
) -> None:
    await _panel(hass, fake_panel)
    fake_panel.set_page_calls.clear()
    await _event(hass, type="page", index="1")
    await _event(hass, type="page", index="99")  # ignored
    assert fake_panel.set_page_calls == []
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    assert entry.runtime_data.screen_index == 1
    assert entry.runtime_data.screen.menu.title == "Garage"


async def test_tiles_per_screen_from_ready(hass: HomeAssistant, fake_panel: FakePanel) -> None:
    many = {"pages": [{"title": "Lots", "rows": [{"entity": f"light.l{i}"} for i in range(10)]}]}
    await _panel(hass, fake_panel, options=many)
    assert [(p["id"], p["page"], p["pages"], len(p["tiles"])) for p in _sent(fake_panel)] == [
        (1, 1, 2, 4), (0, 0, 2, 6)
    ]
    fake_panel.set_page_calls.clear()
    await _event(hass, type="ready", cache="24", tiles="9", index="")
    assert [(p["id"], p["pages"], len(p["tiles"])) for p in _sent(fake_panel)] == [(1, 2, 1), (0, 2, 9)]


async def test_press_acts_on_panel_entities_only(hass: HomeAssistant, fake_panel: FakePanel) -> None:
    toggles = async_mock_service(hass, "homeassistant", "toggle")
    locks = async_mock_service(hass, "lock", "lock")
    scenes = async_mock_service(hass, "scene", "turn_on")
    await _panel(hass, fake_panel)
    await _event(hass, type="press", tile="light.garage", index="1")
    await _event(hass, type="press", tile="lock.side", index="1")
    await _event(hass, type="press", tile="scene.work", index="2")
    await _event(hass, type="press", tile="binary_sensor.door", index="1")  # no action
    await _event(hass, type="press", tile="light.not_on_panel", index="1")
    assert [c.data["entity_id"] for c in toggles] == ["light.garage"]
    assert [c.data["entity_id"] for c in locks] == ["lock.side"]
    assert [c.data["entity_id"] for c in scenes] == ["scene.work"]

    hass.states.async_set("lock.side", "locked")
    await _event(hass, type="press", tile="lock.side", index="1")
    assert len(locks) == 1  # never unlocks


async def test_raw_buttons_and_other_panels_ignored(hass: HomeAssistant, fake_panel: FakePanel) -> None:
    toggles = async_mock_service(hass, "homeassistant", "toggle")
    await _panel(hass, fake_panel)
    fake_panel.set_page_calls.clear()
    await _event(hass, button="B", action="click")
    await _event(hass, button="C", action="hold")
    hass.bus.async_fire(EVENT_PANEL, {"v": "2", "panel": "other", "type": "press", "tile": "switch.fan"})
    await hass.async_block_till_done()
    assert fake_panel.set_page_calls == []
    assert toggles == []


async def test_state_change_resends_screens_showing_it(hass: HomeAssistant, fake_panel: FakePanel) -> None:
    await _panel(hass, fake_panel)
    fake_panel.set_page_calls.clear()
    hass.states.async_set("light.garage", "off", {"supported_color_modes": ["brightness"]})
    hass.states.async_set("switch.fan", "on")
    await hass.async_block_till_done()
    assert fake_panel.set_page_calls == []  # still debouncing
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=1))
    await hass.async_block_till_done()
    sent = _sent(fake_panel)
    assert [(p["id"], p.get("show", False)) for p in sent] == [(1, False), (0, False)]  # current last
    assert sent[0]["tiles"][2]["level"] == 0


async def test_state_change_without_cache_only_current(hass: HomeAssistant, fake_panel: FakePanel) -> None:
    await _panel(hass, fake_panel, cache="0")
    fake_panel.set_page_calls.clear()
    hass.states.async_set("light.garage", "off")  # on Garage, not shown
    await hass.async_block_till_done()
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=1))
    await hass.async_block_till_done()
    assert fake_panel.set_page_calls == []
    await _event(hass, type="page", index="1")
    fake_panel.set_page_calls.clear()
    hass.states.async_set("light.garage", "on")
    await hass.async_block_till_done()
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=2))
    await hass.async_block_till_done()
    assert [p["id"] for p in _sent(fake_panel)] == [1]


async def test_old_firmware_raises_repair_issue(hass: HomeAssistant, fake_panel: FakePanel) -> None:
    entry = await setup_panel(hass, fake_panel, OPTIONS)
    fake_panel.set_page_calls.clear()
    hass.bus.async_fire(EVENT_PANEL, {"v": "1", "panel": NODE, "type": "ready", "cache": "12"})
    await hass.async_block_till_done()
    assert fake_panel.set_page_calls == []
    issue_id = f"firmware_{entry.entry_id}"
    assert ir.async_get(hass).async_get_issue(DOMAIN, issue_id).translation_key == "firmware_outdated"
    await _event(hass, type="ready", cache="24", tiles="6", index="")
    assert ir.async_get(hass).async_get_issue(DOMAIN, issue_id) is None
    assert fake_panel.set_page_calls


async def test_labels_drop_device_area_and_menu_names(hass: HomeAssistant, fake_panel: FakePanel) -> None:
    from homeassistant.helpers import area_registry as ar, device_registry as dr
    from pytest_homeassistant_custom_component.common import MockConfigEntry

    other = MockConfigEntry(domain="test")
    other.add_to_hass(hass)
    area = ar.async_get(hass).async_create("Workbench")
    device = dr.async_get(hass).async_get_or_create(
        config_entry_id=other.entry_id, identifiers={("test", "plug")}, name="Shelly Plug"
    )
    dr.async_get(hass).async_update_device(device.id, area_id=area.id)
    er.async_get(hass).async_get_or_create(
        "switch", "test", "plug", device_id=device.id, suggested_object_id="plug"
    )
    hass.states.async_set("switch.plug", "on", {"friendly_name": "Shelly Plug Workbench Saw"})
    hass.states.async_set("light.garage_main", "on", {"friendly_name": "Garage Main light"})
    await setup_panel(hass, fake_panel, {"pages": [{"title": "Garage", "rows": [
        {"entity": "switch.plug"}, {"entity": "light.garage_main"}, {"entity": "light.garage_main", "label": "Garage Main"},
    ]}]})
    labels = [t["label"] for t in _sent(fake_panel)[-1]["tiles"]]
    assert labels == ["Saw", "Main light", "Garage Main"]


async def test_icons_follow_ha(hass: HomeAssistant, fake_panel: FakePanel) -> None:
    """Same order as the dashboard: tile override, entity setting, attribute, HA defaults."""
    reg = er.async_get(hass)
    reg.async_get_or_create("light", "test", "custom", suggested_object_id="custom")
    reg.async_update_entity("light.custom", icon="mdi:ceiling-light")
    hass.states.async_set("light.custom", "on")
    hass.states.async_set("light.off", "off")
    hass.states.async_set("binary_sensor.door", "on", {"device_class": "door"})
    hass.states.async_set("sensor.attr", "1", {"icon": "mdi:car-battery"})
    hass.states.async_set("sensor.battery", "15", {"device_class": "battery"})
    hass.states.async_set("sensor.odd", "1", {"icon": "hass:not-mdi"})
    rows = [
        {"entity": "light.custom"},
        {"entity": "light.off"},
        {"entity": "binary_sensor.door"},
        {"entity": "sensor.attr"},
        {"entity": "light.off", "icon": "mdi:desk-lamp"},
        {"entity": "light.off", "icon": "bulb"},  # 2.0 built-in name
        {"entity": "light.off", "icon": "none"},
        {"entity": "sensor.battery"},
    ]
    await setup_panel(hass, fake_panel, {"pages": [{"title": "Icons", "rows": rows}]})
    await _event(hass, type="ready", cache="24", tiles="9", index="")
    tiles = _sent(fake_panel)[-1]["tiles"]
    assert [(t.get("glyph"), t.get("icon")) for t in tiles[:8]] == [
        ("F0769", "bulb"),  # ceiling-light, set on the entity
        ("F0E4F", "bulb"),  # lightbulb-off: HA's light icon for "off"
        ("F081C", "door"),  # door-open
        ("F010C", None),  # car-battery from the attribute; no built-in match
        ("F095F", "bulb"),  # desk-lamp override
        ("F0335", "bulb"),
        (None, None),
        ("F007A", None),  # battery-10 from HA's range icons
    ]


async def test_display_precision(hass: HomeAssistant, fake_panel: FakePanel) -> None:
    reg = er.async_get(hass)
    reg.async_get_or_create("sensor", "test", "temp", suggested_object_id="temp")
    reg.async_update_entity_options("sensor.temp", "sensor", {"display_precision": 1})
    _states(hass)
    await setup_panel(hass, fake_panel, {"pages": [OPTIONS["pages"][2]]})
    tile = _sent(fake_panel)[-1]["tiles"][0]
    assert (tile["value"], tile["unit"]) == ("4.5", "°C")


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
    await _event(hass, type="page", index="3")
    assert fake_panel.set_page_calls == []

    # The device kept its screen while HA could not hear it.
    await _event(hass, type="ready", cache="24", tiles="6", index="1")
    assert _sent(fake_panel)[-1]["id"] == 1
    assert _sent(fake_panel)[-1]["show"] is True


async def test_screen_survives_restart(hass: HomeAssistant, fake_panel: FakePanel, freezer) -> None:
    entry = await _panel(hass, fake_panel)
    await _event(hass, type="page", index="3")
    freezer.tick(timedelta(seconds=5))  # flush the delayed save
    async_fire_time_changed(hass)
    await hass.async_block_till_done()

    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert _sent(fake_panel)[-1]["title"] == "Climate"


async def test_placeholder_without_options(hass: HomeAssistant, fake_panel: FakePanel) -> None:
    await setup_panel(hass, fake_panel)
    screen = _sent(fake_panel)[-1]
    assert screen["title"] == "ESP Panel"
    assert screen["tiles"] == [
        {"label": "Add menus in the integration options", "color": "muted", "icon": "info", "glyph": "F02FD"}
    ]


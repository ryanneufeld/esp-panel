"""Device-side paging: the panel caches every page and switches A/C itself."""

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
        {"title": "Garage", "rows": [{"entity": "light.garage"}]},
        {"title": "Office", "rows": [{"entity": "switch.desk"}]},
        {"title": "Climate", "rows": [{"entity": "sensor.temp"}]},
    ]
}


def _payloads(panel: FakePanel) -> list[dict]:
    return [json.loads(c.data["payload"]) for c in panel.set_page_calls]


async def _event(hass: HomeAssistant, **data) -> None:
    hass.bus.async_fire(EVENT_PANEL, {"v": "1", "panel": NODE, **data})
    await hass.async_block_till_done()


def _states(hass: HomeAssistant) -> None:
    hass.states.async_set("light.garage", "on", {"supported_color_modes": ["brightness"], "brightness": 255})
    hass.states.async_set("switch.desk", "off")
    hass.states.async_set("sensor.temp", "20")


async def _caching_panel(hass: HomeAssistant, panel: FakePanel, cache: str = "12"):
    _states(hass)
    entry = await setup_panel(hass, panel, OPTIONS)
    panel.set_page_calls.clear()
    await _event(hass, type="ready", cache=cache, index="")
    return entry


async def test_ready_with_cache_sends_all_pages_current_last(hass: HomeAssistant, fake_panel: FakePanel) -> None:
    await _caching_panel(hass, fake_panel)
    sent = _payloads(fake_panel)
    assert [(p["index"], p["show"], p["cache"]) for p in sent] == [
        (1, False, True), (2, False, True), (0, True, True)
    ]


async def test_cache_too_small_falls_back(hass: HomeAssistant, fake_panel: FakePanel) -> None:
    await _caching_panel(hass, fake_panel, cache="2")
    sent = _payloads(fake_panel)
    assert len(sent) == 1 and "cache" not in sent[0] and "show" not in sent[0]


async def test_device_page_event_follows_without_push(hass: HomeAssistant, fake_panel: FakePanel) -> None:
    entry = await _caching_panel(hass, fake_panel)
    toggles = async_mock_service(hass, "homeassistant", "toggle")
    fake_panel.set_page_calls.clear()
    await _event(hass, type="page", index="1")
    assert fake_panel.set_page_calls == []  # device already shows it
    sensor = next(
        e.entity_id for e in er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id)
        if e.translation_key == "page"
    )
    assert hass.states.get(sensor).state == "Office"
    # B now acts on the device's page.
    await _event(hass, button="B", action="click")
    assert toggles[0].data["entity_id"] == "switch.desk"
    # Garbage is ignored.
    await _event(hass, type="page", index="9")
    await _event(hass, type="page", index="x")
    assert hass.states.get(sensor).state == "Office"


async def test_state_change_on_other_page_refreshes_cache(hass: HomeAssistant, fake_panel: FakePanel) -> None:
    await _caching_panel(hass, fake_panel)
    fake_panel.set_page_calls.clear()
    hass.states.async_set("sensor.temp", "21")  # page 2, not shown
    hass.states.async_set("light.garage", "off", {"supported_color_modes": ["brightness"]})  # page 0, shown
    await hass.async_block_till_done()
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=1))
    await hass.async_block_till_done()
    sent = _payloads(fake_panel)
    assert [(p["index"], p["show"]) for p in sent] == [(2, False), (0, True)]
    assert sent[0]["rows"][0]["value"] == "21"


async def test_ha_initiated_change_shows_page(hass: HomeAssistant, fake_panel: FakePanel) -> None:
    await _caching_panel(hass, fake_panel)
    fake_panel.set_page_calls.clear()
    entry = hass.config_entries.async_entries("esp_panel")[0]
    await hass.services.async_call("esp_panel", "goto_page", {"panel": entry.entry_id, "index": 2}, blocking=True)
    assert [(p["index"], p["show"]) for p in _payloads(fake_panel)] == [(2, True)]


async def test_reconnect_adopts_device_page(hass: HomeAssistant, fake_panel: FakePanel) -> None:
    await _caching_panel(hass, fake_panel)
    fake_panel.set_page_calls.clear()
    # Device paged locally while HA was away, then reconnects showing page 2.
    await _event(hass, type="ready", cache="12", index="2")
    assert _payloads(fake_panel)[-1]["index"] == 2
    assert _payloads(fake_panel)[-1]["show"] is True


async def test_old_firmware_ready_disables_caching(hass: HomeAssistant, fake_panel: FakePanel) -> None:
    await _caching_panel(hass, fake_panel)
    fake_panel.set_page_calls.clear()
    await _event(hass, type="ready")  # no cache field
    sent = _payloads(fake_panel)
    assert len(sent) == 1 and "cache" not in sent[0]
    # A page event from a confused device makes HA take over again.
    await _event(hass, type="page", index="1")
    assert _payloads(fake_panel)[-1]["title"] == "Office"


async def test_cache_size_survives_reload(hass: HomeAssistant, fake_panel: FakePanel) -> None:
    entry = await _caching_panel(hass, fake_panel)
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=5))
    await hass.async_block_till_done()
    fake_panel.set_page_calls.clear()
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert len(_payloads(fake_panel)) == 3

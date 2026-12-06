"""Menu sensor/select entities and esp_panel.* services."""

from __future__ import annotations

import json

import pytest
from pytest_homeassistant_custom_component.common import async_mock_service

from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import device_registry as dr, entity_registry as er

from custom_components.esp_panel.const import DOMAIN, EVENT_PANEL
from custom_components.esp_panel.select import unique_labels

from .conftest import NODE, FakePanel, setup_panel

OPTIONS = {
    "pages": [
        {"title": "Garage", "rows": []},
        {"title": "Office", "rows": []},
        {"title": "Garage", "rows": []},
    ]
}


def _ids(hass: HomeAssistant, entry) -> dict[str, str]:
    return {
        e.translation_key: e.entity_id
        for e in er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id)
    }


def _last_title(panel: FakePanel) -> str:
    return json.loads(panel.set_page_calls[-1].data["payload"])["title"]


def test_unique_labels() -> None:
    assert unique_labels(["A", "B", "A", "A"]) == ["A", "B", "A (2)", "A (3)"]


async def test_entities_follow_menu(hass: HomeAssistant, fake_panel: FakePanel) -> None:
    entry = await setup_panel(hass, fake_panel, OPTIONS)
    ids = _ids(hass, entry)
    assert set(ids) == {"page", "page_select"}

    sensor = hass.states.get(ids["page"])
    assert sensor.state == "Home"
    assert sensor.attributes["index"] == 0
    assert sensor.attributes["count"] == 4
    assert sensor.attributes["pages"] == ["Home", "Garage", "Office", "Garage"]
    select = hass.states.get(ids["page_select"])
    assert select.attributes["options"] == ["Home", "Garage", "Office", "Garage (2)"]

    # The device opened the third top-level menu (screen 3) by itself.
    hass.bus.async_fire(EVENT_PANEL, {"v": "2", "panel": NODE, "type": "page", "index": "3"})
    await hass.async_block_till_done()
    assert hass.states.get(ids["page"]).attributes["index"] == 3
    assert hass.states.get(ids["page_select"]).state == "Garage (2)"

    await hass.services.async_call(
        "select", "select_option", {"entity_id": ids["page_select"], "option": "Office"}, blocking=True
    )
    assert hass.states.get(ids["page"]).state == "Office"
    assert _last_title(fake_panel) == "Office"


async def test_device_linked_to_esphome(hass: HomeAssistant, fake_panel: FakePanel) -> None:
    entry = await setup_panel(hass, fake_panel, OPTIONS)
    (device,) = dr.async_entries_for_config_entry(dr.async_get(hass), entry.entry_id)
    assert (DOMAIN, entry.entry_id) in device.identifiers
    assert device.via_device_id == fake_panel.device_id
    assert device.name == "M5 Panel"


async def test_goto_page_and_refresh(hass: HomeAssistant, fake_panel: FakePanel) -> None:
    entry = await setup_panel(hass, fake_panel, OPTIONS)
    await hass.services.async_call(DOMAIN, "goto_page", {"panel": entry.entry_id, "title": "office"}, blocking=True)
    assert _last_title(fake_panel) == "Office"
    await hass.services.async_call(DOMAIN, "goto_page", {"panel": entry.entry_id, "index": 3}, blocking=True)
    last = json.loads(fake_panel.set_page_calls[-1].data["payload"])
    assert (last["id"], last["show"]) == (3, True)

    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(DOMAIN, "goto_page", {"panel": entry.entry_id, "index": 4}, blocking=True)
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(DOMAIN, "goto_page", {"panel": entry.entry_id, "title": "Nope"}, blocking=True)
    with pytest.raises(Exception):  # neither index nor title
        await hass.services.async_call(DOMAIN, "goto_page", {"panel": entry.entry_id}, blocking=True)
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(DOMAIN, "refresh", {"panel": "not-an-entry"}, blocking=True)

    count = len(fake_panel.set_page_calls)
    await hass.services.async_call(DOMAIN, "refresh", {"panel": entry.entry_id}, blocking=True)
    assert len(fake_panel.set_page_calls) == count + 1


async def test_show_message(hass: HomeAssistant, fake_panel: FakePanel) -> None:
    entry = await setup_panel(hass, fake_panel, OPTIONS)
    with pytest.raises(HomeAssistantError):  # firmware action missing
        await hass.services.async_call(
            DOMAIN, "show_message", {"panel": entry.entry_id, "title": "Hi"}, blocking=True
        )
    calls = async_mock_service(hass, "esphome", "m5_panel_show_message")
    await hass.services.async_call(
        DOMAIN, "show_message",
        {"panel": entry.entry_id, "title": "Doorbell", "body": "Front door", "seconds": 8},
        blocking=True,
    )
    assert calls[0].data == {"title": "Doorbell", "body": "Front door", "seconds": 8}


async def test_unload(hass: HomeAssistant, fake_panel: FakePanel) -> None:
    entry = await setup_panel(hass, fake_panel, OPTIONS)
    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(DOMAIN, "refresh", {"panel": entry.entry_id}, blocking=True)

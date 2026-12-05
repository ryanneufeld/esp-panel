"""Config and options flow tests."""

from __future__ import annotations

from homeassistant import config_entries
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType

from custom_components.esp_panel.const import DOMAIN

from .conftest import FakePanel, setup_panel


async def _start(hass: HomeAssistant, panel: FakePanel):
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    assert result["type"] is FlowResultType.FORM
    return await hass.config_entries.flow.async_configure(
        result["flow_id"], {"device_id": panel.device_id}
    )


async def test_happy_path(hass: HomeAssistant, fake_panel: FakePanel) -> None:
    result = await _start(hass, fake_panel)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "M5 Panel"
    assert result["data"] == {
        "device_id": fake_panel.device_id,
        "node_name": "m5-panel",
        "source": "manual",
    }
    assert result["result"].unique_id == fake_panel.device_id


async def test_missing_firmware_then_retry(hass: HomeAssistant, fake_panel: FakePanel) -> None:
    hass.services.async_remove("esphome", "m5_panel_set_page")
    result = await _start(hass, fake_panel)
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "no_set_page"}
    assert result["description_placeholders"]["service"] == "esphome.m5_panel_set_page"

    hass.services.async_register("esphome", "m5_panel_set_page", lambda call: None)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["type"] is FlowResultType.CREATE_ENTRY


async def test_actions_not_allowed_then_retry(hass: HomeAssistant, fake_panel: FakePanel) -> None:
    hass.config_entries.async_update_entry(
        fake_panel.esphome_entry, options={"allow_service_calls": False}
    )
    result = await _start(hass, fake_panel)
    assert result["errors"] == {"base": "actions_not_allowed"}

    hass.config_entries.async_update_entry(
        fake_panel.esphome_entry, options={"allow_service_calls": True}
    )
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["type"] is FlowResultType.CREATE_ENTRY


async def test_duplicate_aborts(hass: HomeAssistant, fake_panel: FakePanel) -> None:
    await setup_panel(hass, fake_panel)
    result = await _start(hass, fake_panel)
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


async def test_options_simple_pages(hass: HomeAssistant, fake_panel: FakePanel) -> None:
    entry = await setup_panel(hass, fake_panel)
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["type"] is FlowResultType.FORM

    too_many = [f"light.l{i}" for i in range(7)]
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {"page_1_entities": too_many, "brightness_step": 10, "repeat": True},
    )
    assert result["errors"] == {"page_1_entities": "too_many_rows"}

    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            "page_1_title": "Garage",
            "page_1_entities": ["light.garage", "cover.door"],
            "page_3_entities": ["sensor.temp"],
            "brightness_step": 20,
            "repeat": False,
        },
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert entry.options == {
        "pages": [
            {"title": "Garage", "rows": [{"entity": "light.garage"}, {"entity": "cover.door"}]},
            {"title": "Page 2", "rows": [{"entity": "sensor.temp"}]},
        ],
        "brightness_step": 20,
        "repeat": False,
    }

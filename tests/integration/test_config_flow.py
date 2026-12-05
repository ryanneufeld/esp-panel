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


async def _manual(hass: HomeAssistant, result):
    assert result["type"] is FlowResultType.MENU
    assert result["menu_options"] == ["manual", "dashboard"]
    return await hass.config_entries.flow.async_configure(
        result["flow_id"], {"next_step_id": "manual"}
    )


async def test_happy_path(hass: HomeAssistant, fake_panel: FakePanel) -> None:
    result = await _manual(hass, await _start(hass, fake_panel))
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
    result = await _manual(hass, result)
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
    result = await _manual(hass, result)
    assert result["type"] is FlowResultType.CREATE_ENTRY


async def test_duplicate_aborts(hass: HomeAssistant, fake_panel: FakePanel) -> None:
    await setup_panel(hass, fake_panel)
    result = await _start(hass, fake_panel)
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"

"""Fixtures: a fake ESPHome device that runs the ESP Panel package."""

from __future__ import annotations

from dataclasses import dataclass

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_mock_service

from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.helpers import device_registry as dr

from custom_components.esp_panel.const import (
    CONF_DEVICE_ID,
    CONF_NODE_NAME,
    CONF_SOURCE,
    DOMAIN,
    SOURCE_MANUAL,
)

NODE = "m5-panel"


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    """Load custom_components/ in every test."""


@dataclass
class FakePanel:
    esphome_entry: MockConfigEntry
    device_id: str
    set_page_calls: list[ServiceCall]


@pytest.fixture
async def fake_panel(hass: HomeAssistant) -> FakePanel:
    """An ESPHome config entry + device + set_page action, without loading ESPHome."""
    # Pretend ESPHome is loaded so our manifest dependency is satisfied.
    hass.config.components.add("esphome")
    entry = MockConfigEntry(
        domain="esphome",
        title="M5 Panel",
        data={"device_name": NODE, "host": "192.0.2.10", "port": 6053},
        options={"allow_service_calls": True},
        unique_id="aa:bb:cc:dd:ee:ff",
    )
    entry.add_to_hass(hass)
    device = dr.async_get(hass).async_get_or_create(
        config_entry_id=entry.entry_id,
        connections={(dr.CONNECTION_NETWORK_MAC, "aa:bb:cc:dd:ee:ff")},
        name="M5 Panel",
    )
    calls = async_mock_service(hass, "esphome", "m5_panel_set_page")
    return FakePanel(entry, device.id, calls)


async def setup_panel(
    hass: HomeAssistant, panel: FakePanel, options: dict | None = None
) -> MockConfigEntry:
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="M5 Panel",
        data={
            CONF_DEVICE_ID: panel.device_id,
            CONF_NODE_NAME: NODE,
            CONF_SOURCE: SOURCE_MANUAL,
        },
        options=options or {},
        unique_id=panel.device_id,
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry

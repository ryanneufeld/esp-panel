"""Dashboard source: mapping rules (pure) and the live Lovelace loader."""

from __future__ import annotations

import json
import logging
from pathlib import Path

import pytest

from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import issue_registry as ir
from homeassistant.setup import async_setup_component

from custom_components.esp_panel.const import DOMAIN
from custom_components.esp_panel.sources.dashboard import (
    DashboardError,
    async_list_dashboards,
    async_load_dashboard,
    pages_from_dashboard,
)

from .conftest import NODE, FakePanel, setup_panel

FIXTURE = json.loads((Path(__file__).parent.parent / "fixtures/dashboard.json").read_text())


# ---------------------------------------------------------------- mapping


def test_views_become_pages_skipping_hidden() -> None:
    pages = pages_from_dashboard(FIXTURE)
    assert [p.title for p in pages] == ["Garage", "Living room", "Living room 2", "empty"]


def test_masonry_view_rows_and_targets() -> None:
    garage = pages_from_dashboard(FIXTURE)[0]
    assert [(r.entity_id, r.label, r.icon) for r in garage.rows] == [
        ("light.garage", None, None),
        ("cover.garage_door", "Door", "door"),
        ("switch.heater", None, None),
        ("sensor.not_toggleable", None, None),
    ]
    assert garage.ok_target == "switch.heater"  # first tile/button
    assert garage.hold_target == "light.garage"  # first light
    assert garage.notice is None


def test_sections_view_stacks_tap_action_and_overflow() -> None:
    living, living2 = pages_from_dashboard(FIXTURE, name="test")[1:3]
    assert [r.entity_id for r in living.rows] == [
        "sensor.temp",
        "light.lamp",
        "fan.ceiling",
        "lock.front",
        "binary_sensor.window",
        "light.ceiling",
    ]
    assert living.rows[0].label == "Temp"
    # sensor.temp tile is not toggleable; the lamp tile's tap_action entity is.
    assert living.ok_target == "switch.lamp_plug"
    assert living.hold_target == "light.lamp"
    # Overflow continues on a second page with its own targets.
    assert [r.entity_id for r in living2.rows] == ["sensor.hum", "sensor.extra"]
    assert (living2.ok_target, living2.hold_target) == (None, None)


def test_overflow_is_capped(caplog: pytest.LogCaptureFixture) -> None:
    view = {"title": "Big", "cards": [{"type": "entities", "entities": [f"light.l{i}" for i in range(40)]}]}
    with caplog.at_level(logging.WARNING):
        pages = pages_from_dashboard({"views": [view]}, name="test")
    assert [p.title for p in pages] == ["Big", "Big 2", "Big 3", "Big 4", "Big 5"]
    assert pages[4].hold_target == "light.l24"
    assert "has 40 rows" in caplog.text


def test_debug_notice_counts_ignored_cards() -> None:
    pages = pages_from_dashboard(FIXTURE, debug=True)
    assert pages[0].notice == "1 cards ignored"  # markdown
    assert pages[1].notice == "1 cards ignored"  # map; heading not counted
    assert pages[3].notice == "1 cards ignored"
    assert pages[3].rows == ()


def test_garbage_is_tolerated() -> None:
    assert pages_from_dashboard({}) == []
    assert pages_from_dashboard({"views": [None, "x", {"cards": [None, {"type": "entities", "entities": [3, {"entity": 5}]}]}]})[0].rows == ()


# ---------------------------------------------------------------- live Lovelace


@pytest.fixture
async def lovelace(hass: HomeAssistant):
    assert await async_setup_component(hass, "lovelace", {})
    from homeassistant.components.lovelace.const import LOVELACE_DATA

    return hass.data[LOVELACE_DATA].dashboards[None]


async def test_loader_against_current_ha(hass: HomeAssistant, lovelace) -> None:
    """Guards the internal API: fails loudly if Lovelace changes shape."""
    assert async_list_dashboards(hass) == {"lovelace": "Overview"}
    with pytest.raises(DashboardError, match="taken over"):
        await async_load_dashboard(hass, "lovelace")  # auto-generated
    with pytest.raises(DashboardError, match="does not exist"):
        await async_load_dashboard(hass, "nope")
    await lovelace.async_save(FIXTURE)
    config = await async_load_dashboard(hass, "lovelace")
    assert config["views"][0]["title"] == "Garage"


def _titles(panel: FakePanel) -> list[str]:
    return [json.loads(c.data["payload"])["title"] for c in panel.set_page_calls]


async def test_panel_follows_dashboard_edits(
    hass: HomeAssistant, fake_panel: FakePanel, lovelace
) -> None:
    await lovelace.async_save(FIXTURE)
    await setup_panel(hass, fake_panel, {"source": "dashboard", "dashboard": "lovelace"})
    last = json.loads(fake_panel.set_page_calls[-1].data["payload"])
    assert (last["title"], last["count"]) == ("Garage", 4)

    edited = json.loads(json.dumps(FIXTURE))
    edited["views"][0]["title"] = "Workshop"
    await lovelace.async_save(edited)
    await hass.async_block_till_done()
    assert _titles(fake_panel)[-1] == "Workshop"

    # Buttons work on dashboard pages.
    hass.bus.async_fire("esphome.esp_panel", {"v": "1", "panel": NODE, "button": "C", "action": "click"})
    await hass.async_block_till_done()
    assert _titles(fake_panel)[-1] == "Living room"


async def test_broken_dashboard_raises_repair_issue(
    hass: HomeAssistant, fake_panel: FakePanel, lovelace
) -> None:
    entry = await setup_panel(hass, fake_panel, {"source": "dashboard", "dashboard": "gone"})
    last = json.loads(fake_panel.set_page_calls[-1].data["payload"])
    assert last["notice"] == "Dashboard unavailable"
    issue = ir.async_get(hass).async_get_issue(DOMAIN, f"dashboard_{entry.entry_id}")
    assert issue is not None and issue.translation_key == "dashboard_failed"

    await lovelace.async_save(FIXTURE)
    hass.config_entries.async_update_entry(entry, options={"source": "dashboard", "dashboard": "lovelace"})
    await hass.async_block_till_done()
    assert ir.async_get(hass).async_get_issue(DOMAIN, f"dashboard_{entry.entry_id}") is None
    assert _titles(fake_panel)[-1] == "Garage"


async def test_config_flow_dashboard_source(
    hass: HomeAssistant, fake_panel: FakePanel, lovelace
) -> None:
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"device_id": fake_panel.device_id})
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"next_step_id": "dashboard"})
    assert result["type"] is FlowResultType.FORM
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"dashboard": "lovelace"})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"]["source"] == "dashboard"
    assert result["data"]["dashboard"] == "lovelace"


async def test_options_switch_to_dashboard(
    hass: HomeAssistant, fake_panel: FakePanel, lovelace
) -> None:
    await lovelace.async_save(FIXTURE)
    entry = await setup_panel(hass, fake_panel, {"pages": [{"title": "Mine", "rows": []}]})
    flow = await hass.config_entries.options.async_init(entry.entry_id)
    flow = await hass.config_entries.options.async_configure(flow["flow_id"], {"next_step_id": "source"})
    flow = await hass.config_entries.options.async_configure(flow["flow_id"], {"source": "dashboard"})
    assert flow["errors"] == {"dashboard": "dashboard_required"}
    flow = await hass.config_entries.options.async_configure(
        flow["flow_id"], {"source": "dashboard", "dashboard": "lovelace"}
    )
    assert flow["step_id"] == "init_dashboard"
    assert "1. Garage (4 rows)" in flow["description_placeholders"]["pages"]
    flow = await hass.config_entries.options.async_configure(flow["flow_id"], {"next_step_id": "save"})
    await hass.async_block_till_done()
    assert entry.options["pages"] == [{"title": "Mine", "rows": []}]  # manual pages kept
    assert _titles(fake_panel)[-1] == "Garage"

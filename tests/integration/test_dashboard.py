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
    menu_from_dashboard,
)

from .conftest import NODE, FakePanel, setup_panel

FIXTURE = json.loads((Path(__file__).parent.parent / "fixtures/dashboard.json").read_text())


# ---------------------------------------------------------------- mapping


def test_views_become_menus_skipping_hidden() -> None:
    root = menu_from_dashboard(FIXTURE)
    assert root.title == "Panels"  # dashboard title
    assert root.tiles == ()
    assert [m.title for m in root.menus] == ["Garage", "Living room", "empty"]


def test_masonry_view_tiles() -> None:
    garage = menu_from_dashboard(FIXTURE).menus[0]
    assert [(t.entity_id, t.label, t.icon) for t in garage.tiles] == [
        ("light.garage", None, None),
        ("cover.garage_door", "Door", "mdi:garage-variant"),
        ("switch.heater", None, None),
        ("sensor.not_toggleable", None, None),
    ]
    assert garage.notice is None


def test_sections_view_and_stacks() -> None:
    living = menu_from_dashboard(FIXTURE, name="test").menus[1]
    assert [t.entity_id for t in living.tiles] == [
        "sensor.temp",
        "light.lamp",
        "fan.ceiling",
        "lock.front",
        "binary_sensor.window",
        "light.ceiling",
        "sensor.hum",
        "sensor.extra",
    ]
    assert living.tiles[0].label == "Temp"


def test_single_view_is_the_root_and_view_icons() -> None:
    view = {"title": "Only", "icon": "mdi:sofa-outline", "cards": [{"type": "tile", "entity": "light.x"}]}
    root = menu_from_dashboard({"views": [view]})
    assert (root.title, root.icon, len(root.tiles)) == ("Only", "mdi:sofa-outline", 1)


def test_overflow_is_capped(caplog: pytest.LogCaptureFixture) -> None:
    view = {"title": "Big", "cards": [{"type": "entities", "entities": [f"light.l{i}" for i in range(60)]}]}
    with caplog.at_level(logging.WARNING):
        root = menu_from_dashboard({"views": [view]}, name="test")
    assert len(root.tiles) == 48
    assert "has 60 tiles" in caplog.text


def test_debug_notice_counts_ignored_cards() -> None:
    menus = menu_from_dashboard(FIXTURE, debug=True).menus
    assert menus[0].notice == "1 cards ignored"  # markdown
    assert menus[1].notice == "1 cards ignored"  # map; heading not counted
    assert menus[2].notice == "1 cards ignored"
    assert menus[2].tiles == ()


def test_garbage_is_tolerated() -> None:
    assert menu_from_dashboard({}) is None
    root = menu_from_dashboard({"views": [None, "x", {"cards": [None, {"type": "entities", "entities": [3, {"entity": 5}]}]}]})
    assert root.tiles == ()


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
    assert (last["title"], last["count"]) == ("Panels", 5)  # root, Garage, Living room x2, empty
    assert [t["label"] for t in last["tiles"]] == ["Garage", "Living room", "empty"]

    # The device opens Garage, then the dashboard is edited: the panel stays there.
    hass.bus.async_fire("esphome.esp_panel", {"v": "2", "panel": NODE, "type": "page", "index": "1"})
    await hass.async_block_till_done()
    edited = json.loads(json.dumps(FIXTURE))
    edited["views"][0]["title"] = "Workshop"
    await lovelace.async_save(edited)
    await hass.async_block_till_done()
    assert _titles(fake_panel)[-1] == "Workshop"


async def test_broken_dashboard_raises_repair_issue(
    hass: HomeAssistant, fake_panel: FakePanel, lovelace
) -> None:
    entry = await setup_panel(hass, fake_panel, {"source": "dashboard", "dashboard": "gone"})
    last = json.loads(fake_panel.set_page_calls[-1].data["payload"])
    assert last["tiles"][0]["label"] == "Dashboard unavailable"
    issue = ir.async_get(hass).async_get_issue(DOMAIN, f"dashboard_{entry.entry_id}")
    assert issue is not None and issue.translation_key == "dashboard_failed"

    await lovelace.async_save(FIXTURE)
    hass.config_entries.async_update_entry(entry, options={"source": "dashboard", "dashboard": "lovelace"})
    await hass.async_block_till_done()
    assert ir.async_get(hass).async_get_issue(DOMAIN, f"dashboard_{entry.entry_id}") is None
    assert _titles(fake_panel)[-1] == "Panels"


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
    assert "- Garage (4 tiles)" in flow["description_placeholders"]["pages"]
    flow = await hass.config_entries.options.async_configure(flow["flow_id"], {"next_step_id": "save"})
    await hass.async_block_till_done()
    assert [p["title"] for p in entry.options["pages"]] == ["Mine"]  # manual menus kept
    assert _titles(fake_panel)[-1] == "Panels"

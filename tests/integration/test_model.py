"""Menu tree and screen layout (pure)."""

from __future__ import annotations

from custom_components.esp_panel.model import (
    BackItem,
    MenuConfig,
    MenuItem,
    NoticeItem,
    TileConfig,
    build_screens,
)
from custom_components.esp_panel.sources.manual import menu_from_options


def _tiles(prefix: str, n: int) -> tuple[TileConfig, ...]:
    return tuple(TileConfig(f"{prefix}.t{i}") for i in range(n))


def _kinds(items) -> list[str]:
    out = []
    for i in items:
        if isinstance(i, BackItem):
            out.append("back")
        elif isinstance(i, MenuItem):
            out.append(f"go{i.target}")
        elif isinstance(i, NoticeItem):
            out.append("notice")
        else:
            out.append(i.entity_id)
    return out


def test_layout_paging_targets_and_back() -> None:
    root = MenuConfig(
        "Home",
        tiles=_tiles("light", 5),
        menus=(
            MenuConfig("A", tiles=_tiles("switch", 7)),
            MenuConfig("B", menus=(MenuConfig("C", notice="hi"),)),
        ),
    )
    screens = build_screens(root, 6)
    assert [(s.id, s.menu.title, s.page, s.pages, s.prev, s.next, s.up, s.up_focus) for s in screens] == [
        (0, "Home", 0, 2, 1, 1, -1, 0),
        (1, "Home", 1, 2, 0, 0, -1, 0),
        (2, "A", 0, 2, 3, 3, 0, 0),
        (3, "A", 1, 2, 2, 2, 0, 0),
        (4, "B", 0, 1, 4, 4, 0, 1),
        (5, "C", 0, 1, 5, 5, 4, 1),
    ]
    assert _kinds(screens[0].items) == ["go2", "go4", *(f"light.t{i}" for i in range(4))]
    assert _kinds(screens[2].items)[0] == "back"
    assert _kinds(screens[5].items) == ["back", "notice"]
    assert screens[0].entity_ids == {f"light.t{i}" for i in range(4)}


def test_submenu_tile_on_a_later_page_sets_up_focus() -> None:
    root = MenuConfig("Home", menus=tuple(MenuConfig(f"M{i}") for i in range(8)))
    screens = build_screens(root, 6)
    m7 = next(s for s in screens if s.menu.title == "M7")
    assert (m7.up, m7.up_focus) == (1, 1)


def test_empty_root_has_one_screen() -> None:
    screens = build_screens(MenuConfig("Empty"), 9)
    assert len(screens) == 1 and screens[0].items == []


def test_manual_tree_parents_loops_and_legacy_ids() -> None:
    options = {
        "pages": [
            {"title": "Legacy"},  # 1.x page without id -> "p0"
            {"id": "a", "title": "A", "parent": "p0", "icon": "mdi:sofa", "rows": [{"entity": "light.x", "label": "X", "icon": "hass:x"}]},
            {"id": "b", "title": "B", "parent": "c"},
            {"id": "c", "title": "C", "parent": "b"},  # loop b <-> c
            {"id": "d", "title": "D", "parent": "missing"},
        ]
    }
    root = menu_from_options(options)
    assert root.title == "Home"
    assert [m.title for m in root.menus] == ["Legacy", "B", "D"]
    legacy = root.menus[0]
    assert legacy.menus[0].title == "A"
    assert legacy.menus[0].icon == "mdi:sofa"
    assert legacy.menus[0].tiles == (TileConfig("light.x", "X"),)
    assert [m.title for m in root.menus[1].menus] == ["C"]


def test_single_top_level_menu_is_the_root() -> None:
    root = menu_from_options({"pages": [{"id": "h", "title": "Garage"}, {"id": "s", "title": "Sub", "parent": "h"}]})
    assert root.title == "Garage"
    assert [m.title for m in root.menus] == ["Sub"]

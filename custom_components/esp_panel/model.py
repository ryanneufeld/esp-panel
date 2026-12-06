"""Menu model shared by all page sources, and its layout into device screens.

A panel shows a tree of menus. A menu holds submenus (shown first, as tiles
that open them) and entity tiles. The device shows `per_screen` tiles at a
time, so each menu is split into one or more screens; submenus also get a Back
tile in front. Screens are numbered depth-first from the root, which is
screen 0.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass, field
import math


@dataclass(frozen=True)
class TileConfig:
    """One entity tile plus optional display overrides."""

    entity_id: str
    label: str | None = None
    icon: str | None = None


@dataclass(frozen=True)
class MenuConfig:
    """One menu: submenus first, then entity tiles."""

    title: str
    tiles: tuple[TileConfig, ...] = ()
    menus: tuple[MenuConfig, ...] = ()
    icon: str | None = None
    # Shown as a muted info tile at the end (placeholders, debug output)
    notice: str | None = None

    def walk(self) -> Iterator[MenuConfig]:
        """This menu and all submenus, depth-first."""
        yield self
        for menu in self.menus:
            yield from menu.walk()

    @property
    def entity_ids(self) -> tuple[str, ...]:
        return tuple(t.entity_id for t in self.tiles)

    def all_entity_ids(self) -> set[str]:
        return {e for menu in self.walk() for e in menu.entity_ids}


@dataclass(frozen=True)
class BackItem:
    """The Back tile at the start of every submenu."""


@dataclass(frozen=True)
class MenuItem:
    """A tile that opens a submenu."""

    menu: MenuConfig
    target: int  # first screen of the submenu


@dataclass(frozen=True)
class NoticeItem:
    text: str


Item = TileConfig | MenuItem | BackItem | NoticeItem


@dataclass
class Screen:
    """One screen as the device shows it."""

    id: int
    menu: MenuConfig
    menu_index: int  # position in root.walk()
    page: int
    pages: int
    prev: int
    next: int
    up: int  # -1 for the root
    up_focus: int
    items: list[Item] = field(default_factory=list)

    @property
    def entity_ids(self) -> set[str]:
        return {i.entity_id for i in self.items if isinstance(i, TileConfig)}


def build_screens(root: MenuConfig, per_screen: int) -> list[Screen]:
    """Lay the menu tree out as screens of at most `per_screen` tiles."""
    per_screen = max(1, per_screen)
    menus = list(root.walk())
    items: list[list[Item]] = []
    for depth_menu in menus:
        own: list[Item] = [] if depth_menu is root else [BackItem()]
        own += [MenuItem(m, -1) for m in depth_menu.menus]
        own += list(depth_menu.tiles)
        if depth_menu.notice:
            own.append(NoticeItem(depth_menu.notice))
        items.append(own)

    first: list[int] = []
    total = 0
    for own in items:
        first.append(total)
        total += max(1, math.ceil(len(own) / per_screen))
    index_of = {id(m): i for i, m in enumerate(menus)}

    # Resolve submenu targets and remember where each submenu's tile sits.
    up: dict[int, tuple[int, int]] = {}
    for mi, own in enumerate(items):
        for pos, item in enumerate(own):
            if isinstance(item, MenuItem):
                sub = index_of[id(item.menu)]
                own[pos] = MenuItem(item.menu, first[sub])
                up[sub] = (first[mi] + pos // per_screen, pos % per_screen)

    screens: list[Screen] = []
    for mi, own in enumerate(items):
        pages = max(1, math.ceil(len(own) / per_screen))
        parent, parent_focus = up.get(mi, (-1, 0))
        for page in range(pages):
            sid = first[mi] + page
            screens.append(
                Screen(
                    id=sid,
                    menu=menus[mi],
                    menu_index=mi,
                    page=page,
                    pages=pages,
                    prev=first[mi] + (page - 1) % pages,
                    next=first[mi] + (page + 1) % pages,
                    up=parent,
                    up_focus=parent_focus,
                    items=own[page * per_screen : (page + 1) * per_screen],
                )
            )
    return screens

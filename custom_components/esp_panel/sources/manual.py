"""Menus stored in the config entry's options.

Each stored page is a menu: `{id, title, icon?, parent?, rows: [{entity, label?, icon?}]}`.
`parent` is another page's `id`; pages without one (or with an unknown parent,
or in a parent loop) are top-level. One top-level menu becomes the root; more
than one are shown as tiles on a "Home" root.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from ..const import (
    CONF_ENTITY,
    CONF_ICON,
    CONF_LABEL,
    CONF_PAGE_ID,
    CONF_PAGES,
    CONF_PARENT,
    CONF_ROWS,
    CONF_TITLE,
    ICONS,
    MAX_TILES,
)
from ..model import MenuConfig, TileConfig

ROOT_TITLE = "Home"
PLACEHOLDER = MenuConfig(title="ESP Panel", notice="Add menus in the integration options")


def valid_icon(icon: object) -> str | None:
    """`mdi:…` (2.1+) or a built-in name (2.0)."""
    if isinstance(icon, str) and (icon.startswith("mdi:") or icon in ICONS):
        return icon
    return None


def page_id(raw: Mapping[str, Any], index: int) -> str:
    """Stable id of a stored page. Pages saved before 2.0 have none."""
    return str(raw.get(CONF_PAGE_ID) or f"p{index}")


def parents(pages: list[Mapping[str, Any]]) -> dict[str, str | None]:
    """Page id -> parent id. Unknown parents become top-level; a parent loop is
    broken at its first page in list order."""
    ids = [page_id(p, i) for i, p in enumerate(pages)]
    order = {pid: i for i, pid in enumerate(ids)}
    result: dict[str, str | None] = {}
    for pid, page in zip(ids, pages, strict=True):
        parent = page.get(CONF_PARENT) or None
        result[pid] = parent if parent in order and parent != pid else None
    for pid in ids:
        path: list[str] = []
        node: str | None = pid
        while node is not None and node not in path:
            path.append(node)
            node = result[node]
        if node is not None:
            loop = path[path.index(node) :]
            result[min(loop, key=order.__getitem__)] = None
    return result


def menu_from_options(options: Mapping[str, Any]) -> MenuConfig:
    """Build the menu tree from `entry.options`."""
    pages: list[Mapping[str, Any]] = list(options.get(CONF_PAGES) or [])
    if not pages:
        return PLACEHOLDER
    ids = [page_id(p, i) for i, p in enumerate(pages)]
    parent_of = parents(pages)
    by_id = dict(zip(ids, pages, strict=True))

    def build(pid: str) -> MenuConfig:
        raw = by_id[pid]
        tiles = tuple(
            TileConfig(
                entity_id=r[CONF_ENTITY],
                label=r.get(CONF_LABEL) or None,
                icon=valid_icon(r.get(CONF_ICON)),
            )
            for r in (raw.get(CONF_ROWS) or [])[:MAX_TILES]
            if r.get(CONF_ENTITY)
        )
        icon = valid_icon(raw.get(CONF_ICON))
        return MenuConfig(
            title=raw.get(CONF_TITLE) or "Untitled",
            tiles=tiles,
            menus=tuple(build(c) for c in ids if parent_of[c] == pid),
            icon=icon,
        )

    top = [build(pid) for pid in ids if parent_of[pid] is None]
    if len(top) == 1:
        return top[0]
    return MenuConfig(title=ROOT_TITLE, menus=tuple(top))

"""Pages stored in the config entry's options."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from ..const import (
    CONF_ENTITY,
    CONF_HOLD_TARGET,
    CONF_ICON,
    CONF_LABEL,
    CONF_OK_TARGET,
    CONF_PAGES,
    CONF_ROWS,
    CONF_TITLE,
    MAX_ROWS,
)
from ..model import PageConfig, RowConfig

PLACEHOLDER_PAGE = PageConfig(
    title="ESP Panel",
    notice="Add pages in the integration options",
)


def pages_from_options(options: Mapping[str, Any]) -> list[PageConfig]:
    """Build pages from `entry.options`. Never returns an empty list."""
    pages: list[PageConfig] = []
    for raw in options.get(CONF_PAGES) or []:
        rows = tuple(
            RowConfig(
                entity_id=r[CONF_ENTITY],
                label=r.get(CONF_LABEL) or None,
                icon=r.get(CONF_ICON) or None,
            )
            for r in (raw.get(CONF_ROWS) or [])[:MAX_ROWS]
            if r.get(CONF_ENTITY)
        )
        pages.append(
            PageConfig(
                title=raw.get(CONF_TITLE) or f"Page {len(pages) + 1}",
                rows=rows,
                ok_target=raw.get(CONF_OK_TARGET) or None,
                hold_target=raw.get(CONF_HOLD_TARGET) or None,
            )
        )
    return pages or [PLACEHOLDER_PAGE]

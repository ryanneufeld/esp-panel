"""Pages built from a Lovelace dashboard.

Mapping rules (also in the README):

- Each view, in order, becomes a page titled with the view title.
- Views with `visible: false` (or an empty list) or a path starting with `_` are skipped.
- `sections` views: cards are walked through `sections[].cards[]` in order.
- Stack and grid cards are walked into.
- Entities card rows (string or `{entity, name, icon}`), Tile cards and Button
  cards with an `entity` give one row each. Other cards are ignored.
- More than 6 rows: the view continues on extra pages ("Home", "Home 2", ...),
  up to 5 pages per view. Rows beyond that are dropped with a warning.
- B toggles the entity of the first Tile or Button card (its `tap_action`
  entity if set) when it is toggleable and on that page, else the first
  toggleable row of the page.
- Holding A/C dims the first light on the page.

Loading uses the Lovelace integration's internal dashboard objects. That is not
a public API, so all access is isolated in `async_load_dashboard` and
`async_list_dashboards`, and any surprise becomes a `DashboardError`.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass, field
import logging
from typing import Any

from homeassistant.core import HomeAssistant

from ..const import MAX_ROWS, TOGGLEABLE_DOMAINS
from ..model import PageConfig, RowConfig

_LOGGER = logging.getLogger(__name__)

# Key used in options for the default dashboard (url_path None in Lovelace).
DEFAULT_DASHBOARD = "lovelace"

MAX_PAGES_PER_VIEW = 5

STACK_CARDS = frozenset({"vertical-stack", "horizontal-stack", "grid"})
ROW_CARDS = frozenset({"tile", "button"})

# MDI icon name fragments -> built-in glyphs.
MDI_GLYPHS = (
    ("lightbulb", "bulb"),
    ("lamp", "bulb"),
    ("ceiling-light", "bulb"),
    ("garage", "door"),
    ("door", "door"),
    ("gate", "door"),
    ("lock", "lock"),
    ("thermometer", "temp"),
    ("thermostat", "temp"),
    ("fan", "fan"),
)


class DashboardError(Exception):
    """The dashboard could not be loaded or understood."""


def dashboard_key(url_path: str | None) -> str:
    return url_path or DEFAULT_DASHBOARD


def _url_path(key: str) -> str | None:
    return None if key == DEFAULT_DASHBOARD else key


# ---------------------------------------------------------------- HA access


def async_list_dashboards(hass: HomeAssistant) -> dict[str, str]:
    """Dashboard key -> title, for a select box."""
    result: dict[str, str] = {}
    try:
        from homeassistant.components.lovelace.const import LOVELACE_DATA  # noqa: PLC0415

        dashboards = hass.data[LOVELACE_DATA].dashboards
        for url_path, dash in dashboards.items():
            key = dashboard_key(url_path)
            title = (dash.config or {}).get("title") if url_path else "Overview"
            mode = getattr(dash, "mode", "storage")
            label = title or key
            result[key] = f"{label} (YAML)" if mode == "yaml" else label
    except Exception:  # noqa: BLE001 - internal API; an empty list is handled by the caller
        _LOGGER.exception("Could not list Lovelace dashboards")
    return result


async def async_load_dashboard(hass: HomeAssistant, key: str) -> dict[str, Any]:
    """Return the raw dashboard config (views etc.)."""
    try:
        from homeassistant.components.lovelace.const import LOVELACE_DATA  # noqa: PLC0415

        dash = hass.data[LOVELACE_DATA].dashboards.get(_url_path(key))
    except Exception as err:
        raise DashboardError(f"Lovelace is not available: {err}") from err
    if dash is None:
        raise DashboardError(f"Dashboard '{key}' does not exist")
    try:
        config = await dash.async_load(False)
    except Exception as err:
        raise DashboardError(
            f"Dashboard '{key}' could not be loaded ({type(err).__name__}). "
            "Auto-generated dashboards must be taken over (Edit dashboard) first."
        ) from err
    if not isinstance(config, dict) or not isinstance(config.get("views", []), list):
        raise DashboardError(f"Dashboard '{key}' has an unexpected structure")
    return config


# ---------------------------------------------------------------- mapping (pure)


@dataclass
class _ViewScan:
    rows: list[RowConfig] = field(default_factory=list)
    ok_target: str | None = None
    ignored: int = 0


def _glyph(icon: Any) -> str | None:
    if not isinstance(icon, str):
        return None
    name = icon.removeprefix("mdi:")
    return next((glyph for frag, glyph in MDI_GLYPHS if frag in name), None)


def _name(value: Any) -> str | None:
    return value if isinstance(value, str) and value else None


def _row(entity: Any, name: Any = None, icon: Any = None) -> RowConfig | None:
    if not isinstance(entity, str) or "." not in entity:
        return None
    return RowConfig(entity_id=entity, label=_name(name), icon=_glyph(icon))


def _view_cards(view: dict[str, Any]) -> Iterator[dict[str, Any]]:
    if view.get("type") == "sections":
        for section in view.get("sections") or []:
            if isinstance(section, dict):
                yield from (c for c in section.get("cards") or [] if isinstance(c, dict))
    yield from (c for c in view.get("cards") or [] if isinstance(c, dict))


def _scan_card(card: dict[str, Any], scan: _ViewScan) -> None:
    card_type = card.get("type")
    if card_type in STACK_CARDS:
        for child in card.get("cards") or []:
            if isinstance(child, dict):
                _scan_card(child, scan)
        return
    if card_type == "entities":
        for item in card.get("entities") or []:
            row = (
                _row(item)
                if isinstance(item, str)
                else _row(item.get("entity"), item.get("name"), item.get("icon"))
                if isinstance(item, dict)
                else None
            )
            if row:
                scan.rows.append(row)
        return
    if card_type in ROW_CARDS and (row := _row(card.get("entity"), card.get("name"), card.get("icon"))):
        scan.rows.append(row)
        if scan.ok_target is None:
            tap = card.get("tap_action") or {}
            target = tap.get("entity") if isinstance(tap, dict) else None
            target = target if isinstance(target, str) else row.entity_id
            if target.split(".", 1)[0] in TOGGLEABLE_DOMAINS:
                scan.ok_target = target
        return
    if card_type != "heading":  # section headings are expected; don't count them
        scan.ignored += 1


def _skip_view(view: dict[str, Any]) -> bool:
    visible = view.get("visible", True)
    if visible is False or visible == []:
        return True
    return str(view.get("path") or "").startswith("_")


def pages_from_dashboard(
    config: dict[str, Any], *, debug: bool = False, name: str = "dashboard"
) -> list[PageConfig]:
    """Map a dashboard config to pages. May return an empty list."""
    pages: list[PageConfig] = []
    for number, view in enumerate(config.get("views") or [], 1):
        if not isinstance(view, dict) or _skip_view(view):
            continue
        scan = _ViewScan()
        for card in _view_cards(view):
            _scan_card(card, scan)
        title = str(view.get("title") or view.get("path") or f"View {number}")
        limit = MAX_ROWS * MAX_PAGES_PER_VIEW
        if len(scan.rows) > limit:
            _LOGGER.warning(
                "View '%s' of %s has %d rows; the panel shows the first %d",
                title, name, len(scan.rows), limit,
            )
        chunks = [
            tuple(scan.rows[i : i + MAX_ROWS]) for i in range(0, min(len(scan.rows), limit), MAX_ROWS)
        ] or [()]
        notice = f"{scan.ignored} cards ignored" if debug and scan.ignored else None
        for part, rows in enumerate(chunks, 1):
            entity_ids = {r.entity_id for r in rows}
            ok = scan.ok_target if scan.ok_target in entity_ids else None
            if ok is None and part == 1 and scan.ok_target:
                ok = scan.ok_target  # tap_action entity not shown as a row
            first_light = next((r.entity_id for r in rows if r.entity_id.startswith("light.")), None)
            pages.append(
                PageConfig(
                    title=title if part == 1 else f"{title} {part}",
                    rows=rows,
                    ok_target=ok,
                    hold_target=first_light,
                    notice=notice,
                )
            )
    return pages

"""Pages built from a Lovelace dashboard.

Mapping rules (also in the README):

- Each view, in order, becomes a menu titled with the view title, shown as a
  tile on the root menu (titled with the dashboard title, else "Home"). A
  dashboard with a single usable view uses that view as the root.
- The view's icon becomes the menu tile's icon when the panel has a match.
- Views with `visible: false` (or an empty list) or a path starting with `_` are skipped.
- `sections` views: cards are walked through `sections[].cards[]` in order.
- Stack and grid cards are walked into.
- Entities card rows (string or `{entity, name, icon}`), Tile cards and Button
  cards with an `entity` give one tile each. Other cards are ignored.
- The device pages through long menus by itself; tiles beyond 48 per view are
  dropped with a warning.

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

from ..const import MAX_TILES
from ..model import MenuConfig, TileConfig

_LOGGER = logging.getLogger(__name__)

# Key used in options for the default dashboard (url_path None in Lovelace).
DEFAULT_DASHBOARD = "lovelace"

STACK_CARDS = frozenset({"vertical-stack", "horizontal-stack", "grid"})
ROW_CARDS = frozenset({"tile", "button"})

# MDI icon name fragments -> built-in glyphs, first match wins.
MDI_GLYPHS = (
    ("lightbulb", "bulb"),
    ("lamp", "bulb"),
    ("ceiling-light", "bulb"),
    ("garage", "garage"),
    ("door", "door"),
    ("gate", "door"),
    ("window", "window"),
    ("lock-open", "unlock"),
    ("lock", "lock"),
    ("thermometer", "temp"),
    ("thermostat", "temp"),
    ("water-percent", "humidity"),
    ("fan", "fan"),
    ("power-plug", "plug"),
    ("power", "power"),
    ("flash", "flash"),
    ("lightning", "flash"),
    ("blinds", "blinds"),
    ("curtains", "blinds"),
    ("speaker", "speaker"),
    ("television", "tv"),
    ("motion", "motion"),
    ("account", "person"),
    ("shield", "alarm"),
    ("robot-vacuum", "vacuum"),
    ("bell", "bell"),
    ("sofa", "sofa"),
    ("bed", "bed"),
    ("silverware", "kitchen"),
    ("fridge", "kitchen"),
    ("stove", "kitchen"),
    ("shower", "bath"),
    ("bathtub", "bath"),
    ("toilet", "bath"),
    ("desk", "office"),
    ("laptop", "office"),
    ("monitor", "office"),
    ("car", "car"),
    ("flower", "garden"),
    ("tree", "garden"),
    ("leaf", "garden"),
    ("cog", "cog"),
    ("home", "home"),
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
    rows: list[TileConfig] = field(default_factory=list)
    ignored: int = 0


def _glyph(icon: Any) -> str | None:
    if not isinstance(icon, str):
        return None
    name = icon.removeprefix("mdi:")
    return next((glyph for frag, glyph in MDI_GLYPHS if frag in name), None)


def _name(value: Any) -> str | None:
    return value if isinstance(value, str) and value else None


def _row(entity: Any, name: Any = None, icon: Any = None) -> TileConfig | None:
    if not isinstance(entity, str) or "." not in entity:
        return None
    return TileConfig(entity_id=entity, label=_name(name), icon=_glyph(icon))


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
        return
    if card_type != "heading":  # section headings are expected; don't count them
        scan.ignored += 1


def _skip_view(view: dict[str, Any]) -> bool:
    visible = view.get("visible", True)
    if visible is False or visible == []:
        return True
    return str(view.get("path") or "").startswith("_")


def menu_from_dashboard(
    config: dict[str, Any], *, debug: bool = False, name: str = "dashboard"
) -> MenuConfig | None:
    """Map a dashboard config to a menu tree. None if no view is usable."""
    views: list[MenuConfig] = []
    for number, view in enumerate(config.get("views") or [], 1):
        if not isinstance(view, dict) or _skip_view(view):
            continue
        scan = _ViewScan()
        for card in _view_cards(view):
            _scan_card(card, scan)
        title = str(view.get("title") or view.get("path") or f"View {number}")
        if len(scan.rows) > MAX_TILES:
            _LOGGER.warning(
                "View '%s' of %s has %d tiles; the panel shows the first %d",
                title, name, len(scan.rows), MAX_TILES,
            )
        views.append(
            MenuConfig(
                title=title,
                tiles=tuple(scan.rows[:MAX_TILES]),
                icon=_glyph(view.get("icon")),
                notice=f"{scan.ignored} cards ignored" if debug and scan.ignored else None,
            )
        )
    if not views:
        return None
    if len(views) == 1:
        return views[0]
    title = config.get("title")
    return MenuConfig(title=title if isinstance(title, str) and title else "Home", menus=tuple(views))

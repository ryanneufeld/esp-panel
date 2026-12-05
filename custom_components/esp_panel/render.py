"""Turn Home Assistant states into protocol v1 rows and page payloads.

Everything here is pure: no `hass`, no I/O. Translations and display precision
are passed in by the caller, so the rules are easy to unit test.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
import json
from typing import Any

from homeassistant.const import ATTR_UNIT_OF_MEASUREMENT, STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import State

from .const import (
    ICONS,
    MAX_LABEL_LEN,
    MAX_PAYLOAD_BYTES,
    MAX_ROWS,
    MAX_TITLE_LEN,
    MAX_VALUE_LEN,
    PROTOCOL_VERSION,
)

# (domain, device_class, state) -> translated state, or None
Translator = Callable[[str, str | None, str], str | None]

NO_VALUE = "—"

WARN_STATES = frozenset({"on", "open", "unlocked", "opening", "home", "detected"})
OK_STATES = frozenset({"off", "closed", "locked", "not_home", "clear"})
# Binary sensor classes where "on" means something is wrong.
ALERT_CLASSES = frozenset({"smoke", "moisture", "problem", "safety", "gas", "carbon_monoxide"})

DOOR_CLASSES = frozenset({"door", "garage_door", "garage", "gate", "opening", "window"})


def truncate(text: str, limit: int) -> str:
    """Clip to `limit` characters, marking the cut with an ellipsis."""
    if len(text) <= limit:
        return text
    return text[: limit - 1] + "…"


def _domain(state: State) -> str:
    return state.entity_id.split(".", 1)[0]


def format_value(
    state: State, translate: Translator | None = None, precision: int | None = None
) -> str:
    """Format the state the way HA would show it."""
    raw = state.state
    if raw in (STATE_UNAVAILABLE, STATE_UNKNOWN):
        return NO_VALUE
    if precision is not None:
        try:
            return f"{float(raw):.{precision}f}"
        except ValueError:
            pass
    if translate is not None:
        translated = translate(_domain(state), state.attributes.get("device_class"), raw)
        if translated:
            return translated
    try:
        float(raw)
    except ValueError:
        return raw.replace("_", " ").title()
    return raw


def state_color(state: State) -> str | None:
    """Semantic colour for a state: ok, warn, alert, muted or None."""
    raw = state.state
    if raw in (STATE_UNAVAILABLE, STATE_UNKNOWN):
        return "muted"
    if (
        _domain(state) == "binary_sensor"
        and raw == "on"
        and state.attributes.get("device_class") in ALERT_CLASSES
    ):
        return "alert"
    if raw in WARN_STATES:
        return "warn"
    if raw in OK_STATES:
        return "ok"
    return None


def state_level(state: State) -> int | None:
    """0-100 level for dimmable lights, fans, covers and media players."""
    domain = _domain(state)
    attrs = state.attributes
    if state.state in (STATE_UNAVAILABLE, STATE_UNKNOWN):
        return None
    value: float | None = None
    if domain == "light":
        modes = attrs.get("supported_color_modes") or []
        if not modes or all(m == "onoff" for m in modes):
            return None
        if state.state != "on":
            return 0
        value = (attrs.get("brightness") or 0) / 255 * 100
    elif domain == "fan" and attrs.get("percentage") is not None:
        value = attrs["percentage"] if state.state == "on" else 0
    elif domain == "cover" and attrs.get("current_position") is not None:
        value = attrs["current_position"]
    elif domain == "media_player" and attrs.get("volume_level") is not None:
        value = attrs["volume_level"] * 100
    if value is None:
        return None
    return max(0, min(100, round(value)))


def state_icon(state: State) -> str | None:
    """Built-in glyph for the entity's domain or device class."""
    domain = _domain(state)
    device_class = state.attributes.get("device_class")
    if domain == "light":
        return "bulb"
    if domain == "fan":
        return "fan"
    if domain == "lock" or (domain == "binary_sensor" and device_class == "lock"):
        return "lock"
    if domain in ("cover", "binary_sensor") and device_class in DOOR_CLASSES:
        return "door"
    if domain in ("climate", "water_heater") or (
        domain == "sensor" and device_class == "temperature"
    ):
        return "temp"
    return None


def render_row(
    state: State | None,
    *,
    entity_id: str = "",
    label: str | None = None,
    icon: str | None = None,
    translate: Translator | None = None,
    precision: int | None = None,
    row_id: str | None = None,
) -> dict[str, Any]:
    """Build one protocol row. A missing state renders as a muted placeholder.

    `row_id` becomes `rows[].id`, which touch boards send back in TOUCH events.
    """
    if state is None:
        row = {
            "label": truncate(label or entity_id, MAX_LABEL_LEN),
            "value": NO_VALUE,
            "color": "muted",
        }
        if row_id:
            row["id"] = row_id
        return row
    name = label or state.attributes.get("friendly_name") or state.entity_id
    row: dict[str, Any] = {
        "label": truncate(name, MAX_LABEL_LEN),
        "value": truncate(format_value(state, translate, precision), MAX_VALUE_LEN),
    }
    unit = state.attributes.get(ATTR_UNIT_OF_MEASUREMENT)
    if unit and row["value"] != NO_VALUE:
        row["unit"] = unit
    if (color := state_color(state)) is not None:
        row["color"] = color
    if (level := state_level(state)) is not None:
        row["level"] = level
    glyph = icon if icon in ICONS else state_icon(state)
    if glyph and glyph != "none":
        row["icon"] = glyph
    if row_id:
        row["id"] = row_id
    return row


def build_payload(
    *,
    title: str,
    index: int,
    count: int,
    rows: Sequence[dict[str, Any]],
    hints: dict[str, str | None] | None = None,
    notice: str | None = None,
    extra: dict[str, Any] | None = None,
) -> str:
    """Serialise a page, dropping rows until it fits the device's payload limit."""
    rows = list(rows[:MAX_ROWS])
    page: dict[str, Any] = {
        "v": PROTOCOL_VERSION,
        "title": truncate(title, MAX_TITLE_LEN),
        "index": index,
        "count": count,
        "rows": rows,
        "hints": hints or {},
        "notice": notice,
        **(extra or {}),
    }
    payload = json.dumps(page, ensure_ascii=False, separators=(",", ":"))
    while len(payload.encode()) > MAX_PAYLOAD_BYTES and page["rows"]:
        page["rows"] = page["rows"][:-1]
        payload = json.dumps(page, ensure_ascii=False, separators=(",", ":"))
    return payload

"""Turn Home Assistant states into protocol v2 tiles and screen payloads.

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
    MAX_TITLE_LEN,
    MAX_VALUE_LEN,
    PROTOCOL_VERSION,
    TOGGLEABLE_DOMAINS,
)

# (domain, device_class, state) -> translated state, or None
Translator = Callable[[str, str | None, str], str | None]

NO_VALUE = "—"

WARN_STATES = frozenset({"on", "open", "unlocked", "opening", "home", "detected"})
OK_STATES = frozenset({"off", "closed", "locked", "not_home", "clear"})
# Binary sensor classes where "on" means something is wrong.
ALERT_CLASSES = frozenset({"smoke", "moisture", "problem", "safety", "gas", "carbon_monoxide"})

DOOR_CLASSES = frozenset({"door", "gate", "opening"})


def truncate(text: str, limit: int) -> str:
    """Clip to `limit` characters, marking the cut with an ellipsis."""
    if len(text) <= limit:
        return text
    return text[: limit - 1] + "…"


def short_name(name: str, prefixes: Sequence[str | None]) -> str:
    """Drop leading device, area or menu names: "Garage Light" in the Garage
    menu becomes "Light". Each prefix is removed once, in order, and only when
    something is left."""
    for prefix in prefixes:
        p = (prefix or "").strip()
        if not p or len(name) <= len(p) or name[: len(p)].casefold() != p.casefold():
            continue
        if name[len(p)].isalnum():  # "Garages" does not start with "Garage"
            continue
        rest = name[len(p) :].lstrip(" -:_·|/")
        if rest:
            name = rest[0].upper() + rest[1:]
    return name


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
    if domain == "lock":
        return "unlock" if state.state in ("unlocked", "open") else "lock"
    if domain == "binary_sensor" and device_class == "lock":
        return "unlock" if state.state == "on" else "lock"
    if device_class in ("garage_door", "garage"):
        return "garage"
    if device_class == "window":
        return "window"
    if domain == "cover" and device_class in ("blind", "shade", "curtain", "shutter", "awning"):
        return "blinds"
    if domain in ("cover", "binary_sensor") and device_class in DOOR_CLASSES:
        return "door"
    if domain == "binary_sensor" and device_class in ("motion", "occupancy", "presence"):
        return "motion"
    if domain in ("climate", "water_heater") or (
        domain == "sensor" and device_class == "temperature"
    ):
        return "temp"
    if domain == "sensor" and device_class == "humidity":
        return "humidity"
    if domain == "sensor" and device_class in ("power", "energy", "current", "voltage"):
        return "flash"
    if domain == "switch" and device_class == "outlet":
        return "plug"
    return DOMAIN_ICONS.get(domain)


DOMAIN_ICONS = {
    "switch": "power",
    "input_boolean": "power",
    "automation": "power",
    "script": "play",
    "scene": "scene",
    "button": "button",
    "input_button": "button",
    "cover": "blinds",
    "media_player": "speaker",
    "person": "person",
    "device_tracker": "person",
    "alarm_control_panel": "alarm",
    "vacuum": "vacuum",
    "siren": "bell",
    "humidifier": "humidity",
}

# domain -> (verb, service domain, service). "toggle" uses homeassistant.toggle.
_ACTIONS = {
    "scene": ("Run", "scene", "turn_on"),
    "script": ("Run", "script", "turn_on"),
    "button": ("Press", "button", "press"),
    "input_button": ("Press", "input_button", "press"),
}


def tile_action(state: State | None) -> tuple[str, str, str] | None:
    """What B does on this tile: (verb, service domain, service), or None.

    Locks only ever get locked from the panel, never unlocked.
    """
    if state is None or state.state == STATE_UNAVAILABLE:
        return None
    domain = _domain(state)
    if domain in _ACTIONS:  # stateless: scenes and buttons are usually "unknown"
        return _ACTIONS[domain]
    if state.state == STATE_UNKNOWN:
        return None
    if domain == "lock":
        return ("Lock", "lock", "lock") if state.state == "unlocked" else None
    if domain in TOGGLEABLE_DOMAINS:
        return ("Toggle", "homeassistant", "toggle")
    return None


def render_tile(
    state: State | None,
    *,
    entity_id: str = "",
    label: str | None = None,
    icon: str | None = None,
    glyph: str | None = None,
    translate: Translator | None = None,
    precision: int | None = None,
    strip: Sequence[str | None] = (),
) -> dict[str, Any]:
    """Build one entity tile. A missing state renders as a muted placeholder.

    Without a `label`, the entity's name is shortened by `strip` (see short_name).

    `id` is the entity id; the device sends it back in `press` events. `act`
    (the B hint) is set when pressing the tile does something.

    `glyph` is the MDI codepoint the device draws. `icon` is a built-in name
    for 2.0 firmware; without one, it is guessed from the domain ("none": no icon).
    """
    if state is None:
        tile: dict[str, Any] = {
            "label": truncate(label or entity_id, MAX_LABEL_LEN),
            "value": NO_VALUE,
            "color": "muted",
        }
        if icon in ICONS and icon != "none":
            tile["icon"] = icon
        if glyph:
            tile["glyph"] = glyph
        if entity_id:
            tile["id"] = entity_id
        return tile
    name = label or short_name(state.attributes.get("friendly_name") or state.entity_id, strip)
    # Scenes and buttons hold a last-used timestamp, not a value worth showing.
    stateless = _domain(state) in ("scene", "button", "input_button")
    tile = {"label": truncate(name, MAX_LABEL_LEN)}
    if not stateless:
        tile["value"] = truncate(format_value(state, translate, precision), MAX_VALUE_LEN)
    unit = state.attributes.get(ATTR_UNIT_OF_MEASUREMENT)
    if unit and tile.get("value", NO_VALUE) != NO_VALUE:
        tile["unit"] = unit
    if not stateless and (color := state_color(state)) is not None:
        tile["color"] = color
    if (level := state_level(state)) is not None:
        tile["level"] = level
    builtin = icon if icon in ICONS else state_icon(state)
    if builtin and builtin != "none":
        tile["icon"] = builtin
    if glyph:
        tile["glyph"] = glyph
    tile["id"] = entity_id or state.entity_id
    if (action := tile_action(state)) is not None:
        tile["act"] = action[0]
    return tile


def build_payload(
    *,
    screen_id: int,
    count: int,
    title: str,
    tiles: Sequence[dict[str, Any]],
    page: int = 0,
    pages: int = 1,
    prev: int | None = None,
    next_: int | None = None,
    up: int = -1,
    up_focus: int = 0,
    extra: dict[str, Any] | None = None,
) -> str:
    """Serialise one screen, dropping tiles until it fits the device's payload limit."""
    screen: dict[str, Any] = {
        "v": PROTOCOL_VERSION,
        "id": screen_id,
        "count": count,
        "title": truncate(title, MAX_TITLE_LEN),
        "page": page,
        "pages": pages,
        "prev": screen_id if prev is None else prev,
        "next": screen_id if next_ is None else next_,
        "up": up,
        "up_focus": up_focus,
        "tiles": list(tiles),
        **(extra or {}),
    }
    payload = json.dumps(screen, ensure_ascii=False, separators=(",", ":"))
    while len(payload.encode()) > MAX_PAYLOAD_BYTES and screen["tiles"]:
        screen["tiles"] = screen["tiles"][:-1]
        payload = json.dumps(screen, ensure_ascii=False, separators=(",", ":"))
    return payload

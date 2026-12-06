"""Unit tests for render.py (pure functions)."""

from __future__ import annotations

import json

from homeassistant.core import State

from custom_components.esp_panel.render import (
    build_payload,
    format_value,
    render_tile,
    short_name,
    state_color,
    state_icon,
    state_level,
    tile_action,
    truncate,
)


def test_truncate() -> None:
    assert truncate("short", 10) == "short"
    assert truncate("Kitchen ceiling light", 14) == "Kitchen ceili…"
    assert len(truncate("x" * 30, 14)) == 14


def test_value_unavailable_is_dash_and_muted() -> None:
    s = State("sensor.t", "unavailable", {"unit_of_measurement": "°C"})
    tile = render_tile(s)
    assert tile["value"] == "—"
    assert tile["color"] == "muted"
    assert "unit" not in tile
    assert "act" not in tile


def test_value_translation_then_title_case() -> None:
    def tr(domain, device_class, state):
        if (domain, device_class, state) == ("binary_sensor", "door", "on"):
            return "Open"
        return None

    door = State("binary_sensor.d", "on", {"device_class": "door"})
    assert format_value(door, tr) == "Open"
    assert format_value(State("person.x", "not_home"), tr) == "Not Home"


def test_value_precision() -> None:
    s = State("sensor.t", "4.4567")
    assert format_value(s, None, 1) == "4.5"
    assert format_value(s) == "4.4567"
    assert format_value(State("sensor.t", "abc"), None, 1) == "Abc"


def test_colors() -> None:
    assert state_color(State("light.l", "on")) == "warn"
    assert state_color(State("lock.l", "locked")) == "ok"
    assert state_color(State("lock.l", "unlocked")) == "warn"
    assert state_color(State("person.p", "not_home")) == "ok"
    assert state_color(State("sensor.t", "12")) is None
    assert state_color(State("binary_sensor.s", "on", {"device_class": "smoke"})) == "alert"
    assert state_color(State("binary_sensor.s", "off", {"device_class": "smoke"})) == "ok"
    assert state_color(State("binary_sensor.m", "on", {"device_class": "motion"})) == "warn"


def test_levels() -> None:
    dimmable = {"supported_color_modes": ["brightness"]}
    assert state_level(State("light.l", "on", {**dimmable, "brightness": 153})) == 60
    assert state_level(State("light.l", "off", dimmable)) == 0
    assert state_level(State("light.l", "on", {"supported_color_modes": ["onoff"]})) is None
    assert state_level(State("fan.f", "on", {"percentage": 33})) == 33
    assert state_level(State("fan.f", "off", {"percentage": 33})) == 0
    assert state_level(State("cover.c", "open", {"current_position": 70})) == 70
    assert state_level(State("media_player.m", "playing", {"volume_level": 0.25})) == 25
    assert state_level(State("switch.s", "on")) is None


def test_icons() -> None:
    assert state_icon(State("light.l", "on")) == "bulb"
    assert state_icon(State("binary_sensor.d", "on", {"device_class": "garage_door"})) == "garage"
    assert state_icon(State("binary_sensor.d", "on", {"device_class": "door"})) == "door"
    assert state_icon(State("cover.c", "open", {"device_class": "blind"})) == "blinds"
    assert state_icon(State("sensor.t", "1", {"device_class": "temperature"})) == "temp"
    assert state_icon(State("sensor.h", "1", {"device_class": "humidity"})) == "humidity"
    assert state_icon(State("lock.l", "locked")) == "lock"
    assert state_icon(State("lock.l", "unlocked")) == "unlock"
    assert state_icon(State("switch.s", "on")) == "power"
    assert state_icon(State("switch.s", "on", {"device_class": "outlet"})) == "plug"
    assert state_icon(State("script.s", "off")) == "play"
    assert state_icon(State("sensor.x", "1")) is None


def test_tile_actions() -> None:
    assert tile_action(State("light.l", "on")) == ("Toggle", "homeassistant", "toggle")
    assert tile_action(State("scene.s", "unknown"))[0] == "Run"
    assert tile_action(State("button.b", "unknown"))[1:] == ("button", "press")
    assert tile_action(State("lock.l", "unlocked")) == ("Lock", "lock", "lock")
    assert tile_action(State("lock.l", "locked")) is None
    assert tile_action(State("sensor.t", "1")) is None
    assert tile_action(State("light.l", "unavailable")) is None
    assert tile_action(None) is None


def test_tile_overrides_and_missing_state() -> None:
    s = State("light.kitchen", "on", {"friendly_name": "Kitchen ceiling light"})
    tile = render_tile(s, label="Kitchen", icon="none")
    assert tile["label"] == "Kitchen"
    assert "icon" not in tile
    assert (tile["id"], tile["act"]) == ("light.kitchen", "Toggle")
    missing = render_tile(None, entity_id="light.gone")
    assert missing == {"label": "light.gone", "value": "—", "color": "muted", "id": "light.gone"}


def test_payload_limits() -> None:
    screen = json.loads(build_payload(screen_id=3, count=5, title="T" * 40, tiles=[]))
    assert (screen["v"], screen["id"], screen["count"]) == (2, 3, 5)
    assert (screen["prev"], screen["next"], screen["up"]) == (3, 3, -1)
    assert len(screen["title"]) == 32
    big = [{"label": "L" * 32, "value": "é" * 16, "unit": "u" * 300} for _ in range(9)]
    payload = build_payload(screen_id=0, count=1, title="Big", tiles=big)
    assert len(payload.encode()) <= 2048
    assert json.loads(payload)["tiles"]


def test_short_name() -> None:
    assert short_name("Garage Light", ["Garage"]) == "Light"
    assert short_name("garage - door sensor", [None, "Garage"]) == "Door sensor"
    assert short_name("Garage", ["Garage"]) == "Garage"  # nothing left: keep
    assert short_name("Garages Shelf", ["Garage"]) == "Garages Shelf"  # not a word prefix
    # device, then area, then menu
    assert short_name("Shelly 1 Living Room Lamp", ["Shelly 1", "Living Room", "Lights"]) == "Lamp"
    s = State("light.k", "on", {"friendly_name": "Kitchen Ceiling"})
    assert render_tile(s, strip=["Kitchen"])["label"] == "Ceiling"
    assert render_tile(s, label="Kitchen Ceiling", strip=["Kitchen"])["label"] == "Kitchen Ceiling"

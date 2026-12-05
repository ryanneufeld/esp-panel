"""Unit tests for render.py (pure functions)."""

from __future__ import annotations

import json

from homeassistant.core import State

from custom_components.esp_panel.render import (
    build_payload,
    format_value,
    render_row,
    state_color,
    state_icon,
    state_level,
    truncate,
)


def test_truncate() -> None:
    assert truncate("short", 10) == "short"
    assert truncate("Kitchen ceiling light", 14) == "Kitchen ceili…"
    assert len(truncate("x" * 30, 14)) == 14


def test_value_unavailable_is_dash_and_muted() -> None:
    s = State("sensor.t", "unavailable", {"unit_of_measurement": "°C"})
    row = render_row(s)
    assert row["value"] == "—"
    assert row["color"] == "muted"
    assert "unit" not in row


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
    assert state_icon(State("binary_sensor.d", "on", {"device_class": "garage_door"})) == "door"
    assert state_icon(State("sensor.t", "1", {"device_class": "temperature"})) == "temp"
    assert state_icon(State("lock.l", "locked")) == "lock"
    assert state_icon(State("switch.s", "on")) is None


def test_row_overrides_and_missing_state() -> None:
    s = State("light.kitchen", "on", {"friendly_name": "Kitchen ceiling light"})
    row = render_row(s, label="Kitchen", icon="none")
    assert row["label"] == "Kitchen"
    assert "icon" not in row
    missing = render_row(None, entity_id="light.gone")
    assert missing == {"label": "light.gone", "value": "—", "color": "muted"}


def test_payload_limits() -> None:
    rows = [{"label": f"Row {i}", "value": "x" * 10} for i in range(10)]
    page = json.loads(build_payload(title="T" * 40, index=0, count=1, rows=rows))
    assert page["v"] == 1
    assert len(page["title"]) == 24
    assert len(page["rows"]) == 6
    big = [{"label": "L" * 14, "value": "é" * 10, "unit": "u" * 300} for _ in range(6)]
    payload = build_payload(title="Big", index=0, count=1, rows=big)
    assert len(payload.encode()) <= 2048
    assert json.loads(payload)["rows"]

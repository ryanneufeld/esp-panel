"""Constants for ESP Panel."""

from __future__ import annotations

from typing import Final

DOMAIN: Final = "esp_panel"
PROTOCOL_VERSION: Final = 1

# Device -> HA event. ESPHome requires the "esphome." prefix.
EVENT_PANEL: Final = "esphome.esp_panel"

# Config entry data
CONF_DEVICE_ID: Final = "device_id"
CONF_NODE_NAME: Final = "node_name"
CONF_SOURCE: Final = "source"
SOURCE_MANUAL: Final = "manual"
SOURCE_DASHBOARD: Final = "dashboard"
CONF_DASHBOARD: Final = "dashboard"
CONF_DEBUG: Final = "debug"

# Options
CONF_PAGES: Final = "pages"
CONF_TITLE: Final = "title"
CONF_ROWS: Final = "rows"
CONF_ENTITY: Final = "entity"
CONF_LABEL: Final = "label"
CONF_ICON: Final = "icon"
CONF_OK_TARGET: Final = "ok_target"
CONF_HOLD_TARGET: Final = "hold_target"
CONF_BRIGHTNESS_STEP: Final = "brightness_step"
CONF_REPEAT: Final = "repeat"

DEFAULT_BRIGHTNESS_STEP: Final = 10
DEFAULT_REPEAT: Final = True

# Device limits (M5Stack Basic, 320x240)
MAX_ROWS: Final = 6
MAX_TITLE_LEN: Final = 24
MAX_LABEL_LEN: Final = 14
MAX_VALUE_LEN: Final = 10
MAX_PAYLOAD_BYTES: Final = 2048

PUSH_DEBOUNCE: Final = 0.15

ICONS: Final = ("bulb", "door", "lock", "temp", "fan", "none")

# Domains homeassistant.toggle handles well enough for the OK button.
TOGGLEABLE_DOMAINS: Final = frozenset(
    {
        "automation",
        "cover",
        "fan",
        "humidifier",
        "input_boolean",
        "light",
        "media_player",
        "siren",
        "switch",
    }
)

"""Constants for ESP Panel."""

from __future__ import annotations

from typing import Final

DOMAIN: Final = "esp_panel"
PROTOCOL_VERSION: Final = 2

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
CONF_PAGE_ID: Final = "id"
CONF_PARENT: Final = "parent"

# Tiles per menu (a menu pages over as many screens as it needs)
MAX_TILES: Final = 48
# Tiles per screen until the device reports its grid in the ready event
DEFAULT_TILES_PER_SCREEN: Final = 6

# Payload limits. The device clips labels and values to the tile width.
MAX_TITLE_LEN: Final = 32
MAX_LABEL_LEN: Final = 32
MAX_VALUE_LEN: Final = 16
MAX_PAYLOAD_BYTES: Final = 2048

PUSH_DEBOUNCE: Final = 0.15

# Glyphs the firmware has (esphome/esp_panel.yaml). Entity tiles pick one
# automatically; menus default to "folder".
ICONS: Final = (
    "bulb", "door", "garage", "window", "lock", "unlock", "temp", "humidity", "fan",
    "power", "plug", "flash", "play", "scene", "button", "blinds", "speaker", "tv",
    "motion", "person", "alarm", "vacuum", "bell", "info", "folder", "home", "sofa",
    "bed", "kitchen", "bath", "office", "car", "garden", "cog", "none",
)

# Domains homeassistant.toggle handles well enough for the B button.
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

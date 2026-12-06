"""Pick a tile's icon the way Home Assistant's dashboards do.

Order: the tile's own icon (manual override or dashboard card `icon`), the
icon set on the entity (entity settings), the entity's `icon` attribute, the
integration's icon translation for the entity, the domain's icon for the
device class and state (icons.json), and finally a built-in guess.

The device draws any Material Design icon by codepoint (`tiles[].glyph`).
2.0 firmware only knows the built-in names (`tiles[].icon`), so both are sent.
"""

from __future__ import annotations

from collections.abc import Mapping
import json
from pathlib import Path
from typing import Any

from homeassistant.core import HomeAssistant, State
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.icon import async_get_icons

MDI_FILE = Path(__file__).parent / "mdi.json"
DATA_MDI = "esp_panel_mdi"

# Built-in icon names (protocol 2.0, older stored options) -> MDI names.
BUILTIN_MDI: dict[str, str] = {
    "bulb": "lightbulb",
    "door": "door",
    "garage": "garage",
    "window": "window-closed",
    "lock": "lock",
    "unlock": "lock-open-variant",
    "temp": "thermometer",
    "humidity": "water-percent",
    "fan": "fan",
    "power": "power",
    "plug": "power-plug",
    "flash": "flash",
    "play": "play",
    "scene": "palette",
    "button": "gesture-tap-button",
    "blinds": "blinds",
    "speaker": "speaker",
    "tv": "television",
    "motion": "motion-sensor",
    "person": "account",
    "alarm": "shield-home",
    "vacuum": "robot-vacuum",
    "bell": "bell",
    "info": "information-outline",
    "folder": "folder",
    "back": "arrow-left",
    "home": "home",
    "sofa": "sofa",
    "bed": "bed",
    "kitchen": "silverware-fork-knife",
    "bath": "shower",
    "office": "desk",
    "car": "car",
    "garden": "flower",
    "cog": "cog",
}
MDI_BUILTIN: dict[str, str] = {v: k for k, v in BUILTIN_MDI.items()}
# Near matches, so 2.0 firmware still shows something sensible.
MDI_BUILTIN.update(
    {
        "lightbulb-off": "bulb",
        "lightbulb-on": "bulb",
        "door-open": "door",
        "door-closed": "door",
        "garage-open": "garage",
        "garage-variant": "garage",
        "window-open": "window",
        "lock-open": "unlock",
        "thermometer-lines": "temp",
        "fan-off": "fan",
        "toggle-switch-variant": "power",
        "toggle-switch-variant-off": "power",
        "power-plug-off": "plug",
        "script-text": "play",
        "motion-sensor-off": "motion",
        "account-arrow-right": "person",
        "television-off": "tv",
        "speaker-off": "speaker",
    }
)


async def async_load_codepoints(hass: HomeAssistant) -> dict[str, str]:
    """MDI name -> hex codepoint, loaded once."""
    if DATA_MDI not in hass.data:
        raw = await hass.async_add_executor_job(MDI_FILE.read_text)
        hass.data[DATA_MDI] = json.loads(raw)["icons"]
    return hass.data[DATA_MDI]


def mdi_name(icon: str | None) -> str | None:
    """`mdi:lightbulb` or a built-in name -> `lightbulb`. Other icon sets -> None."""
    if not icon:
        return None
    if icon.startswith("mdi:"):
        return icon[4:] or None
    return BUILTIN_MDI.get(icon)


def _pick(spec: Any, state: State) -> str | None:
    """One icons.json entry: state icon, numeric range icon, or default."""
    if not isinstance(spec, Mapping):
        return None
    if (icon := (spec.get("state") or {}).get(state.state)) is not None:
        return icon
    if ranges := spec.get("range"):
        try:
            value = float(state.state)
        except ValueError:
            pass
        else:
            best = None
            for bound, icon in sorted(ranges.items(), key=lambda kv: float(kv[0])):
                if value >= float(bound):
                    best = icon
            if best is not None:
                return best
    return spec.get("default")


class IconResolver:
    """Icons for one render pass. Create with `async_create`."""

    def __init__(
        self,
        hass: HomeAssistant,
        codepoints: Mapping[str, str],
        component_icons: Mapping[str, Any],
        entity_icons: Mapping[str, Any],
    ) -> None:
        self.hass = hass
        self.codepoints = codepoints
        self._component = component_icons
        self._entity = entity_icons

    @classmethod
    async def async_create(cls, hass: HomeAssistant, entity_ids: set[str]) -> IconResolver:
        registry = er.async_get(hass)
        domains = {e.split(".", 1)[0] for e in entity_ids}
        platforms = {
            entry.platform
            for e in entity_ids
            if (entry := registry.async_get(e)) is not None and entry.translation_key
        }
        component = await async_get_icons(hass, "entity_component", domains) if domains else {}
        entity = await async_get_icons(hass, "entity", platforms) if platforms else {}
        return cls(hass, await async_load_codepoints(hass), component, entity)

    def glyph(self, name: str | None) -> str | None:
        """Hex codepoint for an MDI name, if the panel's font has it."""
        return self.codepoints.get(name) if name else None

    def entity_icon(self, state: State | None, entity_id: str, override: str | None) -> str | None:
        """MDI name for an entity tile, or None."""
        if override:
            return mdi_name(override)
        entry = er.async_get(self.hass).async_get(entity_id)
        if entry is not None and entry.icon:
            return mdi_name(entry.icon)
        if state is None:
            return None
        if icon := state.attributes.get("icon"):
            return mdi_name(icon)
        domain = entity_id.split(".", 1)[0]
        if entry is not None and entry.translation_key:
            spec = (
                self._entity.get(entry.platform, {}).get(domain, {}).get(entry.translation_key)
            )
            if icon := _pick(spec, state):
                return mdi_name(icon)
        classes = self._component.get(domain, {})
        device_class = state.attributes.get("device_class")
        for key in (device_class, "_"):
            if key and (icon := _pick(classes.get(key), state)):
                return mdi_name(icon)
        return None

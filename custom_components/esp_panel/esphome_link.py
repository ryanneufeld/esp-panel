"""Find the ESPHome side of a panel: config entry, node name, action names.

Reads a few keys of the ESPHome integration's config entry. Kept in one place
so a change on the ESPHome side only needs fixing here.
"""

from __future__ import annotations

from dataclasses import dataclass

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr

ESPHOME_DOMAIN = "esphome"
# Mirrors homeassistant.components.esphome.const
ESPHOME_CONF_DEVICE_NAME = "device_name"
ESPHOME_CONF_ALLOW_SERVICE_CALLS = "allow_service_calls"
ESPHOME_DEFAULT_ALLOW_SERVICE_CALLS = True


@dataclass(frozen=True)
class EsphomeLink:
    """What ESP Panel needs to know about one ESPHome device."""

    device_id: str
    entry: ConfigEntry
    node_name: str  # as the device reports it, e.g. "garage-panel"
    device_name: str  # human-friendly name for titles

    @property
    def service_prefix(self) -> str:
        """ESPHome action prefix, e.g. "garage_panel"."""
        return self.node_name.replace("-", "_")

    def service(self, action: str) -> str:
        """ESPHome action name in the `esphome` domain."""
        return f"{self.service_prefix}_{action}"

    @property
    def allows_ha_actions(self) -> bool:
        """Whether "Allow the device to perform Home Assistant actions" is on."""
        return bool(
            self.entry.options.get(
                ESPHOME_CONF_ALLOW_SERVICE_CALLS, ESPHOME_DEFAULT_ALLOW_SERVICE_CALLS
            )
        )


def async_get_link(hass: HomeAssistant, device_id: str) -> EsphomeLink | None:
    """Resolve an ESPHome device id to its config entry and node name."""
    device = dr.async_get(hass).async_get(device_id)
    if device is None:
        return None
    # HA 2026.x: a device belongs to one entry (config_entry_id); older: a set.
    entry_ids = (
        [device.config_entry_id]
        if getattr(device, "config_entry_id", None)
        else sorted(getattr(device, "config_entries", ()))
    )
    for entry_id in entry_ids:
        entry = hass.config_entries.async_get_entry(entry_id)
        if entry is None or entry.domain != ESPHOME_DOMAIN:
            continue
        node_name = entry.data.get(ESPHOME_CONF_DEVICE_NAME)
        if not node_name:
            return None
        return EsphomeLink(
            device_id=device_id,
            entry=entry,
            node_name=node_name,
            device_name=device.name_by_user or device.name or node_name,
        )
    return None

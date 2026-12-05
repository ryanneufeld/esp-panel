# ESP Panel

Home Assistant pages on cheap ESP32 displays with physical buttons. Flash the
firmware once; choose what the panel shows from Home Assistant.

![Panel page](docs/images/page.png)

Supported hardware: **M5Stack Basic Core** (v2.7), optionally on the
**BTC standing base** (SHT30 temperature and humidity).

> Status: early (v0.3). Firmware, protocol and the page editor are done.
> Building pages from a Lovelace dashboard is coming next.

## How it works

- **Firmware** (ESPHome package): draws pages it receives and reports button presses.
- **Integration** (`esp_panel`): decides what each page shows, follows entity
  state changes, and handles the buttons.

| Button | Click | Hold |
|---|---|---|
| A (left) | Previous page | Dim the page's light |
| B (middle) | Toggle the page's first toggleable entity | — |
| C (right) | Next page | Brighten the page's light |

## Quick start

### 1. Flash the panel

In ESPHome, create a device from [`esphome/example-device.yaml`](esphome/example-device.yaml):

```yaml
substitutions:
  name: garage-panel
  friendly_name: Garage Panel

packages:
  esp_panel: github://ryanneufeld/esp-panel/esphome/esp_panel.yaml@v0.3.0
  board: github://ryanneufeld/esp-panel/esphome/boards/m5stack-basic.yaml@v0.3.0
  # BTC standing base (SHT30):
  # btc_base: github://ryanneufeld/esp-panel/esphome/addons/m5stack-btc-base.yaml@v0.3.0

api:
  encryption:
    key: !secret api_key

ota:
  - platform: esphome
    encryption:
      key: !secret api_key

wifi:
  ssid: !secret wifi_ssid
  password: !secret wifi_password
```

List `esp_panel` before `board`. After flashing, the screen shows
"Waiting for Home Assistant…".

In Home Assistant, open **Settings → Devices & services → ESPHome → your panel →
Configure** and enable **Allow the device to perform Home Assistant actions**.
Without it, button presses never reach Home Assistant.

### 2. Install the integration

With [HACS](https://hacs.xyz): **HACS → ⋮ → Custom repositories**, add
`https://github.com/ryanneufeld/esp-panel` as type **Integration**, then install
**ESP Panel** and restart Home Assistant.

Manually: copy `custom_components/esp_panel` into `/config/custom_components/`
and restart.

### 3. Add the panel

**Settings → Devices & services → Add integration → ESP Panel**, pick the
ESPHome device, then open **Configure** to edit pages:

- **Add a page**: a title and up to six entities.
- **Edit a page**: rename it, add rows, reorder or delete pages, and choose what
  B toggles and what holding A/C dims (defaults: first toggleable row, first light).
- **Edit a row**: change the entity, set a short label, pick an icon, reorder or delete it.
- **Button settings**: brightness step and whether holding keeps dimming.

Choose **Save** to apply; the panel updates immediately.

## BTC standing base

[`esphome/addons/m5stack-btc-base.yaml`](esphome/addons/m5stack-btc-base.yaml)
adds Temperature and Humidity sensors from the base's SHT30 (I2C 0x44 on
GPIO21/22). The Core warms the base, so set `btc_temp_offset` (for example
`"-3.0"`) after checking against a reference thermometer. The older DHT12
revision is not supported.

## Troubleshooting

| Symptom | Fix |
|---|---|
| "Waiting for Home Assistant…" stays on screen | Add the ESP Panel integration for the device. Check that HA actions are allowed (above). |
| Setup says `esphome.<node>_set_page` doesn't exist | The device isn't running the ESP Panel package yet, or hasn't reconnected. |
| Buttons do nothing | Allow HA actions on the ESPHome entry. B needs a toggleable entity on the page; hold needs a light. |
| Red unplugged icon in the title bar | The device lost its API connection. It keeps the last page until HA reconnects. |
| Colours look inverted | Set `invert_colors: false` on the display (some panel revisions differ). |

## Protocol

The device and integration talk over the ESPHome API with small JSON messages.
See [`docs/protocol.md`](docs/protocol.md). The design is in [`docs/SPEC.md`](docs/SPEC.md).

## Development

```sh
uv venv -p 3.12 .venv && uv pip install -p .venv -r requirements-dev.txt
uv venv -p 3.14 .venv-ha && uv pip install -p .venv-ha pytest-homeassistant-custom-component

.venv-ha/bin/pytest                                   # integration tests
.venv/bin/esphome compile tests/firmware/host-test.yaml   # firmware on the host (needs SDL2)
.venv/bin/python tests/firmware/run_host_test.py      # protocol tests + screenshots
```

## License

MIT

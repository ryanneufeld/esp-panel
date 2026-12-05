# ESP Panel

Home Assistant pages on cheap ESP32 displays with physical buttons. Flash the
firmware once; choose what the panel shows from Home Assistant.

![Panel page](docs/images/page.png)

Supported hardware: **M5Stack Basic Core** (v2.7), optionally on the
**BTC standing base** (SHT30 temperature and humidity).

> Status: early (v0.4). Firmware, protocol, page editor and dashboard pages are done.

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
  esp_panel: github://ryanneufeld/esp-panel/esphome/esp_panel.yaml@v0.4.0
  board: github://ryanneufeld/esp-panel/esphome/boards/m5stack-basic.yaml@v0.4.0
  # BTC standing base (SHT30):
  # btc_base: github://ryanneufeld/esp-panel/esphome/addons/m5stack-btc-base.yaml@v0.4.0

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
ESPHome device, then choose where pages come from:

- **Dashboard**: pick a dashboard; each view becomes a page (see the rules
  below). Edit the dashboard and the panel follows within a second or two.
- **Manual**: build pages in the integration's **Configure** dialog.

You can switch later under **Configure → Page source**.

### Manual pages

Open **Configure** to edit pages:

- **Add a page**: a title and up to six entities.
- **Edit a page**: rename it, add rows, reorder or delete pages, and choose what
  B toggles and what holding A/C dims (defaults: first toggleable row, first light).
- **Edit a row**: change the entity, set a short label, pick an icon, reorder or delete it.
- **Button settings**: brightness step and whether holding keeps dimming.

Choose **Save** to apply; the panel updates immediately.

### Dashboard pages

| Dashboard | Panel |
|---|---|
| Each view, in order | One page, titled with the view title |
| View with `visible: false`, or a path starting with `_` | Skipped |
| Sections views | Cards are read section by section |
| Vertical/horizontal stack and grid cards | Their cards are read in order |
| Entities card rows (`entity`, `name`, `icon`) | One row each |
| Tile card, Button card with an `entity` | One row each |
| Headings and all other cards | Ignored (turn on **Debug** in Button settings to see how many) |
| More than 6 rows in a view | Continues on extra pages: "Home", "Home 2", … (up to 5 pages) |
| B button | Toggles the first Tile/Button card's entity (or its `tap_action` entity) if toggleable, else the page's first toggleable row |
| Hold A/C | Dims the page's first light |

Only dashboards you have edited at least once work: an auto-generated
Overview must be taken over (**Edit dashboard**) first. If a dashboard can't be
read, the panel shows "Dashboard unavailable" and a repair issue explains why.
Dashboards are read through an internal Home Assistant API; if a Home
Assistant update breaks this, please open an issue.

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
| "Dashboard unavailable" | See **Settings → Repairs**. Pick another dashboard, or take over the auto-generated one. |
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

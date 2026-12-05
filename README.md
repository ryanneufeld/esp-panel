# ESP Panel

Home Assistant pages on cheap ESP32 displays with physical buttons. Flash the
firmware once; choose what the panel shows from Home Assistant.

![Panel page](docs/images/page.png)

Supported hardware: **M5Stack Basic Core** (v2.7), optionally on the
**BTC standing base** (SHT30 temperature and humidity). Experimental:
**M5Stack Core2** with touch (see [Touch boards](#touch-boards-experimental-untested-on-hardware)).

> Status: v1.0. Protocol v1 is stable.

## How it works

- **Firmware** (ESPHome package): draws pages it receives and reports button presses.
- **Integration** (`esp_panel`): decides what each page shows, follows entity
  state changes, and handles the buttons.
- **Instant paging:** with up to 12 pages, HA keeps every page on the panel,
  so A/C switch pages immediately, even when Home Assistant is slow.

| Button | Click | Hold |
|---|---|---|
| A (left) | Previous page | Dim the page's light |
| B (middle) | Toggle the page's first toggleable entity | — |
| C (right) | Next page | Brighten the page's light |

## Quick start

### 1. Flash the panel

**Prebuilt firmware (no ESPHome setup needed):** download
`esp-panel-m5stack-basic.factory.bin` from the
[latest release](https://github.com/ryanneufeld/esp-panel/releases/latest),
connect the panel over USB and install it with
[web.esphome.io](https://web.esphome.io) (**Connect → Install**), which also
sets up Wi-Fi. Without USB Wi-Fi setup, join the `esp-panel-xxxxxx` hotspot and
enter your Wi-Fi details there. Home Assistant then discovers the panel. To
customise it later, **Adopt** it in ESPHome Device Builder.

**Or build it yourself:** in ESPHome, create a device from [`esphome/example-device.yaml`](esphome/example-device.yaml):

```yaml
substitutions:
  name: garage-panel
  friendly_name: Garage Panel

packages:
  esp_panel: github://ryanneufeld/esp-panel/esphome/esp_panel.yaml@v1.1.0
  board: github://ryanneufeld/esp-panel/esphome/boards/m5stack-basic.yaml@v1.1.0
  # BTC standing base (SHT30):
  # btc_base: github://ryanneufeld/esp-panel/esphome/addons/m5stack-btc-base.yaml@v1.1.0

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

## Entities and services

Each panel gets a small device (shown under its ESPHome device) with:

- `sensor.<panel>_page`: title of the current page; attributes `index`
  (from 0), `count` and `pages` (all titles).
- `select.<panel>_go_to_page`: pick a page from the UI or an automation.

Services:

| Service | Fields | What it does |
|---|---|---|
| `esp_panel.goto_page` | `panel`, `index` *or* `title` | Switch page |
| `esp_panel.show_message` | `panel`, `title`, `body`, `seconds` | Full-screen message, then back to the page |
| `esp_panel.refresh` | `panel` | Send the current page again |

```yaml
# Flash a message when the doorbell rings
actions:
  - action: esp_panel.show_message
    data:
      panel: <ESP Panel config entry>   # pick it in the UI editor
      title: Doorbell
      body: Someone is at the front door.
      seconds: 10
```

## BTC standing base

[`esphome/addons/m5stack-btc-base.yaml`](esphome/addons/m5stack-btc-base.yaml)
adds Temperature and Humidity sensors from the base's SHT30 (I2C 0x44 on
GPIO21/22). The Core warms the base, so set `btc_temp_offset` (for example
`"-3.0"`) after checking against a reference thermometer. The older DHT12
revision is not supported.

## Touch boards (experimental, untested on hardware)

The **M5Stack Core2** (v1.0 with AXP192 and v1.1 with AXP2101) has a board
file, but nobody has run it on a real Core2 yet. It compiles; expect rough edges.

```yaml
packages:
  esp_panel: github://ryanneufeld/esp-panel/esphome/esp_panel.yaml@main
  touch: github://ryanneufeld/esp-panel/esphome/addons/touch.yaml@main
  board: github://ryanneufeld/esp-panel/esphome/boards/m5stack-core2.yaml@main
```

- The three circles under the screen, and the footer hint strip just above
  them, act as buttons A / B / C (click, hold and repeat work as on the Basic).
- Tap a row to toggle its entity (lights, switches, fans, covers, input
  booleans and the other domains B can toggle). Other rows, and holding a row,
  do nothing for now.
- The board file powers the display and sets the backlight by writing the
  AXP192/AXP2101 registers directly, following M5Stack's M5GFX library. If the
  screen stays dark, check the log for `PMIC:` and please open an issue.

[`esphome/dev-device-core2.yaml`](esphome/dev-device-core2.yaml) is a local
example. Event details: [`docs/protocol.md`](docs/protocol.md#touch-boards-experimental).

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
.venv/bin/esphome compile esphome/dev-device-core2.yaml   # Core2 build check
```

The host build includes the touch add-on; `sim_touch(x, y, pressed)` drives the
same code path as a real touchscreen.

## License

MIT

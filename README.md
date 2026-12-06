# <img src="docs/images/icon.svg" width="48" align="top" alt=""> ESP Panel

Home Assistant tile menus on cheap ESP32 displays with physical buttons. Flash
the firmware once; choose what the panel shows from Home Assistant.

![Home menu](docs/images/menu.png) ![Submenu with Back tile](docs/images/submenu.png)

Supported hardware:

| Product | Status |
|---|---|
| [M5Stack Basic Core V2.7](https://shop.m5stack.com/products/esp32-basic-core-lot-development-kit-v2-7) | Supported, tested daily (V2.6 works too) |
| [BTC Standing Base with SHT30](https://shop.m5stack.com/products/btc-standing-base-for-m5-core-with-sht30) | Supported: temperature and humidity in the title bar |
| [M5Stack Core2 v1.3](https://shop.m5stack.com/products/m5stack-core2-esp32-iot-development-kit-v1-3) / [V1.1](https://shop.m5stack.com/products/m5stack-core2-esp32-iot-development-kit-v1-1) | Experimental, with touch; untested on hardware (see [Touch boards](#touch-boards-experimental-untested-on-hardware)) |

> Status: v2.0. Protocol v2 (tile menus). Firmware and integration must both
> be 2.x; see [Upgrading from 1.x](#upgrading-from-1x).

## How it works

- **Menus of tiles**, 6 per screen (3×2) or 9 (3×3). A tile is an entity
  (state, colour, brightness bar) or a submenu. Menus nest as deep as you like;
  every submenu starts with a **Back** tile.
- **Firmware** (ESPHome package): moves the focus, pages through long menus
  and opens submenus by itself, so navigation is instant. It holds up to 24
  screens; bigger menu trees still work, with a short "Loading…" now and then.
- **Integration** (`esp_panel`): builds the menus, keeps tiles current, and
  acts when you press a tile.

| Button | Click | Hold |
|---|---|---|
| A (left) | Focus the previous tile (pages back at the start) | Keep moving |
| B (middle) | Open / Back / act on the focused tile | Back to the parent menu |
| C (right) | Focus the next tile (pages on at the end) | Keep moving |

What B does on an entity tile (the footer shows it): **Toggle** for lights,
switches, fans, covers, input booleans, automations, media players, sirens and
humidifiers; **Run** for scenes and scripts; **Press** for buttons; **Lock** for
an unlocked lock (the panel never unlocks). Other tiles only show their state.
Any button dismisses a message.

Tiles show the same icons as your dashboards: the card's icon, the icon set
on the entity, or HA's default for its type and state (a light that's off gets
the "off" bulb). The firmware carries the full Material Design Icons set.

Tiles are small, so labels drop the entity's device, area and menu name from
the front ("Garage Light" in the Garage menu is "Light"), and the footer shows
the focused tile's full label. Labels you set yourself are used as they are.

For a 3×3 grid, add to your device file:

```yaml
substitutions:
  ep_tile_rows: "3"
  ep_icon_size: "24"
```

![3×3 grid](docs/images/menu-3x3.png)

## Quick start

### 1. Flash the panel

**Easiest: [install from your browser](https://ryanneufeld.github.io/esp-panel/)**
(Chrome or Edge on a desktop). Connect the panel over USB-C, click **Install
ESP Panel**, then enter your Wi-Fi.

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
  esp_panel: github://ryanneufeld/esp-panel/esphome/esp_panel.yaml@v2.1.1
  board: github://ryanneufeld/esp-panel/esphome/boards/m5stack-basic.yaml@v2.1.1
  # BTC standing base (SHT30):
  # btc_base: github://ryanneufeld/esp-panel/esphome/addons/m5stack-btc-base.yaml@v2.1.1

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
ESPHome device, then choose where menus come from:

- **Dashboard**: pick a dashboard; each view becomes a menu (see the rules
  below). Edit the dashboard and the panel follows within a second or two.
- **Manual**: build menus in the integration's **Configure** dialog.

You can switch later under **Configure → Menu source**.

### Manual menus

Open **Configure** to edit menus:

- **Add a menu**: a title, where it lives (top level or inside another menu),
  and its entities (up to 48; the panel pages through them).
- **Edit a menu**: rename it, pick the icon its tile shows in the parent menu,
  move it into another menu, add tiles, reorder or delete menus. Deleting a
  menu moves its submenus up one level.
- **Edit a tile**: change the entity, set a short label, pick any icon (empty:
  the entity's own icon), reorder or delete it.

With one top-level menu, it is the panel's home screen. With several, the home
screen ("Home") shows a tile for each. Choose **Save** to apply; the panel
updates immediately.

### Dashboard menus

| Dashboard | Panel |
|---|---|
| The dashboard | Home menu titled with the dashboard title, one tile per view. A dashboard with one view uses that view as home |
| Each view, in order | A submenu titled with the view title, with the view's icon on its tile |
| View with `visible: false`, or a path starting with `_` | Skipped |
| Sections views | Cards are read section by section |
| Vertical/horizontal stack and grid cards | Their cards are read in order |
| Entities card rows (`entity`, `name`, `icon`) | One tile each, with the row's icon |
| Tile card, Button card with an `entity` | One tile each, with the card's icon |
| Headings and all other cards | Ignored (turn on **Debug** in Settings to see how many) |
| More than 48 tiles in a view | The rest are dropped (logged) |

Only dashboards you have edited at least once work: an auto-generated
Overview must be taken over (**Edit dashboard**) first. If a dashboard can't be
read, the panel shows "Dashboard unavailable" and a repair issue explains why.
Dashboards are read through an internal Home Assistant API; if a Home
Assistant update breaks this, please open an issue.

## Entities and services

Each panel gets a small device (shown under its ESPHome device) with:

- `sensor.<panel>_menu`: title of the current menu; attributes `index`
  (from 0), `count`, `pages` (all menu titles, home first, depth-first), and
  `screen`, `page`, `page_count` for paging inside the menu.
- `select.<panel>_go_to_menu`: open a menu from the UI or an automation.

(Panels set up before 2.0 keep their entity ids, `…_page` and `…_go_to_page`.)

Services:

| Service | Fields | What it does |
|---|---|---|
| `esp_panel.goto_page` | `panel`, `index` *or* `title` | Open a menu (index as in the sensor's `pages`) |
| `esp_panel.show_message` | `panel`, `title`, `body`, `seconds` | Full-screen message until it times out or a button is pressed |
| `esp_panel.refresh` | `panel` | Send all menus again |

The device also fires `esphome.esp_panel` events for every raw button click,
hold, repeat and release (see [`docs/protocol.md`](docs/protocol.md)), if you
want automations on top.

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
GPIO21/22), and shows them in the title bar of every screen (`21.9°  48%`).
A **Header climate** switch on the ESPHome device (under Configuration) turns
the title bar readout on and off; it remembers its setting.

The Core warms the base, so set `btc_temp_offset` (for example `"-3.0"`) after
checking against a reference thermometer. The older DHT12 revision is not
supported.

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
- Tap a tile to focus and activate it, like B: open a submenu, go back, or
  toggle / run / press its entity. A long touch only focuses it.
- The board file powers the display and sets the backlight by writing the
  AXP192/AXP2101 registers directly, following M5Stack's M5GFX library. If the
  screen stays dark, check the log for `PMIC:` and please open an issue.

[`esphome/dev-device-core2.yaml`](esphome/dev-device-core2.yaml) is a local
example. Details: [`docs/protocol.md`](docs/protocol.md#touch-boards-experimental).

## Troubleshooting

| Symptom | Fix |
|---|---|
| "Waiting for Home Assistant…" stays on screen | Add the ESP Panel integration for the device. Check that HA actions are allowed (above). |
| Setup says `esphome.<node>_set_page` doesn't exist | The device isn't running the ESP Panel package yet, or hasn't reconnected. |
| "Dashboard unavailable" | See **Settings → Repairs**. Pick another dashboard, or take over the auto-generated one. |
| Moving works but B on a tile does nothing | Allow HA actions on the ESPHome entry (above). Sensors and other display-only tiles have no B action (no footer hint). |
| "Loading…" that never ends | HA can't reach the panel. Hold B to go back home. |
| Red unplugged icon in the title bar | The device lost its API connection. It keeps the last screen until HA reconnects. |
| Repair "ESP Panel firmware needs an update" | Flash the device with the 2.x `esp_panel` package. |
| Colours look inverted | Set `invert_colors: false` on the display (some panel revisions differ). |

## Upgrading from 1.x

2.0 replaces the row pages with tile menus; the device and HA speak protocol
v2. Update both: the integration in HACS, and the `@v…` tag of the packages in
your device file (then flash). Until both are 2.x the panel shows "Waiting for
Home Assistant…", and HA raises a repair issue for old firmware.

Your pages carry over as menus. With one page it becomes the home screen; with
several, home shows a tile for each. The old B-toggle / hold-dim targets and
the brightness settings are gone: B acts on the focused tile.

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

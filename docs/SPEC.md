# ESP Panel — Spec

> Historical: this is the original 1.x spec (row pages, protocol v1). Since 2.0 the panel shows tile menus; [protocol.md](protocol.md) describes protocol v2 and the README the current behaviour.

Working name: **ESP Panel** (`esp_panel`). Rename freely; keep the domain, event and action names consistent if you do.

A small Home Assistant UI for cheap ESP32 displays with physical buttons, starting with the M5Stack Basic Core v2.7. Pages are configured in Home Assistant, either through the integration's options UI or by pointing at a normal HA dashboard. The firmware is generic and is flashed once.

The v0 prototype works today and lives in `reference/`: ESPHome firmware, a Jinja renderer and a button automation. It proves the concept. This spec replaces its text protocol, single-device hard-coding and YAML editing.

---

## 1. Goals

1. **Flash once.** No recompiles to change what is shown.
2. **Intuitive editing.** Entity pickers or a regular HA dashboard. No hand-written strings.
3. **Multiple panels.** Each device has its own pages.
4. **Shareable.** HACS custom integration plus an ESPHome remote package, both installable by strangers.
5. **Thin device.** HA decides what to show; the device renders and reports buttons.

### Non-goals (v1)
- Touch input. The M5Stack Basic has none; plan for it in the protocol, but don't implement it.
- Charts or graphs, images, camera feeds.
- Full Lovelace card fidelity.
- Running without Home Assistant (offline mode).

---

## 2. Architecture

```
┌──────────── Home Assistant ─────────────┐          ┌──────── ESP32 device ────────┐
│ custom_components/esp_panel             │          │ ESPHome + esp_panel package  │
│                                         │  action  │                              │
│  PageSource (manual | dashboard) ──┐    │ ───────► │ api action: set_page(json)   │
│                                    ▼    │          │   → parse → store → redraw   │
│  PanelController (one per device)       │          │                              │
│   - current page index                  │  event   │ buttons A/B/C                │
│   - subscribes to state changes         │ ◄─────── │   click / hold / repeat      │
│   - renders page → JSON payload         │          │ on API connect → "ready"     │
│   - handles button events               │          │                              │
└─────────────────────────────────────────┘          └──────────────────────────────┘
```

- **HA → device:** an ESPHome API user-defined action `set_page(payload: string)`. HA exposes it as the service `esphome.<node_name>_set_page`.
- **Device → HA:** ESPHome `homeassistant.event` with the event type `esphome.esp_panel`. Events must start with `esphome.`. The user must enable **"Allow the device to perform Home Assistant actions"** on the ESPHome config entry. The config flow must check this and explain it.
- **Page state lives in HA.** The device doesn't know the page count or entity IDs.

---

## 3. Protocol v1

All payloads are JSON and UTF-8. Every message carries `"v": 1`. The device must ignore unknown fields. Keep a payload under **2 KB**: the M5Stack Basic has no PSRAM.

### 3.1 HA → device: `set_page`

```json
{
  "v": 1,
  "title": "Garage",
  "index": 0,
  "count": 3,
  "rows": [
    { "label": "Lights",  "value": "On",     "color": "warn", "level": 60, "icon": "bulb" },
    { "label": "Door",    "value": "Closed", "color": "ok" },
    { "label": "Temp",    "value": "4.5",    "unit": "°C" }
  ],
  "hints": { "a": "<", "b": "Toggle", "c": ">" },
  "notice": null
}
```

| Field | Type | Notes |
|---|---|---|
| `title` | string | ≤ 24 chars, truncated by HA |
| `index`, `count` | int | The device shows `index+1/count` in the title bar |
| `rows[]` | array | Up to 6 on 320×240. HA truncates the list |
| `rows[].label` | string | Required |
| `rows[].value` | string | Already formatted by HA |
| `rows[].unit` | string? | Appended after the value |
| `rows[].color` | `ok` \| `warn` \| `alert` \| `muted` \| null | Semantic. The firmware maps it to the palette. v0 used g/y/r |
| `rows[].level` | int 0–100? | Draws a bulb icon plus a level bar. Only for dimmable lights or other 0–100 values |
| `rows[].icon` | string? | Small set of built-in glyphs: `bulb`, `door`, `lock`, `temp`, `fan`, `none`. Unknown means no icon |
| `hints` | object? | Footer labels over buttons A, B and C. A null or missing hint draws nothing |
| `notice` | string? | Optional one-line banner, for example "Unavailable" |

Other actions:
- `set_backlight(level: int)`. Optional, because the backlight is also exposed as an ESPHome `light`.
- `show_message(title: string, body: string, seconds: int)`. A full-screen toast, for notifications. Should-have.

### 3.2 Device → HA: `esphome.esp_panel` event

```json
{ "v": "1", "panel": "garage-panel", "button": "A", "action": "click" }
```

| Field | Values |
|---|---|
| `panel` | The ESPHome node name, from substitution `${name}`. The integration uses it to match the config entry |
| `button` | `A`, `B` or `C`. On touch boards (experimental) also `TOUCH` with `row` (the row's `rows[].id`), `x`, `y`; see docs/protocol.md |
| `action` | `click` (press under 400 ms), `hold` (fires once at 500 ms), `repeat` (every 300 ms while held after `hold`), `release` (after a hold) |
| `type` | `ready`, sent instead of `button` on API connect or boot. HA responds with `set_page` |

ESPHome event data values are strings. The integration casts them.

---

## 4. Home Assistant integration (`custom_components/esp_panel`)

### 4.1 Repo layout

```
esp-panel/
├── custom_components/esp_panel/
│   ├── __init__.py          # setup entry, controller lifecycle
│   ├── manifest.json        # dependencies: ["esphome"]; after_dependencies: ["lovelace"]
│   ├── config_flow.py       # pick ESPHome device; options flow
│   ├── const.py
│   ├── controller.py        # PanelController
│   ├── render.py            # entity state → row dict (pure, unit-tested)
│   ├── sources/
│   │   ├── manual.py        # pages from options
│   │   └── dashboard.py     # pages from a Lovelace dashboard
│   ├── strings.json
│   └── translations/en.json
├── esphome/
│   ├── esp_panel.yaml       # core package (board-agnostic)
│   ├── boards/m5stack-basic.yaml
│   └── example-device.yaml  # what users copy
├── tests/                   # pytest-homeassistant-custom-component
├── hacs.json
├── README.md
└── LICENSE                  # MIT
```

### 4.2 Config flow
1. The user adds **ESP Panel** and picks an ESPHome device (device selector, `integration: esphome`).
2. Resolve the node name and check that the service `esphome.<node>_set_page` exists. If it's missing, abort with an explanation: firmware not flashed, or the package is missing.
3. Check that the ESPHome entry allows HA actions. If it doesn't, show instructions and a "Retry" step.
4. Pick a page source: **Manual** or **Dashboard**.
5. One config entry per panel. The unique ID is the ESPHome device ID.

### 4.3 Options flow — Manual source
A menu-based flow:
- **Pages:** list, add, edit, delete, move up, move down.
- **Page:** title; rows (up to 6); **OK target** (entity selector, optional, toggleable domains); **Hold target** (entity selector, `light` domain, optional, defaults to the OK target if it's a light).
- **Row:** entity (entity selector), label override (optional, defaults to the friendly name), icon override (select).
- Store everything in `entry.options` as plain JSON.

Reordering in options flows is clunky. Move up/down is acceptable for v1.

### 4.4 Dashboard source
The user picks a dashboard (select from the storage-mode dashboards).

Mapping rules, which the README must document:

| Dashboard | Panel |
|---|---|
| Each **view** (in order) | One page. Title is the view `title` |
| View with `visible: false` for all users, or path starting `_` | Skipped |
| **Entities** card rows (string or `{entity, name, icon}`) | One row each |
| **Tile** card | One row |
| **Button** card with `entity` | One row |
| Section headings, other cards | Ignored. Add a `notice` "N cards ignored" once per page in debug mode only |
| More than 6 rows | Truncated. Log a warning |
| OK target | `tap_action` entity of the first Tile or Button card on the view, else the first toggleable entity on the page |
| Hold target | The first `light` entity on the page |

- **Sections views** (`type: sections`): walk `sections[].cards[]` in order.
- **Loading:** use the lovelace dashboard object's `async_load(force=False)`. This is internal HA API. Isolate it in `sources/dashboard.py`, wrap it in try/except, and fail with a clear repair issue if the structure changes. Add a test that runs against the current HA version.
- **Reload:** listen for the `lovelace_updated` event with a matching `url_path` and rebuild pages.
- Only storage-mode dashboards are supported in v1. YAML-mode dashboards are a stretch goal.

### 4.5 PanelController
- Holds `page_index` per panel, restored with `RestoreEntity` or the entry runtime data. Survives HA restart.
- Exposes entities: `sensor.<panel>_page` (current page title, with index and count as attributes); `select.<panel>_page` (jump to a page from HA or automations).
- On `ready` or page change: render the current page and call `set_page`.
- Subscribes with `async_track_state_change_event` **only to entities on the current page**, and re-subscribes on page change. Debounce pushes to 150 ms.
- **Button handling:**

| Button | click | hold / repeat | release |
|---|---|---|---|
| A | previous page (wraps) | hold target `brightness_step_pct: -10` | — |
| B | `homeassistant.toggle` OK target | (reserved) | — |
| C | next page (wraps) | hold target `brightness_step_pct: +10` | — |

  If there's no target, ignore the button and log at debug level. Make the step size and repeat behaviour options.
- If the panel's ESPHome entity goes unavailable, stop pushing. Resume on `ready`.

### 4.6 Rendering (`render.py`, pure functions)
Input: a `State`. Output: a row dict.

- `value`: use HA's own state translation where available (`hass.states` plus translations), title-cased fallback. Numbers rounded to the entity's display precision when set.
- `unit`: `unit_of_measurement`.
- `color`: on/open/unlocked/opening/home/detected → `warn`; off/closed/locked/not_home/clear → `ok`; unavailable/unknown → `muted` with the value "—". Problem-class binary sensors (smoke, moisture, problem, safety) when on → `alert`.
- `level`: `light` with `supported_color_modes` other than `onoff` → `round(brightness/255*100)` when on, `0` when off. Also `fan.percentage`, `cover.current_position`, and a `media_player` volume.
- `icon`: from the domain or device class, mapped to the built-in glyph set.
- Truncate the label to 14 chars and the value to 10 (the device also clips).

### 4.7 Services
- `esp_panel.show_message(panel, title, body, seconds)`
- `esp_panel.goto_page(panel, index | title)`
- `esp_panel.refresh(panel)`

---

## 5. ESPHome firmware (`esphome/`)

### 5.1 Usage
```yaml
# user's device file
substitutions:
  name: garage-panel
  friendly_name: Garage Panel
packages:
  esp_panel: github://<owner>/esp-panel/esphome/esp_panel.yaml@v1.0.0
  board: github://<owner>/esp-panel/esphome/boards/m5stack-basic.yaml@v1.0.0
api:
  encryption:
    key: !secret api_key
wifi: { ssid: !secret wifi_ssid, password: !secret wifi_password }
```

### 5.2 Board file (`boards/m5stack-basic.yaml`)
- `esp32`: `board: m5stack-core-esp32`, `flash_size: 16MB`, framework `esp-idf`.
- SPI: CLK 18, MOSI 23, MISO 19. Display `ili9xxx`, `model: M5STACK`, CS 14, DC 27, RST 33, `invert_colors: true`, `color_palette: 8BIT` (no PSRAM).
- Backlight: LEDC on GPIO32 → `light` "Backlight".
- Buttons: A GPIO39, B GPIO38, C GPIO37, all `inverted: true`, IDs `btn_a`, `btn_b`, `btn_c`.
- Speaker: GPIO25. Optional, for a later `rtttl` chime action.
- The board file supplies `id(disp)` and the button IDs. The core package must not reference pins.

### 5.3 Core package (`esp_panel.yaml`)
- `api: actions: set_page(payload: string)` parses with ESPHome's `json` component (check the current `json::parse_json` signature) into a global `PageModel` struct: title, index, count, `std::vector<Row>` (max 6), hints, notice. Then `component.update: disp`.
- `show_message`: overlay with a timeout.
- `api: on_client_connected`: fire the `ready` event.
- Shows "Waiting for Home Assistant…" until the first `set_page`, and a small disconnected marker when the API is down.
- Button scripts fire click, hold, repeat and release events, using the v0 logic: `on_click max_length 400ms`, plus a `script` in `mode: restart` with a 500 ms delay, then a repeat loop at 300 ms while pressed.
- Rendering:
  - Title bar 36 px.
  - Rows 28 px from y=56.
  - Label left, value right-aligned.
  - Level rows draw the bulb icon and a 70 px bar left of the value (see v0).
  - Footer hints at y=230, centred over A (x=68), B (160) and C (252).
- Palette: `ok` green, `warn` amber, `alert` red, `muted` grey. All are substitutions so they can be themed.
- Fonts: Roboto via `gfonts://`, `glyphsets: [GF_Latin_Core]`. Icons come from a small MDI subset font (`materialdesignicons-webfont.ttf` from GitHub), limited to glyphs used in §3.1.
- Layout constants (row height, max rows) are substitutions, so other boards with different resolutions can reuse the package.

### 5.4 Optional distribution extras
- `dashboard_import` with `package_import_url` so ESPHome Device Builder can adopt the device in one click.
- ESP Web Tools page on GitHub Pages with a prebuilt firmware for the M5Stack Basic (GitHub Actions builds it on release).

---

## 6. Distribution checklist
- [ ] `hacs.json` (`name`, `homeassistant` minimum version, `render_readme: true`)
- [ ] `manifest.json`: `domain`, `name`, `version`, `codeowners`, `config_flow: true`, `iot_class: local_push`, `dependencies: ["esphome"]`, `documentation`, `issue_tracker`
- [ ] CI: `hassfest`, HACS validation action, `pytest`, `esphome config` on `example-device.yaml` (fonts need network)
- [ ] Release workflow: tag → GitHub release → firmware build artifact
- [ ] README: screenshots, wiring and board table, quick start (flash → add integration → pick dashboard), dashboard mapping rules, troubleshooting (HA actions toggle, entity IDs, "Waiting for HA")
- [ ] Protocol doc (§3) in `docs/protocol.md`, versioned
- [ ] MIT licence
- [ ] Brand assets are optional (home-assistant/brands PR)

---

## 7. Milestones
1. **M1 — Protocol and firmware.** Core package plus M5Stack board file. `set_page` renders the JSON. Button events fire. Test by calling the action from HA Developer tools.
2. **M2 — Integration core.** Config flow, controller, manual source with one hard-coded page, button handling, state subscriptions.
3. **M3 — Manual options flow.** Full page and row editor.
4. **M4 — Dashboard source.** Mapping, reload on `lovelace_updated`, tests with fixture dashboard JSON.
5. **M5 — Polish and ship.** Services, `select` entity, show_message, README, CI, HACS, v1.0.0 tag.

## 8. Acceptance criteria
- A fresh user can flash the example device, add the integration, pick a dashboard, and see pages without editing YAML in HA.
- Editing the dashboard updates the panel within 2 s, with no restart.
- Toggling a light from anywhere updates the panel within 1 s.
- Click A/C changes page. Hold A/C dims the light. Click B toggles. No page change happens on a hold.
- Two panels with different dashboards work independently.
- HA restart: the panel returns to the same page.
- Device reboot: the panel shows the current page within 5 s of API connect.

## 9. Open questions
- Should the page index live on the device for instant feedback while HA lags? v1 says no: keep the device thin and measure latency.
- Support YAML-mode dashboards?
- Per-row tap targets once touch boards (Core2) are added: add `rows[].id`, and add `TOUCH` events carrying the row id. Done (experimental): see docs/protocol.md, "Touch boards".
- Could openHASP or other existing projects be reused instead? Check before M2.

---

## Appendix — v0 reference (`reference/`)
- `v0-firmware-m5stack-basic.yaml`: working ESPHome config. Pins, display setup, button hold logic and drawing code to port. It uses the pipe-delimited text protocol (`Title|Label;Value;color;level|...`) through an HA text sensor, which is replaced by §3.
- `v0-renderer.jinja`: HA template that builds the v0 string from `input_text.m5_page_N` helpers. Its formatting rules are the starting point for §4.6.
- `v0-buttons-automation.yaml`: handles OK and dim events. Replaced by PanelController.

Secrets in the reference files are replaced with `!secret`.

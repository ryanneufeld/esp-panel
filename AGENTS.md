# ESP Panel: notes for coding agents

ESP Panel shows Home Assistant tile menus on an M5Stack Basic (ESP32, 320x240, three buttons). Two halves ship
together from this repo:

- **Firmware**: an ESPHome package (`esphome/esp_panel.yaml`) plus board and add-on packages. It draws screens HA
  sends, moves the focus, pages and opens submenus by itself, and reports where it is and what was pressed.
- **Integration**: `custom_components/esp_panel` (domain `esp_panel`, installed with HACS). It builds the menu tree
  from a dashboard or its own editor, splits it into screens, keeps tiles current and acts on presses.

They talk over the ESPHome native API with JSON. **`docs/protocol.md` is the contract**; read it before touching
either side. The README is the user-facing documentation; `docs/SPEC.md` is the historical 1.x spec.

## Layout

| Path | What |
| --- | --- |
| `esphome/esp_panel.yaml` | Core package: API actions, globals, navigation scripts, fonts, the drawing lambda |
| `esphome/boards/` | Hardware only (display `disp`, buttons `btn_a/b/c`, light `backlight`). `m5stack-core2.yaml` is experimental and untested on hardware |
| `esphome/addons/` | BTC standing base (SHT30, title bar climate), touch input |
| `esphome/mdi-glyphs.yaml` | Generated: every MDI codepoint for the icon font |
| `esphome/firmware/m5stack-basic.yaml` | Prebuilt factory/OTA image config (release workflow) |
| `esphome/m5-panel.yaml`, `dev-device*.yaml` | Local device configs; they need `esphome/secrets.yaml` (gitignored, see `secrets.example.yaml`) |
| `custom_components/esp_panel/model.py` | Menu tree (`MenuConfig`, `TileConfig`) and `build_screens` (menus -> screens) |
| `custom_components/esp_panel/controller.py` | `PanelController`: events, pushes, caching, presses |
| `custom_components/esp_panel/render.py` | Pure state -> tile formatting, tile actions, payload size limit |
| `custom_components/esp_panel/icons.py` | Icon choice in dashboard order; `mdi.json` (generated) maps names to codepoints |
| `custom_components/esp_panel/sources/` | Manual menus (options) and dashboard mapping (internal Lovelace API, isolated in `dashboard.py`) |
| `custom_components/esp_panel/brand/` | Integration icon, served by HA 2026.3+ and accepted by the HACS brands check |
| `tests/integration/` | pytest with pytest-homeassistant-custom-component |
| `tests/firmware/` | Host (SDL, headless) build of the firmware, driven over the API by `run_host_test.py` |
| `tools/gen_mdi.py` | Regenerates both MDI tables from the pinned font |
| `tools/ha_panel.py` | Talks to a live HA over websocket (listen to events, push a payload); reads `.ha.env` |
| `web/index.html` | Browser installer (ESP Web Tools), deployed to GitHub Pages |

## Setup and commands

```bash
uv venv -p 3.12 .venv && uv pip install -p .venv -r requirements-dev.txt   # ESPHome, fonttools
uv venv -p 3.14 .venv-ha && uv pip install -p .venv-ha pytest-homeassistant-custom-component

.venv-ha/bin/pytest                                                   # integration tests
.venv/bin/esphome compile tests/firmware/host-test.yaml && .venv/bin/python tests/firmware/run_host_test.py
.venv/bin/esphome compile tests/firmware/host-test-9.yaml && .venv/bin/python tests/firmware/run_host_test.py --grid9
.venv/bin/esphome config esphome/dev-device.yaml                      # also dev-device-core2.yaml
.venv/bin/esphome compile esphome/m5-panel.yaml                       # real hardware build
```

The host test needs SDL2 (`brew install sdl2`, `apt install libsdl2-dev`). It writes BMP snapshots to
`tests/firmware/snapshots*/`; look at them after any drawing change (`sips -s format png` converts on macOS).
CI (`.github/workflows/validate.yml`) runs all of the above plus the HACS action and hassfest.

## Rules that are easy to break

- **Protocol changes touch both halves** and `docs/protocol.md`. Prefer additive fields (old firmware ignores
  unknown fields; the integration sends both `glyph` and the 2.0 `icon` name). A breaking change bumps `"v"` in
  both, and `controller.py` raises the `firmware_outdated` repair issue for the old version.
- **Keep a `set_page` payload under 2 KB** (no PSRAM). `render.build_payload` drops tiles to fit.
- **Screens are numbered depth-first from the root (0)**; `up`/`up_focus`/`prev`/`next` come from `build_screens`.
  The device navigates from its cache, so HA must never send `show: true` for a plain update (that moves the user).
- **The firmware's icon font and `mdi.json` must come from the same font.** The URL in `esp_panel.yaml` is pinned
  to an MDI release tag; after changing it, run `.venv/bin/python tools/gen_mdi.py` and commit both outputs.
- **Firmware globals can't share a name with a lambda local** (`id(focus)` vs `focus` fails to compile).
- **The drawing lambda runs once per buffer slice** (mipi_spi partial buffer on the Basic): keep it pure.
- **Touch hit-testing in `addons/touch.yaml` mirrors the grid maths in the drawing lambda**; change both.
- **Locks are only ever locked from the panel, never unlocked** (`render.tile_action`). Keep it that way.
- **Dashboards are read through Lovelace internals**; all access stays in `sources/dashboard.py`
  (`async_load_dashboard`, `async_list_dashboards`), and `test_loader_against_current_ha` guards the shape.
- Tests that need a delayed Store save to land use the `freezer` fixture (`freezer.tick(...)` then
  `async_fire_time_changed(hass)`); a bare time fire does not flush it.

## Releasing

1. Bump the version in `custom_components/esp_panel/manifest.json`, `esphome/esp_panel.yaml`
   (`esphome.project.version`), and the `@vX.Y.Z` package tags in `README.md` and `esphome/example-device.yaml`.
2. Push to `main` and wait for CI to pass.
3. Create the release (`gh release create vX.Y.Z --generate-notes`). HACS requires the release to come after a
   passing run with no checks disabled.
4. `release.yml` attaches `esp-panel-m5stack-basic.{factory,ota}.bin`; `pages.yml` then deploys the installer from
   `main` (the `github-pages` environment only accepts `main`). A failed Pages deploy can be rerun by hand:
   `gh workflow run pages.yml --ref main`.

Releases, pushes and PRs to other repos are the maintainer's call: ask first.

## Secrets and local files

Never print, commit or paste the contents of `.ha.env` (HA URL and token) or `esphome/secrets.yaml` (API key,
Wi-Fi). Both are gitignored. Example configs and anything published (devices.esphome.io pages, docs) must not
contain `!secret` values, passwords or static IPs. If mDNS (`<node>.local`) doesn't resolve, flash with
`esphome upload … --device <ip>`.

## Open outside work

- HACS default listing: [hacs/default#15794](https://github.com/hacs/default/pull/15794)
- devices.esphome.io page: [esphome/devices.esphome.io#2086](https://github.com/esphome/devices.esphome.io/pull/2086)
- Core2 board and touch add-on: never run on real hardware; see the README's Touch boards section for the risks.

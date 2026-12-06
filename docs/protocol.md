# ESP Panel protocol — v2

Transport is the ESPHome native API. All payloads are UTF-8 JSON and carry `"v": 2`.
The device ignores unknown fields. Keep a `set_page` payload under **2 KB** (the
M5Stack Basic has no PSRAM; the firmware logs a warning above 2048 bytes).

v2 replaces v1's row pages with **tile menus**. The two versions don't mix:
v2 firmware rejects v1 payloads, and the v2 integration ignores v1 devices
(and raises a repair issue).

## Model

The panel shows a tree of **menus**. A menu's **tiles** are entities or
submenus; every submenu starts with a Back tile. The device shows `tiles`
tiles at a time (6 for 3×2, 9 for 3×3), so HA splits each menu into
**screens**, numbers them depth-first from the root (screen 0), and sends
them. The device does all navigation itself:

| Input | Device |
|---|---|
| A / C click | Focus the previous / next tile. Past either end of the screen: the previous / next screen of the same menu (wrapping), focus on its last / first tile. A single-screen menu wraps the focus |
| A / C hold, repeat | The same, every `ep_repeat_interval` while held |
| B click | Menu tile: open its `go` screen. Back tile: go `up`. Tile with `act`: send `press`. Otherwise nothing |
| B hold | Go `up` (no-op on the root). On a screen that never arrived: go to screen 0 |
| Any click while a message is shown | Dismiss the message (and nothing else) |

Every screen change sends a `page` event. A screen the device hasn't cached
shows "Loading…" until HA sends it.

## HA → device (ESPHome API actions)

HA exposes each action as `esphome.<node_name>_<action>`; dashes in the node name
become underscores (`garage-panel` → `esphome.garage_panel_set_page`).

### `set_page(payload: string)`

One screen:

```json
{
  "v": 2,
  "id": 1,
  "count": 4,
  "title": "Garage",
  "page": 0, "pages": 2, "prev": 2, "next": 2,
  "up": 0, "up_focus": 0,
  "tiles": [
    { "back": true, "label": "Back", "icon": "back" },
    { "label": "Workshop", "icon": "folder", "go": 3 },
    { "id": "light.garage", "label": "Lights", "value": "On", "color": "warn", "level": 60, "icon": "bulb", "act": "Toggle" },
    { "id": "sensor.freezer", "label": "Freezer", "value": "-18.2", "unit": "°C", "icon": "temp" }
  ],
  "show": true,
  "reset": true
}
```

| Field | Type | Notes |
|---|---|---|
| `v` | int | Must be `2`, otherwise the payload is rejected |
| `id` | int | Screen id, `0 ≤ id < count`. Otherwise rejected |
| `count` | int | Screens in the whole tree. Cached screens with `id ≥ count` are dropped |
| `title` | string | Menu title. The device shortens it to fit |
| `page`, `pages` | int | Position of this screen in its menu. The title bar shows `page+1/pages` when `pages > 1` |
| `prev`, `next` | int | Screens A/C page to at the edges. Default `-1` = none |
| `up`, `up_focus` | int | Where Back / hold B go, and which tile gets the focus there. `up: -1` on the root |
| `tiles[]` | array | Up to `tiles` per screen (from `ready`); extra tiles are dropped |
| `tiles[].label` | string | Shortened to the tile width; shown in full in the footer while focused |
| `tiles[].value`, `unit` | string? | Pre-formatted by HA. Unit appended (no space for `%` and `°…`) |
| `tiles[].color` | `ok` \| `warn` \| `alert` \| `muted` \| null | Value colour; `warn` and `alert` also tint the tile |
| `tiles[].level` | int 0–100? | Bar along the bottom of the tile |
| `tiles[].glyph` | string? | Since 2.1: any [Material Design Icons](https://pictogrammers.com/library/mdi/) 7.4.47 icon, as its hex codepoint (`"F0335"`). Wins over `icon`. 2.0 firmware ignores it |
| `tiles[].icon` | string? | One of the built-in names below; the fallback for 2.0 firmware. Unknown = no icon (menus fall back to `folder`) |
| `tiles[].id` | string? | Sent back in `press` events. HA uses the entity id |
| `tiles[].act` | string? | B's footer hint, e.g. `Toggle`, `Run`, `Press`, `Lock`. Without it B does nothing on this tile |
| `tiles[].go` | int? | Makes it a menu tile: B opens screen `go` |
| `tiles[].back` | bool? | Makes it a Back tile: B goes `up` |
| `show` | bool? | Navigate to this screen (focus `focus`, default 0). If it's already shown, it's just redrawn. Default `false`: only cache it (and redraw if it's the current screen) |
| `focus` | int? | With `show`: tile to focus |
| `reset` | bool? | Clear the screen cache before storing this screen |

Built-in icon names: `bulb door garage window lock unlock temp humidity fan power plug flash
play scene button blinds speaker tv motion person alarm vacuum bell info folder
back home sofa bed kitchen bath office car garden cog`.

**Cache.** The device keeps the last `cache` screens it received or showed
(least recently used goes first; the current screen is never dropped). An
update for the current screen keeps the focus (clamped).

**What HA sends.** On `ready` (and when the menus change), HA sends every
screen when the tree fits the cache (the first with `reset`, the current one
last with `show`), otherwise only the current screen (with `reset` and
`show`). When an entity changes, HA resends the screens that show it; without
a full cache, only the current one. On a `page` event without a full cache,
HA sends that screen.

### `show_message(title: string, body: string, seconds: int)`

Full-screen overlay. Disappears after `seconds` (≤ 0 means 5 s) or on any
button click; the current screen is drawn again afterwards. A new message
replaces the old one and restarts the timer.

### `set_backlight(level: int)`

0–100. `0` turns the backlight off. The backlight is also an ESPHome `light`
entity, which is usually the better way to control it.

## Device → HA: `esphome.esp_panel` event

ESPHome event data values are always strings; the integration casts them.

```json
{ "v": "2", "panel": "garage-panel", "type": "ready", "cache": "24", "tiles": "6", "index": "" }
{ "v": "2", "panel": "garage-panel", "type": "page", "index": "3" }
{ "v": "2", "panel": "garage-panel", "type": "press", "tile": "light.garage", "index": "1" }
{ "v": "2", "panel": "garage-panel", "button": "A", "action": "click" }
```

| Field | Values |
|---|---|
| `v` | `"2"` |
| `panel` | ESPHome node name (`${name}` substitution) |
| `type` | `ready`: sent 1 s after an API client connects, then every 10 s (`ep_ready_retry`) until a valid `set_page` arrives. `page`: the device moved to screen `index`. `press`: B (or a tap) on a tile with `act` |
| `cache` | With `ready`: screens the device caches (`ep_cache_pages`, default 24) |
| `tiles` | With `ready`: tiles per screen (`ep_tile_cols × ep_tile_rows`) |
| `index` | With `ready`: screen shown before the reconnect, or `""` after boot. With `page`/`press`: the screen |
| `tile` | With `press`: the tile's `id` |
| `button`, `action` | Raw button events, sent in addition to the device's own handling, for automations. `click`: press shorter than 400 ms, sent on release. `hold`: once, 500 ms after press. `repeat`: every 250 ms while still held. `release`: on release after a `hold`. A press between 400 and 500 ms produces no event; a hold never produces a `click` |

The integration acts on `press` only for entities on one of the panel's menus:
`homeassistant.toggle` for toggleable domains, `scene.turn_on` /
`script.turn_on`, `button.press` / `input_button.press`, and `lock.lock` for an
unlocked lock. It never unlocks.

The ESPHome config entry in HA must have **"Allow the device to perform Home
Assistant actions"** enabled, otherwise HA drops these events.

## Title bar climate (add-ons)

The core has globals `hdr_temp`, `hdr_hum` (float, `NAN` = no reading) and
`hdr_show`. When `hdr_show` is true and a reading exists, the title bar shows
`21.9°  48%` on every screen. `addons/m5stack-btc-base.yaml` feeds them from
the SHT30 and adds the **Header climate** switch. Other sensor add-ons can do
the same.

## Touch boards (experimental)

Boards with a touchscreen (`boards/m5stack-core2.yaml` plus `addons/touch.yaml`)
map each touch to one target, chosen on press and kept until release:

| Where | Result |
|---|---|
| A tile | Focus it. Released within 400 ms: activate it like B |
| Footer strip (the bottom `ep_footer_h` pixels) or the touch zones below the screen (Core2: y 240–279) | Button `A`, `B` or `C` by thirds of the width, with the same click/hold/repeat/release behaviour and events as physical buttons |
| Title bar, gaps, empty grid cells | Nothing |
| Anything except the footer while a message is up, or with no screen | Nothing |

## Device states

| State | Screen |
|---|---|
| Booted, no API client | "Connecting…" plus a red disconnected icon |
| API connected, no screen yet | "Waiting for Home Assistant…" |
| Navigated to a screen that isn't cached | "Loading…" |
| Screen shown | Title bar, tiles, footer (‹ and › at the edges; between them B's action and the focused tile's full label). A red disconnected icon appears in the title bar while the API is down; navigation through cached screens keeps working |
| `show_message` active | The message overlay |

## Testing from HA Developer tools

Developer tools → Actions → `esphome.<node>_set_page`, YAML mode:

```yaml
action: esphome.esp_panel_dev_set_page
data:
  payload: >-
    {"v":2,"id":0,"count":1,"title":"Test","show":true,"reset":true,
     "tiles":[{"label":"Lights","value":"On","color":"warn","level":60,"icon":"bulb","id":"light.x","act":"Toggle"},
              {"label":"Door","value":"Closed","color":"ok","icon":"door"},
              {"label":"Temp","value":"4.5","unit":"°C","icon":"temp"}]}
```

```yaml
action: esphome.esp_panel_dev_show_message
data:
  title: Doorbell
  body: Someone is at the front door.
  seconds: 5
```

Watch events: Developer tools → Events → listen to `esphome.esp_panel`.

# ESP Panel protocol — v1

Transport is the ESPHome native API. All payloads are UTF-8 JSON and carry `"v": 1`.
The device ignores unknown fields. Keep a `set_page` payload under **2 KB** (the
M5Stack Basic has no PSRAM; the firmware logs a warning above 2048 bytes).

## HA → device (ESPHome API actions)

HA exposes each action as `esphome.<node_name>_<action>`; dashes in the node name
become underscores (`garage-panel` → `esphome.garage_panel_set_page`).

### `set_page(payload: string)`

```json
{
  "v": 1,
  "title": "Garage",
  "index": 0,
  "count": 3,
  "rows": [
    { "id": "light.garage", "label": "Lights", "value": "On", "color": "warn", "level": 60, "icon": "bulb" },
    { "label": "Door",   "value": "Closed", "color": "ok", "icon": "door" },
    { "label": "Temp",   "value": "4.5",    "unit": "°C", "icon": "temp" }
  ],
  "hints": { "a": "<", "b": "Toggle", "c": ">" },
  "notice": null
}
```

| Field | Type | Notes |
|---|---|---|
| `v` | int | Must be `1`, otherwise the payload is rejected |
| `title` | string | ≤ 24 chars (HA truncates; device clips) |
| `index`, `count` | int | Title bar shows `index+1/count` when `count > 1` |
| `rows[]` | array | Up to 6 on 320×240 (`ep_max_rows`). Extra rows are dropped |
| `rows[].id` | string? | Optional. Sent back as `row` in `TOUCH` events. The integration uses the row's entity_id. Rows without one are reported by index (`"0"`…) |
| `rows[].label` | string | Required. Clipped to 14 chars |
| `rows[].value` | string | Pre-formatted by HA. Clipped to 10 chars |
| `rows[].unit` | string? | Appended after the value (no space for `%` and `°…`) |
| `rows[].color` | `ok` \| `warn` \| `alert` \| `muted` \| null | Mapped to the palette substitutions |
| `rows[].level` | int 0–100? | Draws a bulb and a level bar left of the value |
| `rows[].icon` | string? | `bulb`, `door`, `lock`, `temp`, `fan`, `none`. Unknown = no icon |
| `hints` | object? | `a`, `b`, `c` footer labels over the buttons. Missing/null = nothing |
| `notice` | string? | One-line banner under the title bar |
| `cache` | bool? | HA keeps every page on the device (device-side paging, below). Default `false` |
| `show` | bool? | Draw this page now. `false` = only store it in the page cache. Default `true` |

### Device-side paging

For instant A/C page changes, the device can hold every page:

1. The `ready` event reports `cache`, how many pages the device can store (`ep_cache_pages`, default 12).
2. If the panel has at most that many pages, HA sends **every** page with `"cache": true`.
   Only the current page has `"show": true`; HA sends it last.
3. On an A/C click the device draws the next or previous cached page itself and sends
   `{type: "page", index}` instead of a `click`. HA follows without sending anything back.
4. When an entity changes, HA resends only the pages that show it (`show: false` unless current).
5. Any `set_page` without `"cache": true` clears the cache, and clicks go to HA again.
   Older firmware ignores the extra fields, and older integrations never set `cache`,
   so both mixes keep working.

### `show_message(title: string, body: string, seconds: int)`

Full-screen overlay. Disappears after `seconds` (≤ 0 means 5 s); the current page
is drawn again afterwards. A new message replaces the old one and restarts the timer.

### `set_backlight(level: int)`

0–100. `0` turns the backlight off. The backlight is also an ESPHome `light`
entity, which is usually the better way to control it.

## Device → HA: `esphome.esp_panel` event

ESPHome event data values are always strings; the integration casts them.

```json
{ "v": "1", "panel": "garage-panel", "type": "ready", "cache": "12", "index": "" }
{ "v": "1", "panel": "garage-panel", "type": "page", "index": "1" }
{ "v": "1", "panel": "garage-panel", "button": "A", "action": "click" }
{ "v": "1", "panel": "garage-panel", "button": "TOUCH", "action": "click", "row": "light.garage", "x": "160", "y": "56" }
```

| Field | Values |
|---|---|
| `v` | `"1"` |
| `panel` | ESPHome node name (`${name}` substitution) |
| `type` | `ready`: sent 1 s after an API client connects, then every 10 s (`ep_ready_retry`) until a valid `set_page` arrives. HA answers with `set_page`. `page`: the device switched page itself (device-side paging) |
| `cache` | With `ready`: pages the device can cache, e.g. `"12"` |
| `index` | With `ready`: page shown before the reconnect, or `""` after boot. With `page`: the new page index |
| `button` | `A`, `B`, `C`, or `TOUCH` (touch boards, see below) |
| `action` | `click`: press shorter than 400 ms, sent on release. `hold`: once, 500 ms after press. `repeat`: every 300 ms while still held after `hold`. `release`: on release after a `hold`. `TOUCH` only uses `click` and `hold` |
| `row` | `TOUCH` only: the touched row's `rows[].id`, or its index if it has no id |
| `x`, `y` | `TOUCH` only: press position in screen pixels (0,0 = top left) |

A press between 400 and 500 ms produces no event. A hold never produces a `click`.

### Touch boards (experimental)

Boards with a touchscreen (`boards/m5stack-core2.yaml` plus `addons/touch.yaml`)
map each touch to one target, chosen on press and kept until release:

| Where | Result |
|---|---|
| A page row | `TOUCH` event with that row's `row`, `x`, `y`: `click` (released within 400 ms) or `hold` (once, at 500 ms). No `repeat` or `release` |
| Footer strip (y ≥ 216, under the hint labels) or the touch zones below the screen (Core2: y 240–279) | Button `A`, `B` or `C` by thirds of the width. Same `click`/`hold`/`repeat`/`release` events as physical buttons |
| Title bar, notice banner, empty space below the last row | Nothing |
| Anything except the footer while `show_message` is up, or before the first page | Nothing |

The integration toggles the touched row's entity on `click` if its domain is
toggleable (the same list B uses) and ignores everything else, including `hold`.
It only acts on entities that are on one of the panel's pages.

The ESPHome config entry in HA must have **"Allow the device to perform Home
Assistant actions"** enabled, otherwise HA drops these events.

## Device states

| State | Screen |
|---|---|
| Booted, no API client | "Connecting…" plus a red disconnected icon |
| API connected, no page yet | "Waiting for Home Assistant…" |
| Page received | The page. A red disconnected icon appears in the title bar while the API is down; the last page stays on screen |
| `show_message` active | The message overlay |

## Testing from HA Developer tools

Developer tools → Actions → `esphome.<node>_set_page`, YAML mode:

```yaml
action: esphome.esp_panel_dev_set_page
data:
  payload: >-
    {"v":1,"title":"Garage","index":0,"count":3,
     "rows":[{"label":"Lights","value":"On","color":"warn","level":60,"icon":"bulb"},
             {"label":"Door","value":"Closed","color":"ok","icon":"door"},
             {"label":"Lock","value":"Unlocked","color":"alert","icon":"lock"},
             {"label":"Temp","value":"4.5","unit":"°C","icon":"temp"},
             {"label":"Fan","value":"Off","color":"muted","icon":"fan","level":0}],
     "hints":{"a":"<","b":"Toggle","c":">"},"notice":"Test notice"}
```

```yaml
action: esphome.esp_panel_dev_show_message
data:
  title: Doorbell
  body: Someone is at the front door.
  seconds: 5
```

Watch button events: Developer tools → Events → listen to `esphome.esp_panel`.

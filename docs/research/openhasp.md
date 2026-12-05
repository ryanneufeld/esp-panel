# openHASP vs ESP Panel (researched 2026-12-05)

**Decision: keep ESP Panel; borrow ideas. An openHASP output target is a possible later stretch goal.**

## Findings

- **Hardware:** openHASP has no official M5Stack Basic/Gray/Fire build (only Core2 and Tough).
  Core2 touch buttons are unsupported (issue #545 closed). Non-PSRAM ESP32 runs, but TrueType
  fonts want PSRAM.
- **Physical buttons:** GPIO inputs publish `down`/`up`/`long`/`release` over MQTT, with no repeat.
  Page navigation from GPIO needs an HA automation. GPIO presses don't reset idle.
- **Architecture:** MQTT only, with its own firmware (not ESPHome). Pages are `pages.jsonl` LVGL
  objects with absolute positions. The HA custom component maps entities to objects in YAML only:
  no UI editor and no dashboard import.
- **Maintenance:** last published release 0.7.0-rc13 (2024-08), master active through 2026-11,
  LVGL v7 fork. Custom component 0.7.9 (2026-03).

| Goal | openHASP | ESP Panel |
|---|---|---|
| Flash once | yes | yes |
| Edit without YAML | no | yes |
| Pages from a dashboard | no | yes |
| ESPHome native API | no (MQTT) | yes |
| Button-first UX | weak | core |
| M5Stack Basic | no official build | target |

openHASP is better for rich touch UIs (sliders, arcs, images), pixel layout, themes,
broad hardware and idle/backlight handling.

## Ideas to borrow

1. Idle/backlight stages (dim, then off) with wake on any button press.
2. Shared header/footer ("page 0") so payloads carry only rows.
3. Partial updates (`set_row`) instead of resending whole pages.
4. Device-side page switching. **Done in v1.1.**
5. Leave protocol room for touch widget types.

## Sources

- https://github.com/HASwitchPlate/openHASP (releases, CHANGELOG, `user_setups/esp32/m5stack_core2.ini`, issues #48, #545)
- https://github.com/HASwitchPlate/openHASP-docs (0.7.0: hardware, firmware, memory, GPIO, pages, HA how-to); rendered at https://www.openhasp.com/
- https://github.com/HASwitchPlate/openHASP-custom-component (manifest, services, config flow)

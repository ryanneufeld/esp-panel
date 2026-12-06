"""Drive the host build of the ESP Panel firmware over the ESPHome API.

Checks protocol v2 end to end without hardware:
  - `ready` event after connect (cache size, tiles per screen)
  - `set_page` screens (BMP snapshots for visual review)
  - focus movement, automatic paging, submenus, Back tile, hold B = back
  - `page` and `press` events, raw button events
  - screen cache: loading state, reset
  - `show_message` overlay, timeout and dismiss
  - touch (addons/touch.yaml, via `sim_touch`): tile taps, footer zones

Usage:
  esphome compile tests/firmware/host-test.yaml
  python tests/firmware/run_host_test.py [--out DIR]

  # 3x3 grid, snapshots only:
  esphome compile tests/firmware/host-test-9.yaml
  python tests/firmware/run_host_test.py --grid9

Needs `aioesphomeapi` (installed with esphome).
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
from pathlib import Path
import subprocess
import sys

from aioesphomeapi import APIClient, HomeassistantServiceCall

HERE = Path(__file__).resolve().parent
BUILD = HERE / ".esphome/build/{0}/.pioenvs/{0}/program"
EVENT = "esphome.esp_panel"

# Screen ids: 0 = root, 1-2 = Garage (two pages), 3 = Climate, 4 = never sent.
COUNT = 5


def screen(sid: int, **fields) -> dict:
    return {"v": 2, "id": sid, "count": COUNT, **fields}


ROOT = screen(
    0,
    title="Home",
    tiles=[
        {"label": "Garage", "icon": "garage", "go": 1},
        {"label": "Climate", "icon": "temp", "go": 3},
        {"label": "Porch light", "value": "On", "color": "warn", "level": 60, "icon": "bulb",
         "id": "light.porch", "act": "Toggle"},
        {"label": "Front door lock", "value": "Unlocked", "color": "alert", "icon": "unlock",
         "id": "lock.front", "act": "Lock"},
        {"label": "Office", "icon": "office", "go": 4},
        # glyph (any MDI icon, 2.1+) wins over the built-in icon name
        {"label": "Outside", "value": "-4.5", "unit": "°C", "icon": "temp", "glyph": "F0598",
         "id": "sensor.outside"},
        {"label": "Seventh tile", "value": "dropped"},
    ],
    future_field={"ignored": True},
)
GARAGE_1 = screen(
    1, title="Garage", page=0, pages=2, prev=2, next=2, up=0, up_focus=0,
    tiles=[
        {"back": True, "label": "Back", "icon": "back"},
        {"label": "Lights", "value": "On", "color": "warn", "level": 100, "icon": "bulb",
         "id": "light.garage", "act": "Toggle"},
        {"label": "Garage door", "value": "Closed", "color": "ok", "icon": "garage",
         "id": "cover.garage", "act": "Toggle"},
        {"label": "Freezer temperature", "value": "-18.2", "unit": "°C", "glyph": "F0769"},
        {"label": "Fan", "value": "Off", "color": "ok", "icon": "fan", "level": 0,
         "id": "fan.garage", "act": "Toggle"},
        {"label": "Power", "value": "1234.5678", "unit": "W", "icon": "flash"},
    ],
)
GARAGE_2 = screen(
    2, title="Garage", page=1, pages=2, prev=1, next=1, up=0, up_focus=0,
    tiles=[
        {"label": "Motion", "value": "Clear", "color": "ok", "icon": "motion"},
        {"label": "Sensor", "value": "—", "color": "muted"},
    ],
)
CLIMATE = screen(
    3, title="Climate", up=0, up_focus=1,
    tiles=[
        {"back": True, "label": "Back", "icon": "back"},
        {"label": "Living room", "value": "21.5", "unit": "°C", "icon": "temp"},
        {"label": "Humidity", "value": "48", "unit": "%", "icon": "humidity"},
    ],
)


class Failure(Exception):
    pass


async def main(out: Path, grid9: bool) -> int:
    out.mkdir(parents=True, exist_ok=True)
    for old in out.glob("*.bmp"):
        old.unlink()
    name = "esp-panel-test-9" if grid9 else "esp-panel-test"
    env = {**os.environ, "ESPHOME_SNAPSHOT_DIR": str(out)}
    log = (out / "device.log").open("w")
    proc = subprocess.Popen(
        [str(BUILD).format(name)], env=env, stdout=log, stderr=subprocess.STDOUT
    )
    try:
        return await run(out, name, grid9)
    finally:
        proc.terminate()
        proc.wait(timeout=5)


async def run(out: Path, panel: str, grid9: bool) -> int:
    cli = APIClient("127.0.0.1", 6053, None)
    for _ in range(50):
        try:
            await cli.connect(login=True)
            break
        except Exception:  # noqa: BLE001 - device still booting
            await asyncio.sleep(0.2)
    else:
        raise Failure("could not connect to host firmware")

    events: list[dict[str, str]] = []

    def on_call(call: HomeassistantServiceCall) -> None:
        if call.is_event and call.service == EVENT:
            events.append(dict(call.data))

    cli.subscribe_service_calls(on_call)
    _, services = await cli.list_entities_services()
    svc = {s.name: s for s in services}

    async def call(name: str, **data) -> None:
        await cli.execute_service(svc[name], data)

    async def send(payload: dict, **extra) -> None:
        await call("set_page", payload=json.dumps({**payload, **extra}))

    async def snap(name: str) -> None:
        await asyncio.sleep(0.3)
        await call("snapshot", filename=name)
        await asyncio.sleep(0.3)

    failures: list[str] = []

    def check(cond: bool, msg: str) -> None:
        print(("PASS " if cond else "FAIL ") + msg)
        if not cond:
            failures.append(msg)

    def ev(kind: str, **data) -> dict[str, str]:
        return {"v": "2", "panel": panel, "type": kind, **data}

    def nav_events() -> list[dict[str, str]]:
        return [e for e in events if "type" in e]

    async def press(btn: str, seconds: float = 0.15) -> list[str]:
        events.clear()
        await call("sim_button", btn=btn, pressed=True)
        await asyncio.sleep(seconds)
        await call("sim_button", btn=btn, pressed=False)
        await asyncio.sleep(0.4)
        return [e.get("action") for e in events if e.get("button") == btn]

    # ready ---------------------------------------------------------------
    # ready comes 1 s after connect, then every 10 s until a screen arrives.
    for _ in range(120):
        if any(e.get("type") == "ready" for e in events):
            break
        await asyncio.sleep(0.1)
    tiles = "9" if grid9 else "6"
    check(
        ev("ready", cache="24", tiles=tiles, index="") in events,
        f"ready event after connect (got {events})",
    )
    await snap("01-waiting")

    if grid9:
        nine = {
            **ROOT,
            "tiles": ROOT["tiles"][:6]
            + [
                {"label": "Kitchen", "icon": "kitchen", "go": 3},
                {"label": "Bedroom", "value": "Off", "color": "ok", "icon": "bulb", "level": 0},
                {"label": "Washer", "value": "Running", "icon": "power"},
            ],
        }
        for s in (CLIMATE, GARAGE_1, GARAGE_2):
            await send(s)
        await send(nine, show=True, reset=False)
        await snap("02-grid9-root")
        await press("C")
        await press("C")
        await snap("03-grid9-focus")
        await send(GARAGE_1, show=True)
        await snap("04-grid9-garage")
        return await finish(cli, out, failures)

    # screens, focus, paging ---------------------------------------------
    for s in (GARAGE_1, GARAGE_2, CLIMATE):
        await send(s)
    await snap("01b-still-waiting")  # screens without show are only cached
    await send(ROOT, show=True)
    await snap("02-root")

    got = await press("C")
    check(got == ["click"], f"raw C click event still sent (got {got})")
    check(nav_events() == [], f"focus move inside a screen sends no page event (got {nav_events()})")
    await press("C")
    await snap("03-root-focus-2")
    for _ in range(4):
        await press("C")
    check(nav_events() == [], "C wraps inside a single-page menu without events")
    await press("A")  # focus 0 -> last (5)
    await press("A")  # 4
    await snap("04-root-focus-4")

    await send(ROOT, show=True, focus=0)  # same screen: an update keeps the focus
    await snap("05-root-update-keeps-focus")

    await press("A")
    await press("A")
    await press("A")  # focus 1 (Climate)
    await press("A")  # focus 0 (Garage)
    await press("B")
    check(nav_events() == [ev("page", index="1")], f"B on a menu tile opens it (got {nav_events()})")
    await snap("06-garage-1-back-focused")

    await press("C")  # Lights
    await press("B")
    check(
        nav_events() == [ev("press", tile="light.garage", index="1")],
        f"B on an entity tile -> press event (got {nav_events()})",
    )
    await press("C")
    await press("C")  # Freezer: no act
    await press("B")
    check(nav_events() == [], f"B on a display-only tile does nothing (got {nav_events()})")
    await press("C")
    await press("C")  # Power (last)
    await press("C")
    check(nav_events() == [ev("page", index="2")], f"C past the last tile pages on (got {nav_events()})")
    await snap("07-garage-2")
    await press("A")
    check(nav_events() == [ev("page", index="1")], f"A before the first tile pages back (got {nav_events()})")
    await snap("08-garage-1-last-focused")

    got = await press("B", 0.65)
    check(got == ["hold", "release"], f"raw B hold/release events (got {got})")
    check(nav_events() == [ev("page", index="0")], f"hold B goes back (got {nav_events()})")
    await snap("09-root-after-back")

    await press("C")  # Climate
    await press("B")
    check(nav_events() == [ev("page", index="3")], f"open Climate (got {nav_events()})")
    await press("B")  # Back tile (focused on arrival)
    check(nav_events() == [ev("page", index="0")], f"Back tile returns to the parent (got {nav_events()})")
    await snap("10-root-focus-restored")  # up_focus 1: Climate focused

    # hold A/C: keep moving
    got = await press("C", 1.15)
    check(got == ["hold", "repeat", "repeat", "release"], f"C hold -> hold, repeat x2, release (got {got})")
    await snap("11-after-hold-c")  # focus 1 + 3 = 4

    # cache misses and reset -----------------------------------------------
    events.clear()
    await press("B")  # Office (go 4): never sent
    check(nav_events() == [ev("page", index="4")], f"uncached menu -> page event (got {nav_events()})")
    await snap("12-loading")
    await press("C")
    check(nav_events() == [], "buttons ignored while loading")
    await send(screen(4, title="Office", up=0, up_focus=4, tiles=[{"back": True}, {"label": "Desk", "value": "On"}]))
    await snap("13-office-arrived")
    await press("B", 0.8)
    check(nav_events() == [ev("page", index="0")], f"back from the late screen (got {nav_events()})")

    await send(ROOT, reset=True)  # cache now only has ROOT
    await press("A")
    await press("A")
    await press("A")
    await press("A")  # focus 0 (Garage)
    await press("B")
    await snap("14-after-reset-loading")
    check(nav_events() == [ev("page", index="1")], "after reset Garage is requested again")
    await press("B", 0.8)
    check(nav_events() == [ev("page", index="0")], f"hold B while loading -> root (got {nav_events()})")

    # bad payloads
    await call("set_page", payload='{"v": 1, "title": "Old protocol", "rows": []}')
    await call("set_page", payload="not json")
    await call("set_page", payload=json.dumps(screen(9, title="Out of range")))
    await snap("15-after-bad-payloads")  # must still show the root

    events.clear()
    await asyncio.sleep(11)  # past ep_ready_retry: a valid screen was received
    check(not any(e.get("type") == "ready" for e in events), "no ready retry once a screen arrived")

    # show_message ----------------------------------------------------------
    await call(
        "show_message",
        title="Doorbell",
        body="Someone is at the front door. This body is long enough to wrap onto several lines.",
        seconds=2,
    )
    await snap("16-message")
    await asyncio.sleep(2.5)
    await snap("17-after-message")
    await call("show_message", title="Hi", body="Dismiss me", seconds=30)
    await press("C")
    await snap("18-message-dismissed")
    check(nav_events() == [], "a click on a message only dismisses it")

    # title bar climate (addons/m5stack-btc-base.yaml feeds these) ----------
    await send(GARAGE_1, show=True)
    await call("sim_header", temp=21.94, hum=48.4, show=True)
    await snap("18b-header-climate")
    await call("sim_header", temp=21.94, hum=48.4, show=False)
    await snap("18c-header-climate-off")
    await send(ROOT, show=True)

    # touch -----------------------------------------------------------------
    # Grid: title 0-29, tiles from y 34, 101x88, gap 4; footer from y 218.
    async def touch(x: int, y: int, seconds: float = 0.15) -> list[dict[str, str]]:
        events.clear()
        await call("sim_touch", x=x, y=y, pressed=True)
        await asyncio.sleep(seconds)
        await call("sim_touch", x=x, y=y, pressed=False)
        await asyncio.sleep(0.4)
        return list(events)

    for s in (GARAGE_1, GARAGE_2, CLIMATE):  # cleared by the reset above
        await send(s)
    got = await touch(160, 80)  # tile 1: Climate
    check([e for e in got if "type" in e] == [ev("page", index="3")], f"tap a menu tile opens it (got {got})")
    got = await touch(50, 80)  # Back
    check([e for e in got if "type" in e] == [ev("page", index="0")], f"tap Back (got {got})")
    got = await touch(50, 170)  # tile 3: lock
    check(
        [e for e in got if "type" in e] == [ev("press", tile="lock.front", index="0")],
        f"tap an entity tile -> press (got {got})",
    )
    await snap("19-touch-focus")
    got = await touch(50, 170, 0.8)
    check(got == [], f"long touch on a tile does nothing (got {got})")
    got = await touch(160, 10)
    check(got == [], f"tap the title bar -> nothing (got {got})")
    got = await touch(106, 80)  # gap between tiles
    check(got == [], f"tap a gap -> nothing (got {got})")
    for x, y, btn in ((40, 260, "A"), (160, 225, "B"), (300, 279, "C")):
        got = [(e["button"], e["action"]) for e in await touch(x, y) if "button" in e]
        check(got == [(btn, "click")], f"tap zone ({x},{y}) -> {btn} click (got {got})")

    return await finish(cli, out, failures)


async def finish(cli: APIClient, out: Path, failures: list[str]) -> int:
    await cli.disconnect()
    print(f"\nSnapshots in {out}")
    print("FAILED" if failures else "ALL PASSED")
    return 1 if failures else 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, default=None)
    ap.add_argument("--grid9", action="store_true", help="3x3 build: snapshots only")
    args = ap.parse_args()
    out = args.out or HERE / ("snapshots-9" if args.grid9 else "snapshots")
    sys.exit(asyncio.run(main(out.resolve(), args.grid9)))

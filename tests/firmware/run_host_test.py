"""Drive the host build of the ESP Panel firmware over the ESPHome API.

Checks the v1 protocol end to end without hardware:
  - `ready` event after connect
  - `set_page` rendering (BMP snapshots for visual review)
  - `show_message` overlay and timeout
  - button click / hold / repeat / release events
  - touch (addons/touch.yaml, via `sim_touch`): row taps -> TOUCH events with
    rows[].id, footer zones -> A/B/C events

Usage:
  esphome compile tests/firmware/host-test.yaml
  python tests/firmware/run_host_test.py [--out DIR]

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
PROGRAM = HERE / ".esphome/build/esp-panel-test/.pioenvs/esp-panel-test/program"
EVENT = "esphome.esp_panel"
PANEL = "esp-panel-test"

PAGE_FULL = {
    "v": 1,
    "title": "Garage",
    "index": 0,
    "count": 3,
    "rows": [
        {"label": "Lights", "value": "On", "color": "warn", "level": 60, "icon": "bulb"},
        {"label": "Door", "value": "Closed", "color": "ok", "icon": "door"},
        {"label": "Front lock", "value": "Unlocked", "color": "alert", "icon": "lock"},
        {"label": "Temp", "value": "4.5", "unit": "°C", "icon": "temp"},
        {"label": "Fan", "value": "Off", "color": "muted", "icon": "fan", "level": 0},
        {"label": "Humidity", "value": "48", "unit": "%"},
        {"label": "Seventh row", "value": "dropped"},
    ],
    "hints": {"a": "<", "b": "Toggle", "c": ">"},
    "notice": None,
    "future_field": {"ignored": True},
}

PAGE_NOTICE = {
    "v": 1,
    "title": "A very long page title that must be clipped",
    "index": 2,
    "count": 12,
    "rows": [
        {"label": "Kitchen ceiling light", "value": "On", "color": "warn", "level": 100, "icon": "bulb"},
        {"label": "Hallway", "value": "Off", "color": "ok", "level": 0},
        {"label": "Sensor", "value": "—", "color": "muted"},
        {"label": "Power", "value": "1234567890123", "unit": "W"},
        {"label": "Garage door", "value": "Open", "color": "warn", "icon": "door"},
        {"label": "Smoke", "value": "Detected", "color": "alert"},
    ],
    "hints": {"a": "<", "b": None, "c": ">"},
    "notice": "Unavailable",
}


PAGE_TOUCH = {
    "v": 1,
    "title": "Touch",
    "index": 0,
    "count": 2,
    "rows": [
        {"id": "light.garage", "label": "Garage", "value": "On", "color": "warn", "level": 60, "icon": "bulb"},
        {"id": "switch.fan", "label": "Fan", "value": "Off", "color": "ok", "icon": "fan"},
        {"label": "No id", "value": "1"},
    ],
    "hints": {"a": "<", "b": "Toggle", "c": ">"},
    "notice": None,
}


class Failure(Exception):
    pass


async def main(out: Path) -> int:
    out.mkdir(parents=True, exist_ok=True)
    for old in out.glob("*.bmp"):
        old.unlink()
    env = {**os.environ, "ESPHOME_SNAPSHOT_DIR": str(out)}
    proc = subprocess.Popen(
        [str(PROGRAM)], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
    )
    try:
        return await run(out)
    finally:
        proc.terminate()
        proc.wait(timeout=5)


async def run(out: Path) -> int:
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

    async def snap(name: str) -> None:
        await asyncio.sleep(0.3)
        await call("snapshot", filename=name)
        await asyncio.sleep(0.3)

    failures: list[str] = []

    def check(cond: bool, msg: str) -> None:
        print(("PASS " if cond else "FAIL ") + msg)
        if not cond:
            failures.append(msg)

    # ready ---------------------------------------------------------------
    # ready comes 1 s after connect, then every 10 s until a page arrives.
    for _ in range(120):
        if any(e.get("type") == "ready" for e in events):
            break
        await asyncio.sleep(0.1)
    check(
        {"v": "1", "panel": PANEL, "type": "ready", "cache": "12", "index": ""} in events,
        f"ready event after connect (got {events})",
    )
    await snap("01-waiting")

    # set_page ------------------------------------------------------------
    await call("set_page", payload=json.dumps(PAGE_FULL))
    await snap("02-page-full")
    await call("set_page", payload=json.dumps(PAGE_NOTICE))
    await snap("03-page-notice-clipping")
    await call("set_page", payload='{"v": 2, "title": "Rejected"}')
    await snap("04-after-bad-version")  # must still show PAGE_NOTICE
    await call("set_page", payload="not json")
    events.clear()
    await asyncio.sleep(11)  # past ep_ready_retry: a valid page was received
    check(not any(e.get("type") == "ready" for e in events), "no ready retry once a page arrived")

    # show_message --------------------------------------------------------
    await call(
        "show_message",
        title="Doorbell",
        body="Someone is at the front door. This body is long enough to wrap onto several lines.",
        seconds=2,
    )
    await snap("05-message")
    await asyncio.sleep(2.5)
    await snap("06-after-message")

    # buttons -------------------------------------------------------------
    async def press(btn: str, seconds: float) -> list[dict[str, str]]:
        events.clear()
        await call("sim_button", btn=btn, pressed=True)
        await asyncio.sleep(seconds)
        await call("sim_button", btn=btn, pressed=False)
        await asyncio.sleep(0.4)
        return [e.get("action") for e in events if e.get("button") == btn]

    for btn in "ABC":
        got = await press(btn, 0.15)
        check(got == ["click"], f"{btn} short press -> click (got {got})")

    got = await press("A", 0.45)
    check(got == [], f"A 450 ms press -> nothing (got {got})")

    got = await press("C", 1.25)
    check(
        got == ["hold", "repeat", "repeat", "release"],
        f"C 1.25 s hold -> hold, repeat x2, release (got {got})",
    )
    sample = next(e for e in events if e.get("action") == "hold")
    check(
        sample == {"v": "1", "panel": PANEL, "button": "C", "action": "hold"},
        f"event payload shape (got {sample})",
    )

    # device-side paging ----------------------------------------------------
    def page(i: int, show: bool) -> str:
        return json.dumps({
            "v": 1, "title": f"Cached {i}", "index": i, "count": 3, "cache": True, "show": show,
            "rows": [{"label": "Page", "value": str(i + 1)}], "hints": {"a": "<", "c": ">"},
        })

    for i in (0, 1, 2):
        await call("set_page", payload=page(i, i == 0))
    await snap("07-cached-0")
    events.clear()
    await call("sim_button", btn="C", pressed=True)
    await asyncio.sleep(0.15)
    await call("sim_button", btn="C", pressed=False)
    await asyncio.sleep(0.4)
    check(events == [{"v": "1", "panel": PANEL, "type": "page", "index": "1"}],
          f"C click with full cache -> local page event (got {events})")
    await snap("08-cached-1-local")
    got = await press("A", 0.15)
    got = [e for e in events if e.get("type") == "page"]
    check(got == [{"v": "1", "panel": PANEL, "type": "page", "index": "0"}], f"A click -> page 0 (got {got})")
    got = await press("A", 0.15)
    got = [e for e in events if e.get("type") == "page"]
    check(got == [{"v": "1", "panel": PANEL, "type": "page", "index": "2"}], f"A click wraps -> page 2 (got {got})")

    # HA stops caching: clicks go back to HA
    await call("set_page", payload=json.dumps({**PAGE_FULL, "future_field": None}))
    got = await press("C", 0.15)
    check(got == ["click"], f"no cache -> C click goes to HA (got {got})")

    # touch ---------------------------------------------------------------
    # Layout without a notice: title 0-35, row i centred at 56 + 28 i (band
    # 42 + 28 i .. 70 + 28 i), footer strip from y 216, zones below y 240.
    async def touch(x: int, y: int, seconds: float) -> list[dict[str, str]]:
        events.clear()
        await call("sim_touch", x=x, y=y, pressed=True)
        await asyncio.sleep(seconds)
        await call("sim_touch", x=x, y=y, pressed=False)
        await asyncio.sleep(0.4)
        return [e for e in events if e.get("button")]

    def short(evs: list[dict[str, str]]) -> list[tuple[str, str, str | None]]:
        return [(e["button"], e["action"], e.get("row")) for e in evs]

    await call("set_page", payload=json.dumps(PAGE_TOUCH))
    await snap("07-page-touch")

    got = await touch(160, 56, 0.15)
    check(
        got == [{"v": "1", "panel": PANEL, "button": "TOUCH", "action": "click",
                 "row": "light.garage", "x": "160", "y": "56"}],
        f"tap row 0 -> TOUCH click with row id and x/y (got {got})",
    )
    got = short(await touch(20, 95, 0.15))
    check(got == [("TOUCH", "click", "switch.fan")], f"tap row 1 near its lower edge (got {got})")
    got = short(await touch(300, 112, 0.15))
    check(got == [("TOUCH", "click", "2")], f"row without id -> row index (got {got})")
    got = short(await touch(160, 56, 0.9))
    check(got == [("TOUCH", "hold", "light.garage")], f"hold row 0 -> one TOUCH hold (got {got})")
    got = short(await touch(160, 56, 0.45))
    check(got == [], f"row 450 ms press -> nothing (got {got})")
    got = short(await touch(160, 10, 0.15))
    check(got == [], f"tap title bar -> nothing (got {got})")
    got = short(await touch(160, 180, 0.15))
    check(got == [], f"tap below the last row -> nothing (got {got})")

    for x, y, btn in ((40, 260, "A"), (160, 250, "B"), (300, 279, "C"), (20, 225, "A"), (310, 230, "C")):
        got = short(await touch(x, y, 0.15))
        check(got == [(btn, "click", None)], f"tap zone ({x},{y}) -> {btn} click (got {got})")
    got = short(await touch(300, 260, 1.25))
    check(
        got == [("C", "hold", None), ("C", "repeat", None), ("C", "repeat", None), ("C", "release", None)],
        f"hold zone C 1.25 s -> hold, repeat x2, release (got {got})",
    )

    # With a notice, rows move down: row 0 centred at 70 (band 57..83), banner 36..55.
    await call("set_page", payload=json.dumps({**PAGE_TOUCH, "notice": "Unavailable"}))
    got = short(await touch(160, 60, 0.15))
    check(got == [("TOUCH", "click", "light.garage")], f"notice page: row 0 moved down (got {got})")
    got = short(await touch(160, 45, 0.15))
    check(got == [], f"notice page: tap banner -> nothing (got {got})")

    # Message overlay: rows ignored, zones still work.
    await call("show_message", title="Hi", body="Overlay", seconds=3)
    got = short(await touch(160, 60, 0.15))
    check(got == [], f"overlay: row tap ignored (got {got})")
    got = short(await touch(160, 260, 0.15))
    check(got == [("B", "click", None)], f"overlay: zone B still clicks (got {got})")

    await cli.disconnect()
    print(f"\nSnapshots in {out}")
    print("FAILED" if failures else "ALL PASSED")
    return 1 if failures else 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, default=HERE / "snapshots")
    args = ap.parse_args()
    sys.exit(asyncio.run(main(args.out.resolve())))

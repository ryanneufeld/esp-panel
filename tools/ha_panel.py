"""Small dev helper: talk to Home Assistant over its websocket API.

Reads HA_URL and HA_TOKEN from .ha.env (gitignored). Never prints the token.

  python tools/ha_panel.py listen [seconds]          # print esphome.esp_panel events
  python tools/ha_panel.py page <node> <json-file>   # call esphome.<node>_set_page
  python tools/ha_panel.py message <node> <title> <body> [seconds]
"""

from __future__ import annotations

import asyncio
import itertools
import json
from pathlib import Path
import sys

import aiohttp

ROOT = Path(__file__).resolve().parent.parent


def load_env() -> tuple[str, str]:
    env = {}
    for line in (ROOT / ".ha.env").read_text().splitlines():
        if "=" in line and not line.lstrip().startswith("#"):
            k, v = line.split("=", 1)
            env[k.strip()] = v.strip().strip('"')
    return env["HA_URL"].rstrip("/"), env["HA_TOKEN"]


async def connect(session: aiohttp.ClientSession):
    url, token = load_env()
    ws = await session.ws_connect(url.replace("http", "ws", 1) + "/api/websocket")
    await ws.receive_json()  # auth_required
    await ws.send_json({"type": "auth", "access_token": token})
    msg = await ws.receive_json()
    if msg["type"] != "auth_ok":
        raise SystemExit(f"auth failed: {msg.get('message')}")
    return ws


async def main(argv: list[str]) -> None:
    ids = itertools.count(1)
    async with aiohttp.ClientSession() as session:
        ws = await connect(session)
        cmd = argv[0] if argv else "listen"
        if cmd == "listen":
            seconds = float(argv[1]) if len(argv) > 1 else 30
            await ws.send_json(
                {"id": next(ids), "type": "subscribe_events", "event_type": "esphome.esp_panel"}
            )
            loop = asyncio.get_running_loop()
            end = loop.time() + seconds
            while (left := end - loop.time()) > 0:
                try:
                    msg = await ws.receive_json(timeout=left)
                except asyncio.TimeoutError:
                    break
                if msg.get("type") == "event":
                    ev = msg["event"]
                    print(ev["time_fired"], json.dumps(ev["data"]), flush=True)
            return
        if cmd == "page":
            node, path = argv[1], argv[2]
            service, data = f"{node}_set_page", {"payload": Path(path).read_text()}
        elif cmd == "message":
            node, title, body = argv[1], argv[2], argv[3]
            seconds = int(argv[4]) if len(argv) > 4 else 5
            service, data = f"{node}_show_message", {"title": title, "body": body, "seconds": seconds}
        else:
            raise SystemExit(__doc__)
        await ws.send_json(
            {"id": next(ids), "type": "call_service", "domain": "esphome", "service": service,
             "service_data": data}
        )
        res = await ws.receive_json()
        print("ok" if res.get("success") else f"error: {res.get('error')}")


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1:]))

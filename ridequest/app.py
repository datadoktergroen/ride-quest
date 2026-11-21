"""Entry point: hub loop + Bluetooth + local web UI on http://127.0.0.1:8777."""
from __future__ import annotations

import argparse
import asyncio
import logging
import subprocess
import sys
import webbrowser
from pathlib import Path

from aiohttp import web

from . import config as config_mod
from .hub import Hub

WEB = Path(__file__).parent / "web"


def build_app(hub: Hub, sim: dict | None) -> web.Application:
    app = web.Application()

    async def index(_r):
        return web.FileResponse(WEB / "index.html")

    async def state(r):
        if r.query.get("test") == "1":
            hub.ping_test_mode()
        return web.json_response(hub.snapshot())

    async def put_config(r):
        hub.update_config(await r.json())
        return web.json_response(hub.config)

    async def reset_config(_r):
        hub.update_config(config_mod.DEFAULTS)
        return web.json_response(hub.config)

    async def learn(_r):
        hub.learning, hub.learned = True, None
        return web.json_response({"ok": True})

    async def pause(r):
        hub.set_paused(bool((await r.json()).get("paused")))
        return web.json_response({"ok": True})

    async def gait_resync(_r):
        hub.resync_gait()
        return web.json_response({"ok": True})

    async def sim_power(r):
        if sim is None:
            raise web.HTTPNotFound()
        sim["watts"] = int((await r.json())["watts"])
        return web.json_response({"ok": True})

    async def sim_button(r):
        if sim is None:
            raise web.HTTPNotFound()
        body = await r.json()
        hub.on_button(body["button"], bool(body["down"]))
        return web.json_response({"ok": True})

    app.router.add_get("/", index)
    app.router.add_get("/api/state", state)
    app.router.add_post("/api/config", put_config)
    app.router.add_post("/api/config/reset", reset_config)
    app.router.add_post("/api/learn", learn)
    app.router.add_post("/api/pause", pause)
    app.router.add_post("/api/gait/resync", gait_resync)
    app.router.add_post("/api/sim/power", sim_power)
    app.router.add_post("/api/sim/button", sim_button)
    return app


async def _sim_trainer(hub: Hub, sim: dict):
    hub.trainer_attached("sim", "Simulated trainer", None)
    hub.controller_attached("sim", "Simulated Zwift Ride")
    hub.set_ble_status("Simulator mode — no Bluetooth")
    while True:
        hub.on_power(sim["watts"], 85 if sim["watts"] else 0)
        await asyncio.sleep(0.25)


async def amain(args):
    hub = Hub(config_mod.load(), dry_run=args.dry_run)
    sim = {"watts": 0} if args.sim else None
    tasks = [asyncio.create_task(hub.run())]
    if sim is not None:
        tasks.append(asyncio.create_task(_sim_trainer(hub, sim)))
    else:
        from .ble import BleManager
        tasks.append(asyncio.create_task(BleManager(hub).run()))

    runner = web.AppRunner(build_app(hub, sim))
    await runner.setup()
    await web.TCPSite(runner, "127.0.0.1", args.port).start()
    url = f"http://127.0.0.1:{args.port}"
    print(f"Ride Quest running — open {url}  (Ctrl+C to quit)")
    if not args.no_browser:
        webbrowser.open(url)
    bar = None
    if sys.platform == "darwin" and not args.no_menubar:
        bar = subprocess.Popen([sys.executable, "-m", "ridequest.menubar", "--port", str(args.port)])
    try:
        await asyncio.gather(*tasks)
    finally:
        hub.keys.release_all()
        if bar:
            bar.terminate()
        await runner.cleanup()


def main():
    ap = argparse.ArgumentParser(description="Ride your trainer to move in WoW.")
    ap.add_argument("--sim", action="store_true", help="no Bluetooth; fake trainer/controller from the UI")
    ap.add_argument("--dry-run", action="store_true", help="show keys in the UI but don't type them")
    ap.add_argument("--port", type=int, default=8777)
    ap.add_argument("--no-browser", action="store_true")
    ap.add_argument("--no-menubar", action="store_true", help="don't show watts in the macOS menu bar")
    ap.add_argument("-v", "--verbose", action="store_true")
    args = ap.parse_args()
    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO,
                        format="%(asctime)s %(name)s: %(message)s", datefmt="%H:%M:%S")
    logging.getLogger("aiohttp.access").setLevel(logging.WARNING)
    try:
        asyncio.run(amain(args))
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()

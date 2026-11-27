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
from . import export, wowmap, wowtrack
from .hub import Hub
from .strava import Strava, StravaError

WEB = Path(__file__).parent / "web"


def build_app(hub: Hub, sim: dict | None, port: int = 8777) -> web.Application:
    app = web.Application()
    strava = Strava()
    callback = f"http://127.0.0.1:{port}/strava/callback"

    def wow_folder() -> str:
        return hub.config.get("wow_folder", "")

    def route_for(ride: dict):
        log = wowtrack.load(wow_folder())
        if not log or not ride["samples"]:
            return None, None
        data, mtime = log
        return wowtrack.Route(data, ride["samples"][0][0], ride["samples"][-1][0]), mtime

    async def rides(_r):
        sv = wowtrack.saved_variables(wow_folder())
        return web.json_response({
            "current": hub.recorder.status(),
            "rides": hub.recorder.list(),
            "strava": strava.status(),
            "callback_domain": "localhost",
            "addon": {"installed": wowtrack.addon_installed(wow_folder()),
                      "log_updated": sv.stat().st_mtime if sv else None},
        })

    async def finish_ride(_r):
        ride = hub.recorder.finish()
        return web.json_response({"ok": True, "saved": ride["id"] if ride else None})

    async def ride_preview(r):
        try:
            ride = hub.recorder.load(r.match_info["id"])
        except KeyError:
            raise web.HTTPNotFound()
        route, mtime = route_for(ride)
        warnings = []
        end = ride["samples"][-1][0] if ride["samples"] else 0
        if route and route.points:
            pass
        elif not wowtrack.addon_installed(wow_folder()):
            warnings.append("The Ride Quest WoW addon isn't installed, so there is no map.")
        else:
            if mtime is None or mtime < end:
                warnings.append("No route yet: type /reload in WoW (or log out) so WoW writes the addon's log, then reopen this.")
            else:
                warnings.append("The WoW log has no positions for this ride's time.")
        return web.json_response({
            "id": ride["id"], "summary": export.summarize(ride), "strava": ride.get("strava"),
            "name": export.title(ride, route), "description": export.description(ride, route),
            "wow": route.stats() if route else None, "track": route.track() if route else [],
            "warnings": warnings,
        })

    async def ride_post(r):
        ride_id = r.match_info["id"]
        if hub.recorder.current and hub.recorder.current["id"] == ride_id:
            return web.json_response({"error": "Finish the ride first."}, status=400)
        try:
            ride = hub.recorder.load(ride_id)
        except KeyError:
            raise web.HTTPNotFound()
        body = await r.json()
        route, _ = route_for(ride)
        try:
            info = await strava.upload(export.tcx(ride, route), body.get("name") or export.title(ride, route),
                                       body.get("description", ""), f"ridequest-{ride_id}")
        except StravaError as e:
            return web.json_response({"error": str(e)}, status=400)
        hub.recorder.mark_posted(ride_id, info)
        return web.json_response(info)

    async def ride_tcx(r):
        try:
            ride = hub.recorder.load(r.match_info["id"])
        except KeyError:
            raise web.HTTPNotFound()
        route, _ = route_for(ride)
        return web.Response(text=export.tcx(ride, route), content_type="application/xml",
                            headers={"Content-Disposition": f'attachment; filename="ridequest-{ride["id"]}.tcx"'})

    def image_path(ride_id: str):
        return (hub.recorder.save_dir or Path.home()) / f"{ride_id}.png"

    def make_image(ride: dict) -> bytes | None:
        route, _ = route_for(ride)
        png = wowmap.render(ride, route, export.bike_distance_m(ride) / 1000) if route else None
        if png:
            image_path(ride["id"]).write_bytes(png)
        return png

    async def ride_image(r):
        try:
            ride = hub.recorder.load(r.match_info["id"])
        except KeyError:
            raise web.HTTPNotFound()
        try:
            png = await asyncio.to_thread(make_image, ride)
        except OSError as e:
            return web.json_response({"error": f"Couldn't get the zone map: {e}"}, status=502)
        if not png:
            raise web.HTTPNotFound(text="No route on a known zone map for this ride")
        name = f"ridequest-{ride['id']}.png"
        return web.Response(body=png, content_type="image/png",
                            headers={"Content-Disposition": f'inline; filename="{name}"', "Cache-Control": "no-store"})

    async def ride_reveal(r):
        path = image_path(r.match_info["id"])
        if not path.exists() or not r.match_info["id"].replace("-", "").isdigit():
            raise web.HTTPNotFound()
        subprocess.run(["open", "-R", str(path)], check=False)
        return web.json_response({"ok": True})

    async def strava_app(r):
        body = await r.json()
        strava.set_app(str(body.get("client_id", "")), str(body.get("client_secret", "")))
        return web.json_response(strava.status())

    async def strava_connect(_r):
        if not strava.status()["configured"]:
            raise web.HTTPFound("/#rides")
        raise web.HTTPFound(strava.authorize_url(callback))

    async def strava_callback(r):
        if "code" in r.query:
            try:
                await strava.exchange(r.query["code"], r.query.get("scope", ""))
                hub.events.appendleft("Connected to Strava")
            except StravaError as e:
                hub.events.appendleft(str(e))
        else:
            hub.events.appendleft(f"Strava connect cancelled: {r.query.get('error', '?')}")
        raise web.HTTPFound("/#rides")

    async def strava_disconnect(_r):
        strava.disconnect()
        return web.json_response(strava.status())

    async def addon_install(_r):
        try:
            dest = wowtrack.install_addon(wow_folder())
        except OSError as e:
            return web.json_response({"error": f"Couldn't install into {wow_folder()}: {e}"}, status=400)
        return web.json_response({"ok": True, "path": str(dest)})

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
    app.router.add_post("/api/sim/power", sim_power)
    app.router.add_post("/api/sim/button", sim_button)
    app.router.add_get("/api/rides", rides)
    app.router.add_post("/api/rides/finish", finish_ride)
    app.router.add_get("/api/rides/{id}", ride_preview)
    app.router.add_get("/api/rides/{id}/tcx", ride_tcx)
    app.router.add_post("/api/rides/{id}/strava", ride_post)
    app.router.add_get("/api/rides/{id}/image.png", ride_image)
    app.router.add_post("/api/rides/{id}/reveal", ride_reveal)
    app.router.add_post("/api/strava/app", strava_app)
    app.router.add_post("/api/strava/disconnect", strava_disconnect)
    app.router.add_get("/strava/connect", strava_connect)
    app.router.add_get("/strava/callback", strava_callback)
    app.router.add_post("/api/addon/install", addon_install)
    return app


async def _sim_trainer(hub: Hub, sim: dict):
    hub.trainer_attached("sim", "Simulated trainer", None)
    hub.controller_attached("sim", "Simulated Zwift Ride")
    hub.set_ble_status("Simulator mode — no Bluetooth")
    while True:
        hub.on_power(sim["watts"], 85 if sim["watts"] else 0)
        await asyncio.sleep(1.0)  # the Kickr Core sends one reading per second


async def amain(args, on_ready=None):
    """Runs until cancelled. on_ready(url) is called once the page is being served."""
    hub = Hub(config_mod.load(), dry_run=args.dry_run)
    sim = {"watts": 0} if args.sim else None
    tasks = [asyncio.create_task(hub.run())]
    if sim is not None:
        tasks.append(asyncio.create_task(_sim_trainer(hub, sim)))
    else:
        from .ble import BleManager
        tasks.append(asyncio.create_task(BleManager(hub).run()))

    runner = web.AppRunner(build_app(hub, sim, args.port))
    await runner.setup()
    await web.TCPSite(runner, "127.0.0.1", args.port).start()
    url = f"http://127.0.0.1:{args.port}"
    print(f"Ride Quest running — open {url}  (Ctrl+C to quit)")
    if on_ready:
        on_ready(url)
    elif not args.no_browser:
        webbrowser.open(url)
    bar = None
    if sys.platform == "darwin" and not args.no_menubar:
        bar = subprocess.Popen([sys.executable, "-m", "ridequest.menubar", "--port", str(args.port)])
    try:
        await asyncio.gather(*tasks)
    finally:
        hub.keys.release_all()
        hub.recorder.finish()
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

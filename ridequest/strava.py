"""Strava: OAuth with your own API app, then upload a ride as a Virtual Ride.

Create the app once at https://www.strava.com/settings/api (callback domain: localhost).
Client ID, secret and tokens live in ~/.ride-quest/strava.json (only readable by you).
"""
from __future__ import annotations

import asyncio
import json
import os
import time
from pathlib import Path
from urllib.parse import urlencode

import aiohttp

PATH = Path.home() / ".ride-quest" / "strava.json"
AUTH_URL = "https://www.strava.com/oauth/authorize"
TOKEN_URL = "https://www.strava.com/oauth/token"
API = "https://www.strava.com/api/v3"
SCOPE = "activity:write,activity:read"


class StravaError(Exception):
    pass


class Strava:
    def __init__(self, path: Path = PATH):
        self.path = path
        self.data: dict = json.loads(path.read_text()) if path.exists() else {}

    def _save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(self.data, indent=2))
        os.chmod(self.path, 0o600)

    def status(self) -> dict:
        a = self.data.get("athlete") or {}
        return {
            "configured": bool(self.data.get("client_id") and self.data.get("client_secret")),
            "connected": bool(self.data.get("refresh_token")),
            "athlete": " ".join(x for x in (a.get("firstname"), a.get("lastname")) if x),
            "client_id": self.data.get("client_id", ""),
        }

    def set_app(self, client_id: str, client_secret: str):
        self.data = {"client_id": client_id.strip(), "client_secret": client_secret.strip()}
        self._save()

    def disconnect(self):
        for k in ("access_token", "refresh_token", "expires_at", "athlete"):
            self.data.pop(k, None)
        self._save()

    def authorize_url(self, redirect_uri: str) -> str:
        return AUTH_URL + "?" + urlencode({
            "client_id": self.data["client_id"], "redirect_uri": redirect_uri,
            "response_type": "code", "approval_prompt": "auto", "scope": SCOPE,
        })

    async def _token_request(self, **params) -> dict:
        body = {"client_id": self.data["client_id"], "client_secret": self.data["client_secret"], **params}
        async with aiohttp.ClientSession() as s, s.post(TOKEN_URL, data=body) as r:
            out = await r.json(content_type=None)
            if r.status != 200:
                raise StravaError(f"Strava refused the login ({r.status}): {out.get('message', out)}")
        return out

    async def exchange(self, code: str, scope: str):
        if "activity:write" not in scope:
            raise StravaError("Strava didn't grant upload rights. Connect again and leave “Upload your activities” ticked.")
        out = await self._token_request(code=code, grant_type="authorization_code")
        self.data.update({k: out[k] for k in ("access_token", "refresh_token", "expires_at")})
        self.data["athlete"] = {k: out.get("athlete", {}).get(k) for k in ("id", "firstname", "lastname")}
        self._save()

    async def _access_token(self) -> str:
        if not self.data.get("refresh_token"):
            raise StravaError("Not connected to Strava")
        if self.data.get("expires_at", 0) < time.time() + 60:
            out = await self._token_request(refresh_token=self.data["refresh_token"], grant_type="refresh_token")
            self.data.update({k: out[k] for k in ("access_token", "refresh_token", "expires_at")})
            self._save()
        return self.data["access_token"]

    async def upload(self, tcx: str, name: str, description: str, external_id: str) -> dict:
        """Upload, wait for Strava to process it, mark it a Virtual Ride. Returns {activity_id, url}."""
        headers = {"Authorization": f"Bearer {await self._access_token()}"}
        form = aiohttp.FormData()
        form.add_field("file", tcx.encode(), filename=f"{external_id}.tcx", content_type="application/xml")
        for k, v in {"data_type": "tcx", "name": name, "description": description,
                     "trainer": "1", "external_id": external_id}.items():
            form.add_field(k, v)
        async with aiohttp.ClientSession(headers=headers) as s:
            async with s.post(f"{API}/uploads", data=form) as r:
                up = await r.json(content_type=None)
                if r.status >= 300:
                    raise StravaError(f"Upload failed ({r.status}): {up.get('message', up)}")
            for _ in range(30):
                if up.get("error"):
                    raise StravaError(f"Strava couldn't process the ride: {up['error']}")
                if up.get("activity_id"):
                    break
                await asyncio.sleep(2)
                async with s.get(f"{API}/uploads/{up['id']}") as r:
                    up = await r.json(content_type=None)
            else:
                raise StravaError("Strava is still processing the ride; it will show up in your feed shortly.")
            activity_id = up["activity_id"]
            async with s.put(f"{API}/activities/{activity_id}", json={"sport_type": "VirtualRide"}) as r:
                pass  # best effort: the upload already worked
        return {"activity_id": activity_id, "url": f"https://www.strava.com/activities/{activity_id}",
                "posted_at": time.time()}

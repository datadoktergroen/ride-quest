"""Reads the Ride Quest WoW addon's log and turns your in-game route into a GPS track.

The addon writes WTF/Account/<account>/SavedVariables/RideQuest.lua on /reload or logout.
Each point: epoch, mapID, x, y, continent, worldX, worldY, level, xp, xpMax, money (copper).
WoW world coordinates are in yards: +X is north, +Y is west.
"""
from __future__ import annotations

import bisect
import math
import re
import shutil
from pathlib import Path

ADDON_SRC = Path(__file__).resolve().parent.parent / "wow-addon" / "RideQuest"

# Azeroth goes in an empty stretch of the South Pacific, like Zwift's Watopia.
ANCHOR_LAT, ANCHOR_LON = -24.0, -128.0
M_PER_YARD = 0.9144
M_PER_DEG_LAT = 111_320.0
# Continents share coordinates, so shift each one sideways (yards east).
CONTINENT_EAST_OFFSET = {0: 0.0, 1: -25_000.0}
CONTINENTS = {"Azeroth", "Kalimdor", "Eastern Kingdoms", "Outland", "Northrend", "Cosmic"}  # not zones
JUMP_YARDS_PER_S = 80   # faster than any flight path: a hearth, portal or loading screen


def saved_variables(wow_folder: str) -> Path | None:
    """The newest RideQuest.lua across the accounts in this WoW install."""
    files = list(Path(wow_folder).glob("WTF/Account/*/SavedVariables/RideQuest.lua"))
    return max(files, key=lambda p: p.stat().st_mtime) if files else None


def addon_installed(wow_folder: str) -> bool:
    return (Path(wow_folder) / "Interface" / "AddOns" / "RideQuest" / "RideQuest.toc").exists()


def install_addon(wow_folder: str) -> Path:
    dest = Path(wow_folder) / "Interface" / "AddOns" / "RideQuest"
    dest.mkdir(parents=True, exist_ok=True)
    for f in ADDON_SRC.iterdir():
        shutil.copy2(f, dest / f.name)
    return dest


def _string_list(text: str, key: str) -> list[str]:
    m = re.search(r'\["%s"\]\s*=\s*\{(.*?)\n\s*\}' % key, text, re.S)
    return re.findall(r'"([^"]*)"', m.group(1)) if m else []


def parse(text: str) -> dict:
    points = []
    for s in _string_list(text, "points"):
        f = s.split(",")
        if len(f) < 11:
            continue
        points.append({
            "t": int(f[0]), "map": int(f[1]), "x": float(f[2]), "y": float(f[3]),
            "cont": int(f[4]), "wx": float(f[5]), "wy": float(f[6]),
            "level": int(f[7]), "xp": int(f[8]), "xp_max": int(f[9]), "money": int(f[10]),
        })
    events = []
    for s in _string_list(text, "events"):
        f = s.split(",", 2)
        if len(f) == 3:
            events.append({"t": int(f[0]), "kind": f[1], "value": f[2]})
    m = re.search(r'\["maps"\]\s*=\s*\{(.*?)\n\s*\}', text, re.S)
    maps = {int(k): v for k, v in re.findall(r'\[(\d+)\]\s*=\s*"([^"]*)"', m.group(1))} if m else {}
    points.sort(key=lambda p: p["t"])
    return {"points": points, "events": events, "maps": maps}


def load(wow_folder: str) -> tuple[dict, float] | None:
    """(log, file mtime) or None when there is no log yet."""
    path = saved_variables(wow_folder)
    if not path:
        return None
    return parse(path.read_text(errors="replace")), path.stat().st_mtime


def to_latlon(p: dict) -> tuple[float, float]:
    north_m = p["wx"] * M_PER_YARD
    east_m = (-p["wy"] + CONTINENT_EAST_OFFSET.get(p["cont"], 25_000.0 * p["cont"])) * M_PER_YARD
    lat = ANCHOR_LAT + north_m / M_PER_DEG_LAT
    lon = ANCHOR_LON + east_m / (M_PER_DEG_LAT * math.cos(math.radians(ANCHOR_LAT)))
    return lat, lon


def _yards(a: dict, b: dict) -> float:
    return math.hypot(a["wx"] - b["wx"], a["wy"] - b["wy"])


def _is_jump(a: dict, b: dict) -> bool:
    return a["cont"] != b["cont"] or _yards(a, b) > JUMP_YARDS_PER_S * max(1, b["t"] - a["t"])


class Route:
    """The part of the log that falls within one ride."""

    def __init__(self, log: dict, start: float, end: float):
        self.maps = log["maps"]
        self.all_points = [p for p in log["points"] if start - 60 <= p["t"] <= end + 5]
        self.points = [p for p in self.all_points if p["cont"] >= 0 and start - 5 <= p["t"] <= end + 5]
        self.events = [e for e in log["events"] if start - 5 <= e["t"] <= end + 5]
        self._times = [p["t"] for p in self.points]

    def position(self, t: float) -> tuple[float, float, dict] | None:
        """Interpolated (lat, lon) at epoch t, plus the point before it."""
        if not self.points:
            return None
        i = bisect.bisect_right(self._times, t)
        if i == 0:
            p = self.points[0]
            return (*to_latlon(p), p) if p["t"] - t < 10 else None
        a = self.points[i - 1]
        if i == len(self.points):
            return (*to_latlon(a), a)
        b = self.points[i]
        if _is_jump(a, b) or b["t"] == a["t"]:
            return (*to_latlon(a), a)
        f = (t - a["t"]) / (b["t"] - a["t"])
        mid = {**a, "wx": a["wx"] + f * (b["wx"] - a["wx"]), "wy": a["wy"] + f * (b["wy"] - a["wy"])}
        return (*to_latlon(mid), a)

    def distance_m(self) -> float:
        return sum(_yards(a, b) for a, b in zip(self.points, self.points[1:]) if not _is_jump(a, b)) * M_PER_YARD

    def zones(self) -> list[str]:
        out = []
        for p in self.all_points:
            name = self.maps.get(p["map"])
            if name and name != "?" and name not in CONTINENTS and name not in out:
                out.append(name)
        return out

    def xp_gained(self) -> int:
        pts, total = self.all_points, 0
        for a, b in zip(pts, pts[1:]):
            if b["level"] == a["level"]:
                total += max(0, b["xp"] - a["xp"])
            elif b["level"] > a["level"]:
                total += (a["xp_max"] - a["xp"]) + b["xp"]
        return total

    def stats(self) -> dict:
        pts = self.all_points
        count = lambda kind: sum(1 for e in self.events if e["kind"] == kind)
        return {
            "points": len(self.points),
            "distance_m": round(self.distance_m()),
            "zones": self.zones(),
            "level_from": pts[0]["level"] if pts else None,
            "level_to": pts[-1]["level"] if pts else None,
            "xp": self.xp_gained(),
            "money_copper": pts[-1]["money"] - pts[0]["money"] if pts else 0,
            "quests": count("quest"),
            "kills": count("kill"),
            "deaths": count("death"),
        }

    def track(self, step_s: int = 5) -> list[tuple[float, float]]:
        """A light polyline for the preview on the page."""
        return [to_latlon(p) for i, p in enumerate(self.points) if i % max(1, step_s // 2) == 0]

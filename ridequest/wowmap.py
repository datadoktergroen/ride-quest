"""A share image: your ride drawn on the real WoW zone map, with the key stats.

Zone bounds (world yards per UiMap) come from WoW's UiMapAssignment table, via wago.tools,
bundled in data/zones.json. The map art is Wowhead's copy of the in-game zone map,
downloaded once per zone to ~/.ride-quest/maps/. Map art © Blizzard Entertainment.
"""
from __future__ import annotations

import io
import json
import urllib.request
from collections import Counter
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from .ride import summarize
from .wowtrack import JUMP_YARDS_PER_S, Route

ZONES: dict[str, dict] = json.loads((Path(__file__).parent / "data" / "zones.json").read_text())
CACHE = Path.home() / ".ride-quest" / "maps"
MAP_URL = "https://wow.zamimg.com/images/wow/classic/maps/enus/original/{area}.jpg"
OUT_W = 1600
FONT_DIR = Path("/System/Library/Fonts/Supplemental")


def project(zone: dict, wx: float, wy: float) -> tuple[float, float]:
    """World yards -> 0..1 on the zone map (x to the east, y to the south)."""
    min_x, min_y, max_x, max_y = zone["bounds"]
    return (max_y - wy) / (max_y - min_y), (max_x - wx) / (max_x - min_x)


def pick_zone(route: Route) -> str | None:
    """The zone where you spent most of the ride."""
    counts = Counter(str(p["map"]) for p in route.points if str(p["map"]) in ZONES)
    if counts:
        return counts.most_common(1)[0][0]
    # Logged on a continent or city map: find the zone whose bounds hold the most points.
    best, best_n = None, 0
    for zid, z in ZONES.items():
        n = sum(1 for p in route.points if p["cont"] == z["continent"]
                and all(0 <= c <= 1 for c in project(z, p["wx"], p["wy"])))
        if n > best_n:
            best, best_n = zid, n
    return best


def map_art(area: int) -> Image.Image:
    path = CACHE / f"{area}.jpg"
    if not path.exists():
        req = urllib.request.Request(MAP_URL.format(area=area), headers={"User-Agent": "Mozilla/5.0 RideQuest"})
        with urllib.request.urlopen(req, timeout=15) as r:
            data = r.read()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    return Image.open(path).convert("RGB")


def _font(size: int, bold: bool = False):
    for name in (("Georgia Bold.ttf" if bold else "Georgia.ttf"),):
        try:
            return ImageFont.truetype(str(FONT_DIR / name), size)
        except OSError:
            pass
    return ImageFont.load_default(size=size)


def _segments(zone: dict, route: Route) -> list[list[tuple[float, float]]]:
    """Runs of points on this zone's continent, split at hearths, portals and loading screens."""
    segs, cur, prev = [], [], None
    for p in route.points:
        if p["cont"] != zone["continent"]:
            prev = None
            continue
        jump = prev and ((p["wx"] - prev["wx"]) ** 2 + (p["wy"] - prev["wy"]) ** 2) ** 0.5 > \
            JUMP_YARDS_PER_S * max(1, p["t"] - prev["t"])
        if jump or prev is None:
            if len(cur) > 1:
                segs.append(cur)
            cur = []
        cur.append(project(zone, p["wx"], p["wy"]))
        prev = p
    if len(cur) > 1:
        segs.append(cur)
    return segs


def _crop_box(segs, w: int, h: int) -> tuple[int, int, int, int]:
    """Frame the route with some map around it, keeping the map's 3:2 shape."""
    xs = [x * w for s in segs for x, _ in s]
    ys = [y * h for s in segs for _, y in s]
    cx, cy = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2
    bw = max((max(xs) - min(xs)) * 1.5, (max(ys) - min(ys)) * 1.5 * w / h, w * 0.45)
    bw = min(bw, w)
    bh = bw * h / w
    left = min(max(0, cx - bw / 2), w - bw)
    top = min(max(0, cy - bh / 2), h - bh)
    return round(left), round(top), round(left + bw), round(top + bh)


def _fmt_time(s: int) -> str:
    h, m = divmod(s // 60, 60)
    return f"{h}:{m:02d} h" if h else f"{m} min"


def render(ride: dict, route: Route, bike_km: float) -> bytes | None:
    """PNG bytes, or None when the ride has no route on a known zone."""
    zid = pick_zone(route) if route and route.points else None
    if not zid:
        return None
    zone = ZONES[zid]
    segs = _segments(zone, route)
    if not segs:
        return None
    art = map_art(zone["area"])
    W, H = art.size
    box = _crop_box(segs, W, H)
    scale = OUT_W / (box[2] - box[0])
    img = art.crop(box).resize((OUT_W, round((box[3] - box[1]) * scale)), Image.LANCZOS)
    to_px = lambda x, y: ((x * W - box[0]) * scale, (y * H - box[1]) * scale)

    d = ImageDraw.Draw(img, "RGBA")
    lw = max(6, OUT_W // 200)
    for seg in segs:
        pts = [to_px(x, y) for x, y in seg]
        d.line(pts, fill=(20, 12, 4, 200), width=lw * 2 + 4, joint="curve")
        d.line(pts, fill=(255, 196, 40, 255), width=lw, joint="curve")
    r = lw * 1.6
    for (x, y), color in ((to_px(*segs[0][0]), (60, 200, 90)), (to_px(*segs[-1][-1]), (220, 50, 40))):
        d.ellipse([x - r, y - r, x + r, y + r], fill=color, outline=(20, 12, 4), width=3)

    # Stats band along the bottom.
    s, w = summarize(ride), route.stats()
    band_h = 190
    band = Image.new("RGBA", (img.width, band_h), (16, 12, 8, 215))
    img = img.convert("RGBA")
    img.alpha_composite(band, (0, img.height - band_h))
    d = ImageDraw.Draw(img)
    zones = [z for z in w["zones"]] or [zone["name"]]
    d.text((48, img.height - band_h + 26), " → ".join(zones[:3]), font=_font(54, True), fill=(255, 205, 60))
    stats = [
        (_fmt_time(s["duration_s"]), "time"),
        (f"{s['avg_watts']} W", "avg power"),
        (f"{bike_km:.1f} km", "on the bike"),
        (f"{w['distance_m'] / 1000:.1f} km", "in Azeroth"),
    ]
    if w["xp"]:
        stats.append((f"+{w['xp']:,}", "XP"))
    col = (img.width - 96) / len(stats)
    for i, (value, label) in enumerate(stats):
        x = 48 + i * col
        d.text((x, img.height - band_h + 100), value, font=_font(44, True), fill=(245, 238, 225))
        d.text((x, img.height - band_h + 150), label, font=_font(24), fill=(190, 178, 160))
    d.text((img.width - 48, img.height - band_h + 40), "RIDE QUEST", font=_font(26, True),
           fill=(190, 178, 160), anchor="ra")

    out = io.BytesIO()
    img.convert("RGB").save(out, "PNG", optimize=True)
    return out.getvalue()

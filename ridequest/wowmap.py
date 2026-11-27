"""A share image: your ride drawn on the real WoW zone map. Strava shows the stats itself.

Zone bounds (world yards per UiMap) come from WoW's UiMapAssignment table, via wago.tools,
bundled in data/zones.json. The map art is Wowhead's copy of the in-game zone map,
downloaded once per zone to ~/.ride-quest/maps/. Map art © Blizzard Entertainment.
"""
from __future__ import annotations

import io
import json
import math
import urllib.request
from collections import Counter
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

from .wowtrack import JUMP_YARDS_PER_S, Route

ZONES: dict[str, dict] = json.loads((Path(__file__).parent / "data" / "zones.json").read_text())
CACHE = Path.home() / ".ride-quest" / "maps"
MAP_URL = "https://wow.zamimg.com/images/wow/classic/maps/enus/original/{area}.jpg"
OUT_W = 1600
# Sizes are px on the 1600 px wide image.
LINE_RGB, LINE_W = (255, 196, 40), 7            # gold
OUTLINE_RGBA, OUTLINE_W = (40, 24, 6, 230), 1.5  # thin border on each side; None for none
SHADOW_RGBA, SHADOW_BLUR = (0, 0, 0, 170), 6     # soft halo under the route; None for none
MIN_STEP_PX = 12        # ignore smaller moves: standing, fighting, looting
KNOT_PX, KNOT_LEN_PX = 16, 160   # a detour shorter than this that comes back this close is cut out
LOOP_ROUNDNESS = 0.5    # ...unless it's this round (1 = a circle): then it's a real loop you walked
SMOOTH_ROUNDS = 3       # Chaikin corner cutting
SNAP_PX = 9             # a later pass this close to an earlier one is laid on top of it
SNAP_SKIP_PX = 60       # ...but not onto the stretch you just walked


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


def _drop_small_moves(pts):
    kept = [pts[0]]
    for p in pts[1:]:
        if math.dist(p, kept[-1]) >= MIN_STEP_PX:
            kept.append(p)
    if math.dist(pts[-1], kept[-1]) > 0:
        kept.append(pts[-1])
    return kept


def _roundness(loop, length):
    """4π·area / length²: 1 for a circle, about 0 for out-and-back or a squiggle."""
    area = abs(sum(ax * by - bx * ay for (ax, ay), (bx, by) in zip(loop, loop[1:] + loop[:1]))) / 2
    return 4 * math.pi * area / length ** 2 if length else 0.0


def _cut_knots(pts):
    """Cut out knots: where you came back near the same spot after a short detour (fighting,
    looting, a quest giver), keep only the way through. Round loops are real, so they stay."""
    out, i = [], 0
    while i < len(pts):
        out.append(pts[i])
        run, back = 0.0, None
        for j in range(i + 1, len(pts)):
            run += math.dist(pts[j - 1], pts[j])
            if run > KNOT_LEN_PX:
                break
            if j - i >= 3 and math.dist(pts[i], pts[j]) < KNOT_PX and _roundness(pts[i:j + 1], run) < LOOP_ROUNDNESS:
                back = j  # keep looking: the latest return closes the whole knot
        i = back if back else i + 1
    return out


def _chaikin(pts):
    for _ in range(SMOOTH_ROUNDS):
        if len(pts) < 3:
            break
        out = [pts[0]]
        for (ax, ay), (bx, by) in zip(pts, pts[1:]):
            out += [(0.75 * ax + 0.25 * bx, 0.75 * ay + 0.25 * by), (0.25 * ax + 0.75 * bx, 0.25 * ay + 0.75 * by)]
        out.append(pts[-1])
        pts = out
    return pts


def _nearest_on_segment(p, a, b):
    (px, py), (ax, ay), (bx, by) = p, a, b
    dx, dy = bx - ax, by - ay
    t = 0.0 if dx == dy == 0 else max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / (dx * dx + dy * dy)))
    return ax + t * dx, ay + t * dy


def _merge_passes(lines):
    """Where you walk a stretch again, lay the new pass exactly on the earlier one, so it's
    drawn as one line instead of two half-overlapping ones. Fades in over SNAP_PX..2*SNAP_PX."""
    cell, grid, out = SNAP_PX * 2, {}, []
    for line in lines:
        done, run = [], 0.0
        for k, p in enumerate(line):
            if k:
                run += math.dist(line[k - 1], p)
            best, best_d = None, SNAP_PX * 2
            cx, cy = int(p[0] // cell), int(p[1] // cell)
            for gx in (cx - 1, cx, cx + 1):
                for gy in (cy - 1, cy, cy + 1):
                    for a, b, at in grid.get((gx, gy), ()):
                        if at[1] > run - SNAP_SKIP_PX and at[0] is line:
                            continue  # the bit you just walked
                        q = _nearest_on_segment(p, a, b)
                        d = math.dist(p, q)
                        if d < best_d:
                            best, best_d = q, d
            if best:
                w = min(1.0, (2 * SNAP_PX - best_d) / SNAP_PX)
                p = (p[0] + w * (best[0] - p[0]), p[1] + w * (best[1] - p[1]))
            if done:
                a = done[-1]
                for gx in range(int(min(a[0], p[0]) // cell), int(max(a[0], p[0]) // cell) + 1):
                    for gy in range(int(min(a[1], p[1]) // cell), int(max(a[1], p[1]) // cell) + 1):
                        grid.setdefault((gx, gy), []).append((a, p, (line, run)))
            done.append(p)
        out.append(done)
    return out


def _route_px(segs, to_px):
    lines = []
    for seg in segs:
        pts = _drop_small_moves([to_px(x, y) for x, y in seg])
        lines.append(_chaikin(_cut_knots(pts)))
    return _merge_passes(lines)


def _stroke(d, lines, color, width):
    r = width / 2
    for pts in lines:
        d.line(pts, fill=color, width=round(width), joint="curve")
        for x, y in (pts[0], pts[-1]):  # round ends
            d.ellipse([x - r, y - r, x + r, y + r], fill=color)


def render(route: Route) -> bytes | None:
    """The zone map with your route on it, nothing else. PNG bytes, or None without a route on a known zone."""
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

    # Draw the route 3x larger and scale it down, so the line comes out smooth. Border and
    # fill each go on in one go, so where passes meet they join like roads on a map.
    ss = 3
    lines = [[(x * ss, y * ss) for x, y in line] for line in _route_px(segs, to_px)]
    size = (img.width * ss, img.height * ss)
    img = img.convert("RGBA")
    width = LINE_W + (2 * OUTLINE_W if OUTLINE_RGBA else 0)
    if SHADOW_RGBA:
        shadow = Image.new("RGBA", size, (0, 0, 0, 0))
        _stroke(ImageDraw.Draw(shadow), lines, SHADOW_RGBA, width * ss)
        img.alpha_composite(shadow.resize(img.size, Image.LANCZOS).filter(ImageFilter.GaussianBlur(SHADOW_BLUR)))
    layer = Image.new("RGBA", size, (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    if OUTLINE_RGBA:
        _stroke(d, lines, OUTLINE_RGBA, width * ss)
    _stroke(d, lines, (*LINE_RGB, 255), LINE_W * ss)
    img.alpha_composite(layer.resize(img.size, Image.LANCZOS))

    out = io.BytesIO()
    img.convert("RGB").save(out, "PNG", optimize=True)
    return out.getvalue()

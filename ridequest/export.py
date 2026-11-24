"""Turns a recorded ride (plus the WoW route, if any) into a TCX file and a Strava post."""
from __future__ import annotations

import math
from datetime import datetime, timezone
from xml.sax.saxutils import escape

from .ride import summarize
from .wowtrack import JUMP_YARDS_PER_S, M_PER_YARD, Route


def _iso(t: float) -> str:
    return datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _hms(s: int) -> str:
    h, m = divmod(s // 60, 60)
    return f"{h} h {m:02d} min" if h else f"{m} min"


def _gold(copper: int) -> str:
    sign = "+" if copper >= 0 else "−"
    c = abs(copper)
    g, s, c = c // 10000, (c // 100) % 100, c % 100
    parts = [f"{g}g"] if g else []
    if s or g:
        parts.append(f"{s}s")
    if not g:
        parts.append(f"{c}c")
    return sign + " ".join(parts)


def _haversine(a, b) -> float:
    la1, lo1, la2, lo2 = map(math.radians, (*a, *b))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 2 * 6_371_000 * math.asin(math.sqrt(h))


def title(ride: dict, route: Route | None) -> str:
    zones = route.zones() if route else []
    if len(zones) > 1:
        return f"Ride Quest: {zones[0]} → {zones[-1]}"
    if zones:
        return f"Ride Quest: {zones[0]}"
    return "Ride Quest"


def description(ride: dict, route: Route | None) -> str:
    s = summarize(ride)
    lines = [
        f"🚴 {_hms(s['duration_s'])} on the trainer, {_hms(s['gate_open_s'])} of it moving in Azeroth",
        f"⚡ {s['avg_watts']} W avg · {s['np_watts']} W NP · {s['max_watts']} W max · {s['kj']} kJ"
        + (f" · {s['avg_cadence']} rpm" if s["avg_cadence"] else ""),
    ]
    if route and route.points:
        w = route.stats()
        lines.append(f"🗺 {w['distance_m'] / 1000:.1f} km through {', '.join(w['zones']) or 'Azeroth'}")
        bits = []
        if w["xp"]:
            bits.append(f"+{w['xp']:,} XP")
        if w["level_to"] and w["level_to"] > w["level_from"]:
            bits.append(f"level {w['level_from']} → {w['level_to']}")
        if w["quests"]:
            bits.append(f"{w['quests']} quest{'s' * (w['quests'] != 1)}")
        if w["kills"]:
            bits.append(f"{w['kills']} kill{'s' * (w['kills'] != 1)}")
        if w["deaths"]:
            bits.append(f"{w['deaths']} death{'s' * (w['deaths'] != 1)}")
        if w["money_copper"]:
            bits.append(_gold(w["money_copper"]))
        if bits:
            lines.append("⭐ " + " · ".join(bits))
    lines.append(f"🎮 {s['presses']} button presses · gate opened {s['gate_opens']}×")
    lines.append("Pedal-powered World of Warcraft with Ride Quest")
    return "\n".join(lines)


def tcx(ride: dict, route: Route | None) -> str:
    s = summarize(ride)
    samples = ride["samples"]
    pts, dist, prev = [], 0.0, None
    for t, w, cad, _gate in samples:
        pos = route.position(t) if route else None
        xml = [f"<Trackpoint><Time>{_iso(t)}</Time>"]
        if pos:
            lat, lon, _ = pos
            if prev is not None:
                step = _haversine(prev[:2], (lat, lon))
                if step < M_PER_YARD * JUMP_YARDS_PER_S * max(1.0, t - prev[2]):  # skip hearths and portals
                    dist += step
            prev = (lat, lon, t)
            xml.append(f"<Position><LatitudeDegrees>{lat:.7f}</LatitudeDegrees>"
                       f"<LongitudeDegrees>{lon:.7f}</LongitudeDegrees></Position>"
                       f"<DistanceMeters>{dist:.1f}</DistanceMeters>")
        xml.append(f"<Cadence>{max(0, min(254, int(cad)))}</Cadence>"
                   f"<Extensions><ns3:TPX><ns3:Watts>{int(w)}</ns3:Watts></ns3:TPX></Extensions></Trackpoint>")
        pts.append("".join(xml))
    start = _iso(samples[0][0])
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<TrainingCenterDatabase xmlns="http://www.garmin.com/xmlschemas/TrainingCenterDatabase/v2" '
        'xmlns:ns3="http://www.garmin.com/xmlschemas/ActivityExtension/v2">'
        f'<Activities><Activity Sport="Biking"><Id>{start}</Id><Lap StartTime="{start}">'
        f'<TotalTimeSeconds>{s["duration_s"]}</TotalTimeSeconds><DistanceMeters>{dist:.1f}</DistanceMeters>'
        f'<Calories>{s["kj"]}</Calories><Intensity>Active</Intensity><TriggerMethod>Manual</TriggerMethod>'
        f'<Track>{"".join(pts)}</Track></Lap>'
        f'<Notes>{escape(title(ride, route))}</Notes></Activity></Activities></TrainingCenterDatabase>\n'
    )

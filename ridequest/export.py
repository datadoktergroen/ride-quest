"""Turns a recorded ride (plus the WoW route, if any) into a TCX file and a Strava post."""
from __future__ import annotations

from datetime import datetime, timezone
from xml.sax.saxutils import escape

from .ride import summarize
from .wowtrack import Route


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


def title(ride: dict, route: Route | None) -> str:
    zones = route.zones() if route else []
    if len(zones) > 1:
        return f"Ride Quest: {zones[0]} → {zones[-1]}"
    if zones:
        return f"Ride Quest: {zones[0]}"
    return "Ride Quest"


def description(ride: dict, route: Route | None) -> str:
    """Only what Strava can't show itself: power, time, distance and calories come from the file."""
    lines = []
    if route and route.points:
        w = route.stats()
        lines.append(f"🗺 {w['distance_m'] / 1000:.1f} km on foot through {', '.join(w['zones']) or 'Azeroth'}")
        bits = []
        if w["xp"]:
            bits.append(f"+{w['xp']:,} XP")
        if w["level_to"] and w["level_to"] > w["level_from"]:
            bits.append(f"level {w['level_from']} → {w['level_to']}")
        if w["quests"]:
            bits.append(f"{w['quests']} quest{'s' * (w['quests'] != 1)}")
        if w["deaths"]:
            bits.append(f"{w['deaths']} death{'s' * (w['deaths'] != 1)}")
        if w["money_copper"]:
            bits.append(_gold(w["money_copper"]))
        if bits:
            lines.append("⭐ " + " · ".join(bits))
    lines.append("Pedal-powered World of Warcraft with Ride Quest")
    return "\n".join(lines)


# Flat-road speed for a given power, like Zwift does, so Strava gets a bike distance
# and counts moving time only while you pedal. Rider + bike 85 kg.
MASS_KG, CRR, CDA, RHO = 85.0, 0.004, 0.32, 1.225


def speed_from_power(watts: float) -> float:
    if watts <= 0:
        return 0.0
    lo, hi = 0.0, 30.0
    for _ in range(40):
        v = (lo + hi) / 2
        if (CRR * MASS_KG * 9.81 + 0.5 * RHO * CDA * v * v) * v < watts:
            lo = v
        else:
            hi = v
    return lo


def bike_distance_m(ride: dict) -> float:
    samples, dist = ride["samples"], 0.0
    for i, (t, w, _cad, _gate) in enumerate(samples):
        dt = min(5.0, samples[i + 1][0] - t) if i + 1 < len(samples) else 1.0
        dist += speed_from_power(w) * dt
    return dist


def tcx(ride: dict, route: Route | None) -> str:
    s = summarize(ride)
    samples = ride["samples"]
    pts, dist = [], 0.0
    for i, (t, w, cad, _gate) in enumerate(samples):
        dt = min(5.0, samples[i + 1][0] - t) if i + 1 < len(samples) else 1.0
        v = speed_from_power(w)
        xml = [f"<Trackpoint><Time>{_iso(t)}</Time>"]
        pos = route.position(t) if route else None
        if pos:
            xml.append(f"<Position><LatitudeDegrees>{pos[0]:.7f}</LatitudeDegrees>"
                       f"<LongitudeDegrees>{pos[1]:.7f}</LongitudeDegrees></Position>")
        xml.append(f"<DistanceMeters>{dist:.1f}</DistanceMeters>"
                   f"<Cadence>{max(0, min(254, int(cad)))}</Cadence>"
                   f"<Extensions><ns3:TPX><ns3:Speed>{v:.2f}</ns3:Speed><ns3:Watts>{int(w)}</ns3:Watts></ns3:TPX></Extensions></Trackpoint>")
        pts.append("".join(xml))
        dist += v * dt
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

"""Records each ride (power, cadence, gate, button presses) to ~/.ride-quest/rides/<id>.json.

A ride starts at the first reading above 0 W and ends after IDLE_FINISH_S without
pedalling, when you click Finish, or when Ride Quest quits. Rides under a minute are dropped.
"""
from __future__ import annotations

import json
from collections import Counter
from datetime import datetime
from pathlib import Path

RIDES_DIR = Path.home() / ".ride-quest" / "rides"
IDLE_FINISH_S = 300
MIN_RIDE_S = 60
AUTOSAVE_S = 30


class RideRecorder:
    def __init__(self, save_dir: Path | None = RIDES_DIR):
        self.save_dir = save_dir          # None: keep rides in memory only (tests)
        self.current: dict | None = None
        self.last_active = 0.0
        self.last_save = 0.0

    # ---- recording ---------------------------------------------------------

    def on_reading(self, t: float, watts: int, cadence: float | None, gate_open: bool):
        if self.current is None:
            if watts <= 0:
                return
            self.current = {
                "id": datetime.fromtimestamp(t).strftime("%Y%m%d-%H%M%S"),
                "start": t,
                "samples": [],        # [epoch, watts, cadence, gate 0/1]
                "presses": {},
                "gate_opens": 0,
            }
            self.last_save = t
        self.current["samples"].append([round(t, 1), int(watts), round(cadence or 0), int(gate_open)])
        if watts > 0:
            self.last_active = t

    def on_press(self, button: str):
        if self.current is not None:
            p = self.current["presses"]
            p[button] = p.get(button, 0) + 1

    def on_gate_open(self):
        if self.current is not None:
            self.current["gate_opens"] += 1

    def tick(self, t: float):
        if self.current is None:
            return
        if t - self.last_active > IDLE_FINISH_S:
            self.finish()
        elif t - self.last_save > AUTOSAVE_S:
            self._save(self.current)
            self.last_save = t

    def finish(self) -> dict | None:
        ride, self.current = self.current, None
        if not ride or not ride["samples"]:
            return None
        # Drop the idle tail after the last pedal stroke.
        ride["samples"] = [s for s in ride["samples"] if s[0] <= self.last_active + 5]
        if duration(ride) < MIN_RIDE_S:
            self._delete(ride["id"])
            return None
        self._save(ride)
        return ride

    def status(self) -> dict | None:
        if self.current is None:
            return None
        return {"id": self.current["id"], **summarize(self.current)}

    # ---- storage -----------------------------------------------------------

    def _path(self, ride_id: str) -> Path | None:
        return self.save_dir / f"{ride_id}.json" if self.save_dir else None

    def _save(self, ride: dict):
        path = self._path(ride["id"])
        if path:
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_suffix(".tmp")
            tmp.write_text(json.dumps(ride))
            tmp.replace(path)

    def _delete(self, ride_id: str):
        path = self._path(ride_id)
        if path and path.exists():
            path.unlink()

    def load(self, ride_id: str) -> dict:
        if self.current and self.current["id"] == ride_id:
            return self.current
        path = self._path(ride_id)
        if not path or not path.exists() or not ride_id.replace("-", "").isdigit():
            raise KeyError(ride_id)
        return json.loads(path.read_text())

    def mark_posted(self, ride_id: str, info: dict):
        ride = self.load(ride_id)
        ride["strava"] = info
        self._save(ride)

    def list(self, limit: int = 20) -> list[dict]:
        if not self.save_dir or not self.save_dir.exists():
            return []
        out = []
        for path in sorted(self.save_dir.glob("*.json"), reverse=True):
            if self.current and path.stem == self.current["id"]:
                continue
            try:
                ride = json.loads(path.read_text())
            except (OSError, ValueError):
                continue
            out.append({"id": ride["id"], "strava": ride.get("strava"), **summarize(ride)})
            if len(out) >= limit:
                break
        return out


# ---- stats -----------------------------------------------------------------

def duration(ride: dict) -> float:
    s = ride["samples"]
    return s[-1][0] - s[0][0] + 1 if s else 0


def normalized_power(watts: list[int]) -> float:
    """30 s rolling average, to the 4th power, averaged, 4th root (samples are ~1 s)."""
    if len(watts) < 30:
        return sum(watts) / len(watts) if watts else 0
    rolling, acc = [], sum(watts[:30])
    rolling.append(acc / 30)
    for i in range(30, len(watts)):
        acc += watts[i] - watts[i - 30]
        rolling.append(acc / 30)
    return (sum(r ** 4 for r in rolling) / len(rolling)) ** 0.25


def summarize(ride: dict) -> dict:
    s = ride["samples"]
    watts = [x[1] for x in s]
    cads = [x[2] for x in s if x[2] > 0]
    # Each sample stands for the time until the next one (capped, in case of a dropout).
    dts = [min(5.0, b[0] - a[0]) for a, b in zip(s, s[1:])] + [1.0] if s else []
    joules = sum(w * dt for w, dt in zip(watts, dts))
    gate_s = sum(dt for x, dt in zip(s, dts) if x[3])
    presses = Counter(ride.get("presses", {}))
    return {
        "start": ride["start"],
        "duration_s": round(duration(ride)),
        "gate_open_s": round(gate_s),
        "avg_watts": round(sum(watts) / len(watts)) if watts else 0,
        "np_watts": round(normalized_power(watts)),
        "max_watts": max(watts, default=0),
        "kj": round(joules / 1000),
        "avg_cadence": round(sum(cads) / len(cads)) if cads else 0,
        "presses": sum(presses.values()),
        "top_buttons": presses.most_common(3),
        "gate_opens": ride.get("gate_opens", 0),
    }


"""The power gate: decides from trainer readings whether controller keys may reach WoW.

Open:  a sharp rise, i.e. the reading climbs at least `start_rise_watts_per_s` above
       the previous one AND lands at least `start_baseline_factor` x the median of the
       previous 3 readings (so wobbles at a steady soft-pedal baseline don't open it).
Stay:  after each stage time, the median of the last 3 readings must stay at or above
       that stage's share of FTP (e.g. 3 s: 90%, 15 s: 80%, 30 s: 70%).
Close: a sharp drop (a reading below `stop_drop_ratio` x the median of the previous 3),
       falling under the current stage bar, or no readings for a few seconds.

Readings arrive about once per second from the Kickr Core; the rules work per reading.
"""
from __future__ import annotations

import statistics
from collections import deque

STALE_S = 3.0


def _median(xs) -> float:
    return statistics.median(xs) if xs else 0.0


class PowerGate:
    def __init__(self):
        self.readings: deque[tuple[float, int]] = deque(maxlen=8)
        self.open = False
        self.opened_at = 0.0
        self.last_reason = ""

    # ---- rules -------------------------------------------------------------

    @staticmethod
    def bar_watts(cfg: dict, open_for: float) -> float:
        """The power you must hold after being open for `open_for` seconds (0 = no bar yet)."""
        share = 0.0
        for after_s, pct in sorted(cfg["stages"]):
            if open_for >= after_s:
                share = pct
        return share * cfg["ftp_watts"]

    def on_reading(self, t: float, watts: int, cfg: dict) -> str | None:
        """Feed one trainer reading. Returns "open"/"close" when the gate changes."""
        prev = [w for _, w in self.readings][-3:] or [0]
        self.readings.append((t, watts))
        if not self.open:
            rise = watts - prev[-1]
            if rise >= cfg["start_rise_watts_per_s"] and watts >= cfg["start_baseline_factor"] * _median(prev):
                self.open, self.opened_at = True, t
                self.last_reason = f"sharp rise {prev[-1]} → {watts} W"
                return "open"
            return None

        if watts < cfg["stop_drop_ratio"] * _median(prev):
            return self._close(f"sharp drop {round(_median(prev))} → {watts} W")
        bar = self.bar_watts(cfg, t - self.opened_at)
        recent = _median([w for _, w in self.readings][-3:])
        if bar and recent < bar:
            return self._close(f"below the {round(bar)} W bar ({round(recent)} W)")
        return None

    def check_stale(self, t: float) -> str | None:
        if self.open and (not self.readings or t - self.readings[-1][0] > STALE_S):
            return self._close("no power readings")
        return None

    def _close(self, reason: str) -> str:
        self.open = False
        self.last_reason = reason
        return "close"

    def status(self, t: float, cfg: dict) -> dict:
        open_for = t - self.opened_at if self.open else 0.0
        return {
            "open": self.open,
            "open_for_s": round(open_for, 1),
            "bar_watts": round(self.bar_watts(cfg, open_for)) if self.open else 0,
            "reason": self.last_reason,
        }

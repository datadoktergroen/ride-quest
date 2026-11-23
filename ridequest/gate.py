"""The power gate: decides from trainer readings whether controller keys may reach WoW.

The gate is open while ANY of these holds (an OR gate):
  - a sharp rise in the last `rise_hold_s` seconds: a reading at least
    `start_rise_watts_per_s` above the previous one AND at least
    `start_baseline_factor` x the median of the previous 3 readings;
  - for each window [seconds, share]: the average over the last `seconds`
    is at least `share` x FTP (e.g. 3 s at 80%, 15 s at 70%).

A sharp drop (a reading below `stop_drop_ratio` x the median of the previous 3)
closes the gate at once and starts the averages afresh, so a high average from
before you stopped can't keep or reopen it. No readings for a few seconds closes it too.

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
        self.history: deque[tuple[float, int]] = deque()  # readings since the last sharp drop
        self.recent: deque[int] = deque(maxlen=3)          # last 3 readings, for rise/drop
        self.last_t = None
        self.last_rise = float("-inf")
        self.open = False
        self.opened_at = 0.0
        self.last_reason = ""
        self.why: list[str] = []      # which rules hold right now

    def window_average(self, t: float, seconds: float) -> float | None:
        """Average over the last `seconds`. A long window uses what there is so far,
        but never less than 3 s of riding (None until then)."""
        need = min(seconds, 3)
        if not self.history or self.history[0][0] > t - need + 1.5:
            return None
        ws = [w for ts, w in self.history if ts > t - seconds]
        return sum(ws) / len(ws) if ws else None

    def on_reading(self, t: float, watts: int, cfg: dict) -> str | None:
        """Feed one trainer reading. Returns "open"/"close" when the gate changes."""
        prev = list(self.recent) or [0]
        self.recent.append(watts)
        self.last_t = t

        if watts < cfg["stop_drop_ratio"] * _median(prev):
            # Sharp drop: stop now, and forget the old averages.
            self.history.clear()
            self.history.append((t, watts))
            self.last_rise = float("-inf")
            self.why = []
            if self.open:
                return self._set(False, f"sharp drop {round(_median(prev))} → {watts} W")
            return None

        self.history.append((t, watts))
        longest = max([s for s, _ in cfg["windows"]] + [cfg["rise_hold_s"]])
        while self.history and self.history[0][0] < t - longest - 2:
            self.history.popleft()

        if watts - prev[-1] >= cfg["start_rise_watts_per_s"] and watts >= cfg["start_baseline_factor"] * _median(prev):
            self.last_rise = t

        why = []
        if t - self.last_rise <= cfg["rise_hold_s"]:
            why.append("sharp rise")
        for seconds, share in cfg["windows"]:
            avg = self.window_average(t, seconds)
            if avg is not None and avg >= share * cfg["ftp_watts"]:
                why.append(f"{seconds} s ≥ {round(share * 100)}% FTP")
        self.why = why

        if why and not self.open:
            return self._set(True, " + ".join(why))
        if not why and self.open:
            return self._set(False, "every rule fell short")
        return None

    def check_stale(self, t: float) -> str | None:
        if self.open and (self.last_t is None or t - self.last_t > STALE_S):
            self.why = []
            return self._set(False, "no power readings")
        return None

    def _set(self, is_open: bool, reason: str) -> str:
        self.open = is_open
        self.last_reason = reason
        if is_open:
            self.opened_at = self.last_t or 0.0
        return "open" if is_open else "close"

    def status(self, t: float, cfg: dict) -> dict:
        windows = []
        for seconds, share in cfg["windows"]:
            avg = self.window_average(t, seconds)
            windows.append({"seconds": seconds, "bar": round(share * cfg["ftp_watts"]),
                            "avg": None if avg is None else round(avg)})
        return {
            "open": self.open,
            "open_for_s": round(t - self.opened_at, 1) if self.open else 0,
            "why": self.why,
            "windows": windows,
            "reason": self.last_reason,
        }

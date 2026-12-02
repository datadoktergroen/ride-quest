"""Central state: power opens the gate, buttons -> keys, plus what the UI shows."""
from __future__ import annotations

import asyncio
import logging
import re
import time
from collections import deque

from . import bar
from . import config as config_mod
from .gate import PowerGate
from .keys import KeyOutput, accessibility_trusted, frontmost_app
from .ride import RideRecorder

log = logging.getLogger("hub")
STALE_POWER_S = 3.0
TEST_MODE_GRACE_S = 1.0  # the page re-confirms every 250 ms while its test box has focus


LONG_PRESS = re.compile(r"\s*>\s*(\d+(?:\.\d+)?)\s*s\s+")


def split_long(action: str) -> tuple[str, float, str]:
    """'w >2s ctrl+s' -> ('w', 2.0, 'ctrl+s'): hold w; still held after 2 s, tap ctrl+s.
    Without '>': (action, 0, '')."""
    parts = LONG_PRESS.split(action, maxsplit=1)
    if len(parts) == 3:
        return parts[0].strip(), float(parts[1]), parts[2].strip()
    return action.strip(), 0.0, ""


class Hub:
    def __init__(self, cfg: dict, dry_run: bool = False, recorder: RideRecorder | None = None):
        self.config = cfg
        self.recorder = recorder or RideRecorder()
        self.keys = KeyOutput()
        self.keys.dry_run = dry_run
        self.paused = False

        self.ble_status = "Starting…"
        self.trainer: dict | None = None      # {addr, name, control}
        self.controllers: dict[str, dict] = {}  # addr -> {name, battery}
        self.gate = PowerGate()
        self._gate_just_closed = False
        self.watts: int | None = None
        self.cadence: float | None = None
        self.last_power_t = 0.0
        self.avg_watts = 0.0

        self.front_app = ""
        self.focused = True
        self.trusted: bool | None = None
        self.test_until = 0.0  # keys may go to the page's test box until this time
        self.learning = False
        self.learned: str | None = None
        self.events: deque[str] = deque(maxlen=30)
        self.pressed: set[str] = set()
        self.held_since: dict[str, float] = {}  # button -> when it went down (for long presses)
        self.long_fired: set[str] = set()
        self.button_holders: dict[str, set[str]] = {}  # button -> devices reporting it down
        self.known_buttons: set[str] = set(cfg["mappings"])

        self.ride_start = time.monotonic()
        self.open_seconds = 0.0
        self.work_joules = 0.0
        self._last_tick = time.monotonic()

    # ---- device lifecycle -------------------------------------------------

    def set_ble_status(self, s: str):
        self.ble_status = s

    def trainer_connected(self) -> bool:
        return self.trainer is not None

    def trainer_attached(self, addr, name, control_link):
        self.trainer = {"addr": addr, "name": name, "control": control_link}
        self.events.appendleft(f"Trainer connected: {name}")
        if control_link:
            asyncio.create_task(self._apply_grade())

    def controller_attached(self, addr, name):
        self.controllers[addr] = {"name": name, "battery": None}
        self.events.appendleft(f"Controller connected: {name}")

    def controller_battery(self, addr, level):
        if addr in self.controllers:
            self.controllers[addr]["battery"] = level

    def device_gone(self, addr):
        if self.trainer and self.trainer["addr"] == addr:
            self.events.appendleft(f"Trainer disconnected: {self.trainer['name']}")
            self.trainer = None
            self.watts = None
        if addr in self.controllers:
            self.events.appendleft(f"Controller disconnected: {self.controllers[addr]['name']}")
            del self.controllers[addr]

    def raw(self, name, kind, data: bytes):
        self.events.appendleft(f"{name} {kind}: {data.hex(' ')}")

    # ---- inputs -----------------------------------------------------------

    def on_power(self, watts: int, cadence: float | None):
        now = time.monotonic()
        self.watts = max(0, watts)
        self.cadence = cadence
        self.last_power_t = now
        self._gate_event(self.gate.on_reading(now, self.watts, self.config["gate"]))
        self.recorder.on_reading(time.time(), self.watts, cadence, self.gate.open)

    @property
    def gate_open(self) -> bool:
        return self.gate.open

    def _gate_event(self, event: str | None):
        if event == "open":
            self.events.appendleft(f"Gate open: {self.gate.last_reason}")
            self.recorder.on_gate_open()
        elif event == "close":
            self.events.appendleft(f"Gate closed: {self.gate.last_reason}")
            self._gate_just_closed = True

    def on_device_button(self, addr: str, button: str, down: bool):
        """Both Ride controllers report every press; merge them into one press."""
        holders = self.button_holders.setdefault(button, set())
        was_down = bool(holders)
        (holders.add if down else holders.discard)(addr)
        if bool(holders) != was_down:
            self.on_button(button, bool(holders))

    def on_button(self, button: str, down: bool):
        self.known_buttons.add(button)
        (self.pressed.add if down else self.pressed.discard)(button)
        if down and self.learning:
            self.learning = False
            self.learned = button
            self.events.appendleft(f"Learned button: {button}")
            return
        action = self.config["mappings"].get(button, "")
        if down:
            self.events.appendleft(f"▼ {button} → {action or '(unmapped)'}")
        if down:
            self.held_since[button] = time.monotonic()
            self.long_fired.discard(button)
        else:
            self.held_since.pop(button, None)
        action = bar.resolve(button, split_long(action)[0])
        if not action:
            return
        if action.startswith("@"):
            if down:
                self._special(action)
            return
        if down:
            if self._output_allowed():
                self.keys.press(f"btn:{button}", action)
                self.recorder.on_press(button)
        else:
            self.keys.release(f"btn:{button}")

    def _special(self, action: str):
        r = self.config["resistance"]
        if action == "@harder":
            r["grade_percent"] = min(20.0, r["grade_percent"] + r["step_percent"])
            asyncio.create_task(self._apply_grade())
        elif action == "@easier":
            r["grade_percent"] = max(-10.0, r["grade_percent"] - r["step_percent"])
            asyncio.create_task(self._apply_grade())
        elif action == "@pause":
            self.set_paused(not self.paused)

    async def _apply_grade(self):
        link = self.trainer and self.trainer.get("control")
        if not link:
            return
        try:
            await link.set_grade(self.config["resistance"]["grade_percent"])
        except Exception as e:
            log.warning("set grade failed: %s", e)

    def set_paused(self, paused: bool):
        self.paused = paused
        if paused:
            self.keys.release_all()
        self.events.appendleft("Paused" if paused else "Resumed")

    def update_config(self, cfg: dict):
        self.keys.release_all()  # a remap must not leave keys stuck down
        old_grade = self.config["resistance"]["grade_percent"]
        self.config = config_mod.save(cfg)
        self.known_buttons |= set(self.config["mappings"])
        if self.config["resistance"]["grade_percent"] != old_grade:
            asyncio.create_task(self._apply_grade())

    # ---- loop -------------------------------------------------------------

    def test_mode(self) -> bool:
        return time.monotonic() < self.test_until

    def ping_test_mode(self):
        """The page's test box has focus; keep test mode alive for a moment."""
        self.test_until = time.monotonic() + TEST_MODE_GRACE_S

    def _output_allowed(self) -> bool:
        return not self.paused and self.gate_open and (self.focused or self.test_mode())

    async def run(self):
        focus_check = 0.0
        while True:
            now = time.monotonic()
            if now - focus_check > 0.5:
                focus_check = now
                self.front_app = await asyncio.to_thread(frontmost_app)
                self.trusted = accessibility_trusted()
                target = self.config["target_app"].strip().lower()
                self.focused = not target or target in self.front_app.lower()
            self._tick(now)
            await asyncio.sleep(0.1)

    def _tick(self, now: float):
        dt = now - self._last_tick
        self._last_tick = now
        gate = self.config["gate"]

        stale = now - self.last_power_t > STALE_POWER_S
        if stale:
            self.watts = None if self.trainer is None else 0
        self.avg_watts = float(self.watts or 0)
        self._gate_event(self.gate.check_stale(now))
        self.recorder.tick(time.time())
        just_closed, self._gate_just_closed = self._gate_just_closed, False

        if not stale and self.watts:
            self.work_joules += self.watts * dt
        if self.gate_open:
            self.open_seconds += dt

        if not self._output_allowed():
            self.keys.release_all()  # gate closed, paused, or WoW not in front
            stop_key = gate.get("stop_key", "")
            if just_closed and stop_key and not self.paused and (self.focused or self.test_mode()):
                # Releasing keys doesn't end WoW's autorun; a tap of a movement key does.
                self.keys.tap("__gate_stop__", stop_key)
        else:
            # Buttons still held when the gate (re)opens or WoW comes back to the
            # front start working again, so holding forward keeps you moving.
            for button in sorted(self.pressed):
                main, secs, long = split_long(self.config["mappings"].get(button, ""))
                action = bar.resolve(button, main)
                if action and not action.startswith("@") and not self.keys.is_held(f"btn:{button}"):
                    self.keys.press(f"btn:{button}", action)
                # Held long enough: tap the long-press action once (e.g. up held 2 s = autorun).
                since = self.held_since.get(button)
                if long and since is not None and button not in self.long_fired and now - since >= secs:
                    self.long_fired.add(button)
                    self.events.appendleft(f"▼ {button} held {secs:g} s → {long}")
                    long = bar.resolve(button, long)
                    if long.startswith("@"):
                        self._special(long)
                    elif long:
                        self.keys.tap(f"long:{button}", long)

    def snapshot(self) -> dict:
        learned, self.learned = self.learned, None
        return {
            "ble_status": self.ble_status,
            "trainer": self.trainer and {"name": self.trainer["name"], "control": bool(self.trainer["control"])},
            "controllers": list(self.controllers.values()),
            "watts": self.watts,
            "cadence": self.cadence,
            "avg_watts": round(self.avg_watts),
            "gate_open": self.gate_open,
            "gate": self.gate.status(time.monotonic(), self.config["gate"]),
            "paused": self.paused,
            "front_app": self.front_app,
            "focused": self.focused,
            "test_mode": self.test_mode(),
            "trusted": self.trusted,
            "learning": self.learning,
            "learned": learned,
            "pressed": sorted(self.pressed),
            "buttons": sorted(self.known_buttons),
            "keys_sent": self.keys.sent,
            "dry_run": self.keys.dry_run,
            "events": list(self.events),
            "stats": {
                "elapsed_s": round(time.monotonic() - self.ride_start),
                "open_s": round(self.open_seconds),
                "kj": round(self.work_joules / 1000, 1),
            },
            "ride": self.recorder.status(),
            "config": self.config,
            "bar_slots": {b: bar.describe(b) for b in bar.BAR},
        }

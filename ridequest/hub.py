"""Central state: power -> movement, buttons -> keys, plus what the UI shows."""
from __future__ import annotations

import asyncio
import logging
import time
from collections import deque

from . import config as config_mod
from .keys import KeyOutput, accessibility_trusted, frontmost_app

log = logging.getLogger("hub")
MOVE_SOURCE = "__movement__"
WALK_SOURCE = "__walk_toggle__"
STALE_POWER_S = 3.0
TEST_MODE_GRACE_S = 1.0  # the page re-confirms every 250 ms while its test box has focus


class Hub:
    def __init__(self, cfg: dict, dry_run: bool = False):
        self.config = cfg
        self.keys = KeyOutput()
        self.keys.dry_run = dry_run
        self.paused = False

        self.ble_status = "Starting…"
        self.trainer: dict | None = None      # {addr, name, control}
        self.controllers: dict[str, dict] = {}  # addr -> {name, battery}
        self.power_samples: deque[tuple[float, int]] = deque()
        self.watts: int | None = None
        self.cadence: float | None = None
        self.last_power_t = 0.0
        self.avg_watts = 0.0
        self.moving = False
        self.walking = False  # the mode we believe the game is in (starts running)

        self.front_app = ""
        self.focused = True
        self.trusted: bool | None = None
        self.test_until = 0.0  # keys may go to the page's test box until this time
        self.learning = False
        self.learned: str | None = None
        self.events: deque[str] = deque(maxlen=30)
        self.pressed: set[str] = set()
        self.button_holders: dict[str, set[str]] = {}  # button -> devices reporting it down
        self.known_buttons: set[str] = set(cfg["mappings"])

        self.ride_start = time.monotonic()
        self.moving_seconds = 0.0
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
        self.power_samples.append((now, self.watts))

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
        if not action:
            return
        if action.startswith("@"):
            if down:
                self._special(action)
            return
        if down:
            if self._output_allowed():
                self.keys.press(f"btn:{button}", action)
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
        return not self.paused and (self.focused or self.test_mode())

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
            if not self._output_allowed():
                self.keys.release_all()
            self._tick(now)
            await asyncio.sleep(0.1)

    def _tick(self, now: float):
        dt = now - self._last_tick
        self._last_tick = now
        mv = self.config["movement"]

        while self.power_samples and now - self.power_samples[0][0] > mv["smoothing_seconds"]:
            self.power_samples.popleft()
        stale = now - self.last_power_t > STALE_POWER_S
        if stale:
            self.watts = None if self.trainer is None else 0
            self.avg_watts = 0.0
        elif self.power_samples:
            self.avg_watts = sum(w for _, w in self.power_samples) / len(self.power_samples)

        if self.avg_watts >= mv["threshold_watts"]:
            self.moving = True
        elif self.avg_watts < mv["threshold_watts"] - mv["hysteresis_watts"]:
            self.moving = False

        if not stale and self.watts:
            self.work_joules += self.watts * dt
        if self.moving:
            self.moving_seconds += dt

        want = mv["enabled"] and self.moving and self._output_allowed()
        held = self.keys.is_held(MOVE_SOURCE)
        if want and not held:
            self.keys.press(MOVE_SOURCE, mv["key"])
        elif not want and held:
            self.keys.release(MOVE_SOURCE)
        if want:
            self._update_gait(mv)

    def _update_gait(self, mv: dict):
        """Walk below the run threshold, run above it.

        WoW only has a run/walk *toggle*, so we track the mode we put the game in
        (it starts out running) and tap the toggle when the wanted mode changes.
        """
        if not mv.get("walk_enabled"):
            want_walk = False
        elif self.walking:  # stay walking until clearly above the run threshold
            want_walk = self.avg_watts < mv["run_threshold_watts"]
        else:
            want_walk = self.avg_watts < mv["run_threshold_watts"] - mv["hysteresis_watts"]
        if want_walk != self.walking:
            self.keys.tap(WALK_SOURCE, mv["walk_toggle_key"])
            self.walking = want_walk
            self.events.appendleft("Walking" if want_walk else "Running")

    def resync_gait(self):
        """The player says the game is running now (e.g. after toggling by hand)."""
        self.walking = False

    def snapshot(self) -> dict:
        learned, self.learned = self.learned, None
        return {
            "ble_status": self.ble_status,
            "trainer": self.trainer and {"name": self.trainer["name"], "control": bool(self.trainer["control"])},
            "controllers": list(self.controllers.values()),
            "watts": self.watts,
            "cadence": self.cadence,
            "avg_watts": round(self.avg_watts),
            "moving": self.moving,
            "walking": self.walking,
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
                "moving_s": round(self.moving_seconds),
                "kj": round(self.work_joules / 1000, 1),
            },
            "config": self.config,
        }

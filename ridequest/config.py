from __future__ import annotations

import copy
import json
from pathlib import Path

CONFIG_PATH = Path.home() / ".ride-quest" / "config.json"

# Mapping values: a key combo ("1", "shift+tab", "space"), a special action, or
# "main >Ns long" (hold main; still held after N s: tap long once). Special actions:
#   @harder / @easier  -> raise / lower trainer resistance (simulated grade) by one step
#   @pause             -> stop / resume all output
#   @bar, @autorun, @target_enemy, @target_friend, @interact, @back -> see ridequest/bar.py
DEFAULTS = {
    "wow_folder": "/Applications/World of Warcraft/_forever_",  # for the route-logging addon
    "target_app": "Wow",  # macOS window owner name of WoW; keys only go out while this app is in front; "" = any app
    # Pedalling is the gate: controller keys only reach WoW while it is open (see gate.py).
    "gate": {
        "ftp_watts": 200,
        "start_rise_watts_per_s": 50,   # open on a rise of at least this per reading...
        "start_baseline_factor": 1.5,   # ...that also lands at 1.5x the median of the last 3
        "stop_drop_ratio": 0.5,         # close when a reading falls below half the recent median
        "rise_hold_s": 3,               # a sharp rise keeps the gate open this long on its own
        "windows": [[3, 0.80], [15, 0.70]],  # OR: average over [seconds] at least [share] of FTP
        "stop_key": "w",  # tapped when the gate closes: cancels autorun ("" = off)
    },
    "resistance": {"grade_percent": 1.0, "step_percent": 1.0},
    # The Ride Quest bar setup (see README): "@bar" presses the button's place on the
    # addon's controller-shaped bar; the other @ actions are keys the addon binds.
    "mappings": {
        "up": "w >2s @autorun",   # forward; hold 2 s to start autorun
        "down": "s",
        "left": "@bar",
        "right": "@bar",
        "a": "@bar",
        "b": "@bar",
        "y": "@bar",
        "z": "@bar",
        "shift_up_right": "@bar",
        "shift_down_right": "@bar",
        "third_right": "@bar",
        "third_left": "@bar",
        "shift_up_left": "@target_enemy",
        "shift_down_left": "@target_friend",
        "powerup_right": "g",
        "powerup_left": "shift+m",
        "paddle_left_out": "q",   # left front bar: strafe left / right
        "paddle_left_in": "e",
        "paddle_right_in": "@interact",  # right front bar: NPC catch-alls (addon)
        "paddle_right_out": "@back",
    },
    "trainer_name_filter": "",
    "controller_name_filter": "",
}


def _merge(base: dict, override: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in override.items():
        if k == "mappings":
            out[k] = dict(v)  # mappings are replaced wholesale, so deletions stick
        elif isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _merge(out[k], v)
        else:
            out[k] = v
    return out


OLD_GATE_KEYS = ("threshold_watts", "hysteresis_watts", "smoothing_seconds", "stages")


def _migrate(saved: dict) -> dict:
    """Drop settings from older versions: pedal-to-move ("movement") and the plain
    threshold gate. The staged gate starts from its defaults; mappings are kept."""
    saved.pop("movement", None)
    gate = saved.get("gate")
    if isinstance(gate, dict):
        saved["gate"] = {k: v for k, v in gate.items() if k not in OLD_GATE_KEYS}
    return saved


def load() -> dict:
    if CONFIG_PATH.exists():
        try:
            return _merge(DEFAULTS, _migrate(json.loads(CONFIG_PATH.read_text())))
        except (OSError, json.JSONDecodeError):
            pass
    return copy.deepcopy(DEFAULTS)


def save(cfg: dict) -> dict:
    cfg = _merge(DEFAULTS, _migrate(dict(cfg)))
    CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
    CONFIG_PATH.write_text(json.dumps(cfg, indent=2))
    return cfg

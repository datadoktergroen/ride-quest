from __future__ import annotations

import copy
import json
from pathlib import Path

CONFIG_PATH = Path.home() / ".ride-quest" / "config.json"

# Mapping values: a key combo ("1", "shift+tab", "space") or a special action:
#   @harder / @easier  -> raise / lower trainer resistance (simulated grade) by one step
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
    "mappings": {
        "left": "ctrl+t",   # bind WoW "Target Nearest Friendly" to Ctrl+T
        "right": "ctrl+y",  # bind an "accept quest" macro to Ctrl+Y (see README)
        "up": "w",          # forward (only while the gate is open)
        "down": "tab",
        "a": "1",
        "b": "2",
        "y": "3",
        "z": "4",
        "shift_up_right": "5",
        "shift_down_right": "space",  # jump
        "shift_up_left": "@harder",
        "shift_down_left": "@easier",
        "third_left": "",
        "third_right": "ctrl+u",  # bind a /click StaticPopup1Button1 macro to Ctrl+U (confirm dialogs)
        "powerup_right": "g",
        "powerup_left": "shift+m",
        "paddle_left_out": "a",   # left front bar steers: push out = turn left
        "paddle_left_in": "d",    #                         push in  = turn right
        "paddle_right_in": "f",   # right front bar: bind WoW's "Interact With Target" to F
        "paddle_right_out": "f",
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

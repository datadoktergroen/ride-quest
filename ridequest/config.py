from __future__ import annotations

import copy
import json
from pathlib import Path

CONFIG_PATH = Path.home() / ".ride-quest" / "config.json"

# Mapping values: a key combo ("1", "shift+tab", "space") or a special action:
#   @harder / @easier  -> raise / lower trainer resistance (simulated grade) by one step
DEFAULTS = {
    "target_app": "Wow",  # macOS window owner name of WoW; keys only go out while this app is in front; "" = any app
    "movement": {
        "enabled": True,
        "key": "w",
        "threshold_watts": 60,          # start moving (walking) at this average power
        "hysteresis_watts": 15,
        "smoothing_seconds": 2.0,
        "walk_enabled": True,
        "run_threshold_watts": 120,     # run at or above this, walk below it
        "walk_toggle_key": "num_divide",  # WoW's default Toggle Run/Walk key (Numpad /)
    },
    "resistance": {"grade_percent": 1.0, "step_percent": 1.0},
    "mappings": {
        "left": "ctrl+t",   # bind WoW "Target Nearest Friendly" to Ctrl+T
        "right": "ctrl+y",  # bind an "accept quest" macro to Ctrl+Y (see README)
        "up": "space",
        "down": "tab",
        "a": "1",
        "b": "2",
        "y": "3",
        "z": "4",
        "shift_up_right": "5",
        "shift_down_right": "6",
        "shift_up_left": "@harder",
        "shift_down_left": "@easier",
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


def load() -> dict:
    if CONFIG_PATH.exists():
        try:
            return _merge(DEFAULTS, json.loads(CONFIG_PATH.read_text()))
        except (OSError, json.JSONDecodeError):
            pass
    return copy.deepcopy(DEFAULTS)


def save(cfg: dict) -> dict:
    cfg = _merge(DEFAULTS, cfg)
    CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
    CONFIG_PATH.write_text(json.dumps(cfg, indent=2))
    return cfg

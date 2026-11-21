from __future__ import annotations

import copy
import json
from pathlib import Path

CONFIG_PATH = Path.home() / ".ride-quest" / "config.json"

# Mapping values: a key combo ("1", "shift+tab", "space") or a special action:
#   @harder / @easier  -> raise / lower trainer resistance (simulated grade) by one step
DEFAULTS = {
    "target_app": "Wow",  # macOS window owner name of WoW; keys only go out while this app is in front; "" = any app
    # Pedalling is the gate: controller keys only go out while the average power
    # is at or above the threshold. Below threshold minus hysteresis, it closes again.
    "gate": {
        "threshold_watts": 60,
        "hysteresis_watts": 15,
        "smoothing_seconds": 0.5,  # the Kickr sends 1 reading/s, so this means "latest reading"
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


def _migrate(saved: dict) -> dict:
    """Older configs had pedal-to-move settings under "movement"; keep their thresholds."""
    old = saved.pop("movement", None)
    if isinstance(old, dict) and "gate" not in saved:
        saved["gate"] = {k: old[k] for k in ("threshold_watts", "hysteresis_watts", "smoothing_seconds") if k in old}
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

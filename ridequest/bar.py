"""The Ride Quest bar: the addon's action bar laid out like the Zwift Ride.

Map a controller button to "@bar" and Ride Quest presses that button's place on the
bar, using a key your laptop doesn't have (numpad, F14-F15), so it never clashes with
typing or your own WoW keybinds. The bar shows main bar slots 1-12, so it follows your
form like the main bar does. Must match RIDEQUEST_BAR_LAYOUT in wow-addon/RideQuest/Bar.lua.
"""
from __future__ import annotations

# controller button -> (main bar slot, key Ride Quest sends)
BAR = {
    "a": (1, "num1"),
    "b": (2, "num2"),
    "y": (3, "num3"),
    "z": (4, "num4"),
    "shift_up_right": (5, "num5"),
    "shift_down_right": (6, "num6"),
    "third_right": (7, "num7"),
    "shift_up_left": (8, "num8"),
    "shift_down_left": (9, "num9"),
    "third_left": (10, "num0"),
    "left": (11, "f14"),
    "right": (12, "f15"),
}


# Actions the addon binds to a key of its own (see Bar.lua): action -> key Ride Quest sends.
# Must match RIDEQUEST_COMMAND_KEYS in Bar.lua.
ADDON_ACTIONS = {
    "@autorun": "f16",         # Start Autorun
    "@target_enemy": "f17",    # Target Nearest Enemy
    "@target_friend": "f18",   # Target Nearest Friend
    # RIDEQUEST_INTERACT_KEYS in Bar.lua: catch-alls for NPCs (the addon swaps what they do).
    "@interact": "num_plus",   # advance the open quest/chat/loot window, else Interact
    "@back": "num_minus",      # close the open window, else clear target
}


def wow_key(key: str) -> str:
    """Our key name -> WoW's name for it: num1 -> NUMPAD1, num_plus -> NUMPADPLUS, f14 -> F14."""
    return "NUMPAD" + key[3:].lstrip("_").upper() if key.startswith("num") else key.upper()


def resolve(button: str, action: str) -> str:
    """'@bar' -> the key for that button's place on the bar; '@autorun', '@target_enemy'
    etc. -> the key the addon binds to that command; anything else unchanged. A button without a place on the bar resolves
    to '' (does nothing)."""
    if action in ADDON_ACTIONS:
        return ADDON_ACTIONS[action]
    if action != "@bar":
        return action
    return BAR[button][1] if button in BAR else ""


def describe(button: str) -> str | None:
    """'bar slot 3 (num3)' for the UI, or None when the button has no place on the bar."""
    if button not in BAR:
        return None
    slot, key = BAR[button]
    return f"bar slot {slot} ({key})"

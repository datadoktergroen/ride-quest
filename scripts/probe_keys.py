"""Sends the keys a laptop keyboard doesn't have (F13-F20, numpad) to WoW, so the
addon's /rq probe can log which ones arrive and what WoW calls them.

1. In WoW: /rq probe, then close chat (Esc).
2. Run this, press Enter here, switch back to WoW. It starts 3 s after WoW is in front.
3. When it's done: in WoW, shift into a form and back, then /reload.

For /rq probe pad: scripts/probe_keys.py --keys num5
"""
from __future__ import annotations

import sys
import time

from pynput.keyboard import Controller, Key, KeyCode

from ridequest import config
from ridequest.keys import MAC_NUMPAD, frontmost_app

MAC_F = {"f13": 105, "f14": 107, "f15": 113, "f16": 106, "f17": 64, "f18": 79, "f19": 80, "f20": 90}
SINGLE = list(MAC_F) + [k for k in MAC_NUMPAD if k not in ("num_clear", "num_enter")]
COMBOS = [("ctrl", "f13"), ("shift", "f14"), ("alt", "f15"), ("ctrl", "num1"), ("shift", "num2"), ("alt", "num3")]
MODS = {"ctrl": Key.ctrl, "shift": Key.shift, "alt": Key.alt}


def code(name: str) -> KeyCode:
    return KeyCode.from_vk(MAC_F.get(name) or MAC_NUMPAD[name])


def main():
    # --keys num5 (or several, comma-separated): send only these, e.g. for /rq probe pad.
    only = sys.argv[sys.argv.index("--keys") + 1].split(",") if "--keys" in sys.argv else None
    steps = [(None, k) for k in only] if only else [(None, k) for k in SINGLE] + COMBOS
    target = config.load().get("target_app") or "Wow"
    input(f"Press Enter, then switch to WoW ({target}). Sending starts 3 s after it's in front.")
    deadline = time.time() + 120
    while frontmost_app() != target:
        if time.time() > deadline:
            sys.exit("WoW didn't come to the front within 2 minutes; nothing sent.")
        time.sleep(0.2)
    time.sleep(3)
    kb = Controller()
    for i, step in enumerate(steps, 1):
        front = frontmost_app()
        if front != target:
            print(f"   {front!r} is in front now (after the last key); waiting up to 10 s for WoW", flush=True)
            for _ in range(50):
                time.sleep(0.2)
                if frontmost_app() == target:
                    break
            else:
                sys.exit(f"WoW didn't come back; stopped after {i - 1} keys.")
        mod, key = step
        if mod:
            kb.press(MODS[mod])
        kb.press(code(key))
        time.sleep(0.05)
        kb.release(code(key))
        if mod:
            kb.release(MODS[mod])
        print(f"{i:2d} sent {mod + '+' if mod else ''}{key}", flush=True)
        time.sleep(0.4)
    print("Done. In WoW: shift into a form and back, then /reload.")


if __name__ == "__main__":
    main()

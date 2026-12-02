"""Synthetic keyboard output with hold semantics and a focus guard."""
from __future__ import annotations

import logging
import sys

log = logging.getLogger("keys")

try:
    from pynput.keyboard import Controller, Key, KeyCode
except Exception as e:  # pragma: no cover - missing permissions / headless
    Controller = None
    log.warning("pynput unavailable: %s", e)

ALIASES = {
    "ctrl": "ctrl", "control": "ctrl", "alt": "alt", "option": "alt", "opt": "alt",
    "cmd": "cmd", "command": "cmd", "shift": "shift",
    "esc": "esc", "escape": "esc", "enter": "enter", "return": "enter",
    "space": "space", "tab": "tab", "backspace": "backspace", "delete": "delete",
    "up": "up", "down": "down", "left": "left", "right": "right",
    "home": "home", "end": "end", "pageup": "page_up", "pagedown": "page_down",
    **{f"f{i}": f"f{i}" for i in range(1, 20)},  # F13+ only exist virtually on a laptop
}


# macOS virtual key codes for the top number row (kVK_ANSI_*).
MAC_NUMBER_ROW = {"1": 18, "2": 19, "3": 20, "4": 21, "5": 23, "6": 22, "7": 26, "8": 28, "9": 25, "0": 29}

# Numeric keypad keys (kVK_ANSI_Keypad*). Laptops have no keypad, but WoW binds some
# defaults there (Toggle Run/Walk = Numpad /), and macOS still accepts these codes.
MAC_NUMPAD = {
    **{f"num{d}": vk for d, vk in zip("0123456789", (82, 83, 84, 85, 86, 87, 88, 89, 91, 92))},
    "num_divide": 75, "num_multiply": 67, "num_minus": 78, "num_plus": 69,
    "num_enter": 76, "num_decimal": 65, "num_equals": 81, "num_clear": 71,
}


def parse_combo(combo: str) -> list[str]:
    """'shift+1' -> ['shift', '1']. Empty string -> []."""
    parts = [x.strip().lower() for x in combo.split("+") if x.strip()]
    out = []
    for part in parts:
        if part in ALIASES:
            out.append(ALIASES[part])
        elif part in MAC_NUMPAD:
            out.append(part)
        elif len(part) == 1:
            out.append(part)
        else:
            raise ValueError(f"unknown key '{part}'")
    return out


_MAC_KEYCODES: dict[str, int] | None = None


def _mac_keycodes() -> dict[str, int]:
    """Character -> macOS key code for the current keyboard layout (unshifted)."""
    global _MAC_KEYCODES
    if _MAC_KEYCODES is None:
        try:
            from pynput._util.darwin import get_unicode_to_keycode_map
            _MAC_KEYCODES = dict(get_unicode_to_keycode_map())
        except Exception:  # pragma: no cover
            _MAC_KEYCODES = {}
    return _MAC_KEYCODES


def accessibility_trusted() -> bool | None:
    """True if macOS lets this process type into other apps (Accessibility permission)."""
    if sys.platform != "darwin":
        return None
    try:
        from ApplicationServices import AXIsProcessTrusted
        return bool(AXIsProcessTrusted())
    except Exception:  # pragma: no cover
        return None


def frontmost_app() -> str:
    """Name of the app that owns the frontmost normal window (macOS)."""
    if sys.platform != "darwin":
        return ""
    try:
        import Quartz
        opts = Quartz.kCGWindowListOptionOnScreenOnly | Quartz.kCGWindowListExcludeDesktopElements
        for w in Quartz.CGWindowListCopyWindowInfo(opts, Quartz.kCGNullWindowID) or []:
            if w.get("kCGWindowLayer", 1) == 0:
                return str(w.get("kCGWindowOwnerName", ""))
    except Exception as e:  # pragma: no cover
        log.debug("frontmost lookup failed: %s", e)
    return ""


class KeyOutput:
    """Press/release keys per *source* (one per controller button).

    Keys are reference counted, so two sources holding the same key don't release
    each other's press.
    """

    def __init__(self):
        self.kb = Controller() if Controller else None
        self.held: dict[str, list[str]] = {}   # source -> keys it holds
        self.counts: dict[str, int] = {}       # key -> number of sources holding it
        self.dry_run = False                   # log only, don't type
        self.sent: list[str] = []              # recent output, for the UI

    def _to_pynput(self, k: str):
        if sys.platform == "darwin" and k in MAC_NUMBER_ROW:
            # Looking digits up by character yields the numeric keypad codes, which
            # games bind separately (NUMPAD1 vs 1). Send the number-row keys instead.
            return KeyCode.from_vk(MAC_NUMBER_ROW[k])
        if k in MAC_NUMPAD:
            return KeyCode.from_vk(MAC_NUMPAD[k])
        if len(k) == 1:
            if sys.platform == "darwin":
                # Send the physical key code. By character, pynput upper-cases the
                # letter while Shift is held, finds no key code for "L" and falls back
                # to code 0, which is the A key: Ctrl+Shift+L arrived in WoW as an A press.
                vk = _mac_keycodes().get(k)
                if vk is not None:
                    return KeyCode.from_vk(vk)
            return KeyCode.from_char(k)
        return getattr(Key, k)

    def _down(self, k: str):
        self.counts[k] = self.counts.get(k, 0) + 1
        if self.counts[k] == 1:
            self._emit(k, True)

    def _up(self, k: str):
        n = self.counts.get(k, 0) - 1
        if n <= 0:
            self.counts.pop(k, None)
            self._emit(k, False)
        else:
            self.counts[k] = n

    def _emit(self, k: str, down: bool):
        self.sent = (self.sent + [("↓" if down else "↑") + k])[-12:]
        if self.dry_run or not self.kb:
            return
        try:
            key = self._to_pynput(k)
            self.kb.press(key) if down else self.kb.release(key)
        except Exception as e:
            log.warning("key %s failed: %s", k, e)

    def press(self, source: str, combo: str):
        if source in self.held:
            return
        try:
            keys = parse_combo(combo)
        except ValueError as e:
            log.warning("%s", e)
            return
        self.held[source] = keys
        for k in keys:  # modifiers are written first in a combo, so they go down first
            self._down(k)

    def release(self, source: str):
        for k in reversed(self.held.pop(source, [])):
            self._up(k)

    def tap(self, source: str, combo: str):
        self.press(source, combo)
        self.release(source)

    def is_held(self, source: str) -> bool:
        return source in self.held

    def release_all(self):
        for source in list(self.held):
            self.release(source)

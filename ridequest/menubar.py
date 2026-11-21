"""macOS menu bar item: live watts and gait, plus a small menu.

Runs as its own process (AppKit wants the main thread; Ride Quest's main thread runs
asyncio) and reads the same /api/state the web page uses. It quits by itself once
Ride Quest stops answering.
"""
from __future__ import annotations

import argparse
import json
import urllib.request
import webbrowser

import objc
from AppKit import (
    NSApplication,
    NSApplicationActivationPolicyAccessory,
    NSFont,
    NSMenu,
    NSMenuItem,
    NSStatusBar,
    NSVariableStatusItemLength,
)
from Foundation import NSObject, NSTimer

POLL_S = 0.5
GIVE_UP_S = 15  # quit after this long without an answer from Ride Quest


def status_title(s: dict | None) -> str:
    """What the menu bar shows, e.g. '🏃 186 W'."""
    if s is None:
        return "🚴 –"
    if s.get("paused"):
        return f"⏸ {s.get('avg_watts', 0)} W"
    if s.get("watts") is None:
        return "🚴 no trainer"
    icon = "🧍"
    if s.get("moving"):
        icon = "🚶" if s.get("walking") else "🏃"
    return f"{icon} {s.get('avg_watts', 0)} W"


class Bar(NSObject):
    def initWithPort_(self, port):
        self = objc.super(Bar, self).init()
        if self is None:
            return None
        self.base = f"http://127.0.0.1:{port}"
        self.misses = 0
        self.last = None

        self.item = NSStatusBar.systemStatusBar().statusItemWithLength_(NSVariableStatusItemLength)
        self.item.button().setFont_(NSFont.monospacedDigitSystemFontOfSize_weight_(13, 0.0))
        self.item.button().setTitle_(status_title(None))

        menu = NSMenu.alloc().init()
        self.detail = NSMenuItem.alloc().initWithTitle_action_keyEquivalent_("Connecting…", None, "")
        self.detail.setEnabled_(False)
        menu.addItem_(self.detail)
        menu.addItem_(NSMenuItem.separatorItem())
        for title, action in (("Open Ride Quest", "openPage:"), ("Pause keys", "togglePause:")):
            mi = NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(title, action, "")
            mi.setTarget_(self)
            menu.addItem_(mi)
            if action == "togglePause:":
                self.pause_item = mi
        menu.addItem_(NSMenuItem.separatorItem())
        quit_item = NSMenuItem.alloc().initWithTitle_action_keyEquivalent_("Hide this icon", "quit:", "")
        quit_item.setTarget_(self)
        menu.addItem_(quit_item)
        self.item.setMenu_(menu)

        NSTimer.scheduledTimerWithTimeInterval_target_selector_userInfo_repeats_(
            POLL_S, self, "tick:", None, True)
        return self

    def tick_(self, _timer):
        try:
            with urllib.request.urlopen(self.base + "/api/state", timeout=0.4) as r:
                s = json.load(r)
            self.misses = 0
        except Exception:
            s = None
            self.misses += 1
            if self.misses * POLL_S > GIVE_UP_S:
                NSApplication.sharedApplication().terminate_(None)
                return
        self.last = s
        self.item.button().setTitle_(status_title(s))
        if s:
            cad = s.get("cadence")
            st = s.get("stats", {})
            self.detail.setTitle_(
                f"{s.get('watts') or 0} W now · {round(cad) if cad else '–'} rpm · "
                f"moving {st.get('moving_s', 0) // 60} min · {st.get('kj', 0)} kJ")
            self.pause_item.setTitle_("Resume keys" if s.get("paused") else "Pause keys")
        else:
            self.detail.setTitle_("Ride Quest not reachable")

    def openPage_(self, _sender):
        webbrowser.open(self.base)

    def togglePause_(self, _sender):
        paused = not (self.last or {}).get("paused", False)
        req = urllib.request.Request(self.base + "/api/pause", json.dumps({"paused": paused}).encode(),
                                     {"Content-Type": "application/json"})
        try:
            urllib.request.urlopen(req, timeout=1).close()
        except Exception:
            pass

    def quit_(self, _sender):
        NSApplication.sharedApplication().terminate_(None)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8777)
    args = ap.parse_args()
    app = NSApplication.sharedApplication()
    app.setActivationPolicy_(NSApplicationActivationPolicyAccessory)  # no Dock icon
    bar = Bar.alloc().initWithPort_(args.port)  # noqa: F841  (keep a reference)
    app.run()


if __name__ == "__main__":
    main()

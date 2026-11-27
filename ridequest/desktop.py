"""Ride Quest as a macOS app: its own window, a Dock icon and the watts in the menu bar.

AppKit owns the main thread; the hub, Bluetooth and the local web server run in an
asyncio loop on a background thread. The window is a WKWebView on that same page.
Links to other sites open in your browser; downloads land in ~/Downloads.
"""
from __future__ import annotations

import argparse
import asyncio
import logging
import re
import subprocess
import threading
import urllib.request
from pathlib import Path

import objc
from AppKit import (
    NSAlert,
    NSApp,
    NSApplication,
    NSApplicationActivationPolicyRegular,
    NSBackingStoreBuffered,
    NSMakeRect,
    NSMenu,
    NSMenuItem,
    NSWindow,
    NSWindowStyleMaskClosable,
    NSWindowStyleMaskMiniaturizable,
    NSWindowStyleMaskResizable,
    NSWindowStyleMaskTitled,
    NSWorkspace,
)
from Foundation import NSURL, NSObject, NSURLRequest
from PyObjCTools import AppHelper
from WebKit import WKWebView, WKWebViewConfiguration

from . import app as server
from .menubar import Bar

log = logging.getLogger("desktop")
LOG_PATH = Path.home() / ".ride-quest" / "ride-quest.log"
CANCEL, ALLOW = 0, 1  # WKNavigationActionPolicy


class Server:
    """The asyncio side, on its own thread."""

    def __init__(self, args):
        self.args, self.url, self.error = args, None, None
        self.ready = threading.Event()
        self.loop = self.task = None
        self.thread = threading.Thread(target=self._run, name="ride-quest", daemon=True)

    def _run(self):
        async def go():
            self.loop = asyncio.get_running_loop()
            self.task = asyncio.current_task()
            await server.amain(self.args, on_ready=self._on_ready)
        try:
            asyncio.run(go())
        except asyncio.CancelledError:
            pass
        except Exception as e:  # noqa: BLE001  (shown to the user)
            log.exception("Ride Quest stopped")
            self.error = e
        finally:
            self.ready.set()

    def _on_ready(self, url):
        self.url = url
        self.ready.set()

    def start(self):
        self.thread.start()

    def stop(self):
        """Release held keys and save the current ride before the app exits."""
        if self.loop and self.task and not self.task.done():
            self.loop.call_soon_threadsafe(self.task.cancel)
            self.thread.join(timeout=5)


def _filename(resp, url: str) -> str:
    m = re.search(r'filename="?([^";]+)"?', resp.headers.get("Content-Disposition", ""))
    if m:
        return Path(m.group(1)).name
    parts = [p for p in url.split("?")[0].split("/") if p]
    return "ridequest-" + "-".join(parts[-2:])


def download(url: str):
    """Save a file from the page to ~/Downloads and show it in Finder."""
    def go():
        try:
            with urllib.request.urlopen(url, timeout=60) as r:
                name, data = _filename(r, url), r.read()
            folder = Path.home() / "Downloads"
            dest, n = folder / name, 1
            while dest.exists():
                dest, n = folder / f"{Path(name).stem} ({n}){Path(name).suffix}", n + 1
            dest.write_bytes(data)
            subprocess.run(["open", "-R", str(dest)], check=False)
        except Exception:  # noqa: BLE001
            log.exception("Download failed: %s", url)
    threading.Thread(target=go, daemon=True).start()


def open_external(url):
    NSWorkspace.sharedWorkspace().openURL_(url if isinstance(url, NSURL) else NSURL.URLWithString_(url))


class Delegate(NSObject):
    """App, window and web view delegate in one."""

    def initWithServer_(self, srv):
        self = objc.super(Delegate, self).init()
        if self is None:
            return None
        self.srv = srv
        self.window = self.web = self.bar = None
        return self

    # ---- app ---------------------------------------------------------------

    def applicationDidFinishLaunching_(self, _note):
        self.srv.start()
        self.srv.ready.wait(timeout=20)
        if not self.srv.url:
            err = self.srv.error
            if isinstance(err, OSError) and err.errno == 48:
                msg = (f"Port {self.srv.args.port} is already in use. Is Ride Quest already running "
                       "(maybe in a terminal)? Quit that one and open the app again.")
            else:
                msg = f"Ride Quest couldn't start: {err or 'timed out'}\n\nLog: {LOG_PATH}"
            self.alert("Ride Quest couldn't start", msg)
            NSApp.terminate_(None)
            return
        self.build_window()
        self.bar = Bar.alloc().initWithPort_opener_(self.srv.args.port, self.showWindow)

    def applicationShouldHandleReopen_hasVisibleWindows_(self, _app, _visible):
        self.showWindow()
        return True

    def applicationShouldTerminateAfterLastWindowClosed_(self, _app):
        return False  # keep riding with the window closed; the menu bar item stays

    def applicationWillTerminate_(self, _note):
        self.srv.stop()

    @objc.python_method
    def showWindow(self):
        if self.window:
            self.window.makeKeyAndOrderFront_(None)
            NSApp.activateIgnoringOtherApps_(True)

    def reload_(self, _sender):
        if self.web:
            self.web.reload()

    @objc.python_method
    def alert(self, title, text, cancel=False) -> bool:
        a = NSAlert.alloc().init()
        a.setMessageText_(title)
        a.setInformativeText_(text)
        a.addButtonWithTitle_("OK")
        if cancel:
            a.addButtonWithTitle_("Cancel")
        return a.runModal() == 1000  # NSAlertFirstButtonReturn

    @objc.python_method
    def build_window(self):
        style = (NSWindowStyleMaskTitled | NSWindowStyleMaskClosable
                 | NSWindowStyleMaskMiniaturizable | NSWindowStyleMaskResizable)
        w = NSWindow.alloc().initWithContentRect_styleMask_backing_defer_(
            NSMakeRect(0, 0, 1180, 860), style, NSBackingStoreBuffered, False)
        w.setTitle_("Ride Quest")
        w.setReleasedWhenClosed_(False)
        w.center()
        w.setFrameAutosaveName_("RideQuestMain")
        web = WKWebView.alloc().initWithFrame_configuration_(w.contentView().bounds(),
                                                             WKWebViewConfiguration.alloc().init())
        web.setAutoresizingMask_(18)  # width + height sizable
        web.setNavigationDelegate_(self)
        web.setUIDelegate_(self)
        w.contentView().addSubview_(web)
        web.loadRequest_(NSURLRequest.requestWithURL_(NSURL.URLWithString_(self.srv.url)))
        self.window, self.web = w, web
        self.showWindow()

    # ---- web view ----------------------------------------------------------

    @objc.python_method
    def _ours(self, url) -> bool:
        return url is not None and url.host() in ("127.0.0.1", "localhost") \
            and url.port() == self.srv.args.port

    def webView_decidePolicyForNavigationAction_decisionHandler_(self, _web, action, handler):
        url = action.request().URL()
        if url is None or url.scheme() in ("about", "blob", "data"):
            handler(ALLOW)
            return
        path = url.path() or ""
        if not self._ours(url) or path == "/strava/connect":
            # Strava's login (and its Google/Apple sign-in) works best in your own browser,
            # where you're likely signed in already; the callback comes back to this app.
            open_external(url)
            handler(CANCEL)
        elif action.shouldPerformDownload() or path.endswith("/tcx"):
            download(str(url.absoluteString()))
            handler(CANCEL)
        else:
            handler(ALLOW)

    def webView_createWebViewWithConfiguration_forNavigationAction_windowFeatures_(self, _web, _cfg, action, _f):
        url = action.request().URL()
        if url is not None:
            open_external(url)  # target=_blank: Strava links, the full-size share image
        return None

    def webView_runJavaScriptAlertPanelWithMessage_initiatedByFrame_completionHandler_(self, _w, msg, _f, handler):
        self.alert("Ride Quest", msg)
        handler()

    def webView_runJavaScriptConfirmPanelWithMessage_initiatedByFrame_completionHandler_(self, _w, msg, _f, handler):
        handler(self.alert("Ride Quest", msg, cancel=True))


def _menu(title, items):
    m = NSMenu.alloc().initWithTitle_(title)
    for it in items:
        if it is None:
            m.addItem_(NSMenuItem.separatorItem())
            continue
        name, action, key, *mods = it
        mi = NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(name, action, key)
        if mods:
            mi.setKeyEquivalentModifierMask_(mods[0])
        m.addItem_(mi)
    return m


def main_menu():
    bar = NSMenu.alloc().init()
    menus = [
        _menu("Ride Quest", [("About Ride Quest", "orderFrontStandardAboutPanel:", ""), None,
                             ("Hide Ride Quest", "hide:", "h"), ("Hide Others", "hideOtherApplications:", "h", 1 << 20 | 1 << 19),
                             ("Show All", "unhideAllApplications:", ""), None,
                             ("Quit Ride Quest", "terminate:", "q")]),
        # Without an Edit menu, ⌘C / ⌘V don't work in the page's text fields.
        _menu("Edit", [("Undo", "undo:", "z"), ("Redo", "redo:", "Z"), None,
                       ("Cut", "cut:", "x"), ("Copy", "copy:", "c"), ("Paste", "paste:", "v"),
                       ("Select All", "selectAll:", "a")]),
        _menu("View", [("Reload", "reload:", "r")]),
        _menu("Window", [("Minimize", "performMiniaturize:", "m"), ("Close", "performClose:", "w")]),
    ]
    for m in menus:
        top = NSMenuItem.alloc().init()
        top.setSubmenu_(m)
        bar.addItem_(top)
    NSApp.setWindowsMenu_(menus[-1])
    return bar


def main():
    ap = argparse.ArgumentParser(description="Ride Quest desktop app")
    ap.add_argument("--sim", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--port", type=int, default=8777)
    ap.add_argument("-v", "--verbose", action="store_true")
    args, _ = ap.parse_known_args()  # Finder may add its own arguments
    args.no_browser = args.no_menubar = True

    LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO,
                        format="%(asctime)s %(name)s: %(message)s", datefmt="%H:%M:%S",
                        handlers=[logging.StreamHandler(), logging.FileHandler(LOG_PATH)])
    logging.getLogger("aiohttp.access").setLevel(logging.WARNING)

    application = NSApplication.sharedApplication()
    application.setActivationPolicy_(NSApplicationActivationPolicyRegular)
    application.setMainMenu_(main_menu())
    delegate = Delegate.alloc().initWithServer_(Server(args))
    application.setDelegate_(delegate)
    AppHelper.runEventLoop()


if __name__ == "__main__":
    main()

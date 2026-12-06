# Contributing: porting Ride Quest

This guide is for anyone, human or coding agent, who wants Ride Quest to run somewhere new. The example throughout is **Windows with a PlayStation controller**. Read [README.md](README.md) first for what Ride Quest does from the rider's side.

The repo is private (`datadoktergroen/ride-quest`), so ask the maintainer for access. Then work on a branch and open a pull request. The maintainer sets the goals and the defaults. Before you change anything the Mac + Zwift Ride setup relies on (the default mapping, the bar layout, the gate rules), agree on it in the PR or an issue first.

## How the pieces fit

```
trainer (BLE) ──┐
                ├─ ble.py ──> hub.py ──> keys.py ──> keystrokes ──> WoW ──> addon (wow-addon/RideQuest)
controller ─────┘     │         │  └─ bar.py (what @bar / @interact … send)          │
                      │         ├─ gate.py (pedal gate)                              └─ SavedVariables ──> wowtrack.py ──> Strava
                      │         └─ ride.py (ride recording)
                      └─ protocol.py (FTMS, Cycling Power, Zwift controller decoding)
app.py: aiohttp server + web UI (ridequest/web/index.html), config.py: ~/.ride-quest/config.json
menubar.py, desktop.py: macOS only (menu bar item, Mac app window)
```

| File | Job | Platform-specific? |
| --- | --- | --- |
| `ble.py`, `protocol.py` | Find and connect the trainer and the Zwift controllers over Bluetooth (bleak), decode power, cadence and button presses | No. bleak works on Windows (WinRT) |
| `hub.py` | The core. `on_power(watts, cadence)` feeds the gate; `on_button(name, down)` turns a press into keys through the mapping; long presses; focus check; snapshot for the UI | No, but it calls `frontmost_app()` (below) |
| `gate.py` | The pedal gate: controller output only flows while you pedal hard enough | No |
| `bar.py` | What the addon actions send: `@bar` → numpad/F14-F15 per button, `@autorun` → F16, `@target_*` → F17/F18, `@interact`/`@back` → numpad +/− | No, but it's keyed by Zwift Ride button names |
| `keys.py` | Types the keys (pynput). Also `frontmost_app()` and `accessibility_trusted()` | **Yes**, see below |
| `config.py` | Defaults, including `wow_folder` and `target_app` | **Yes**: Mac defaults |
| `wowtrack.py`, `wowmap.py`, `export.py`, `strava.py`, `ride.py` | Route log → GPS track, map image, TCX, Strava upload | No (paths come from `wow_folder`) |
| `menubar.py`, `desktop.py`, `packaging/`, `scripts/build-app.sh` | Mac menu bar item and Mac app | Mac only; `app.py` skips the menu bar off macOS |
| `wow-addon/RideQuest` | Route logger, the controller-shaped bar, the key bindings for every addon action, the NPC paddles | No: WoW addons are the same on every OS |
| `scripts/probe_keys.py` | Sends unusual keys to WoW so `/rq probe` can log which arrive | **Yes**: Mac key codes |

## What a Windows port has to change

1. **`keys.frontmost_app()`** returns `""` off macOS. With the default `target_app = "Wow"` the hub then thinks WoW isn't in front and **never sends a key**. Implement it with `ctypes`: `GetForegroundWindow` → `GetWindowThreadProcessId` → `OpenProcess` + `QueryFullProcessImageNameW`, then return the exe name. Make `target_app`'s default match the WoW exe on Windows (check what WoW Forever's exe is called).
2. **`keys.KeyOutput._to_pynput`** uses macOS virtual key codes for the numpad (`MAC_NUMPAD`) and number row. On Windows, use the VK codes instead: numpad 0–9 = `0x60`–`0x69`, `num_plus` = `VK_ADD 0x6B`, `num_minus` = `VK_SUBTRACT 0x6D`, F13–F24 = `0x7C`–`0x87`. Keep the key *names* (`num1`, `num_plus`, `f16`): the hub, `bar.py` and the tests use them.
3. **Check which keys reach WoW.** On the Mac: F13 arrives as PRINTSCREEN (it takes screenshots), F14–F19 arrive, F20 never does, and all numpad keys arrive. Windows may differ. Port `scripts/probe_keys.py` (its key codes), run `/rq probe` in WoW, and if a key doesn't arrive, change it in **both** `bar.py` and `Bar.lua`.
4. **`config.DEFAULTS["wow_folder"]`**: use a Windows default such as `C:\Program Files (x86)\World of Warcraft\_forever_` when `sys.platform == "win32"`.
5. **Permissions**: there's no Accessibility prompt on Windows, so `accessibility_trusted()` returning `None` is fine. Windows only blocks keystrokes into an app running as administrator, so don't run WoW elevated.
6. The menu bar item and Mac app stay Mac-only. A tray icon is a separate, optional project.

## Adding a PlayStation controller

Today only the Zwift controllers produce button presses (`ble.py` → `hub.on_device_button`). A PlayStation pad needs its own input module that calls the same hub entry point.

- **Reading it**: `pygame` (SDL2's game controller API) works with DualShock 4 and DualSense over USB or Bluetooth, and SDL names the buttons consistently. `hidapi` is the lower-level alternative. Poll in a thread and hand presses to the asyncio loop with `loop.call_soon_threadsafe(hub.on_button, name, down)`. Analog triggers and sticks need a threshold to become presses.
- **Button names**: pick clear names (`cross`, `circle`, `square`, `triangle`, `dpad_up`, `l1`, `r1`, `l2`, `r2`, `l3`, `r3`, `options`, `share`, `touchpad`). Learn mode and the mapping table pick up any name the hub sees, so plain key mappings work right away.
- **The bar is shaped like the Zwift Ride.** `bar.BAR` and `RIDEQUEST_BAR_LAYOUT` in `Bar.lua` map Zwift Ride button names to the 12 slots and their positions on screen. `tests/test_core.py::test_bar_layout_matches_the_addon` checks the two stay in sync. A PlayStation layout means a second layout: a PlayStation-shaped arrangement of the same 12 slots, chosen by a setting. Agree on that design with the maintainer before building it.
- **WoW reads gamepads itself on Windows.** If WoW's gamepad mode is on (`/console GamePadEnable 1`), it acts on the pad directly, past Ride Quest and the pedal gate. Tell riders to turn it off (`/console GamePadEnable 0`), or detect it and warn.
- **Power still comes from the trainer** over BLE, so the gate works the same way.

## Working on the addon

- Keep `bar.py` (`BAR`, `ADDON_ACTIONS`) and `Bar.lua` (`RIDEQUEST_BAR_LAYOUT`, `RIDEQUEST_COMMAND_KEYS`, `RIDEQUEST_INTERACT_KEYS`) in sync. The tests check this.
- WoW loads edits to existing addon files on `/reload`. A **new** file in the `.toc` needs a full client restart, which is why everything lives in `RideQuest.lua` and `Bar.lua`.
- Addon data (`SavedVariables`) is written only on `/reload` or logout.
- Secure action buttons must `RegisterForClicks("AnyUp", "AnyDown")`. With only `"AnyDown"` they light up but never cast.
- Override bindings and secure attributes can't change in combat. Queue the change and apply it on `PLAYER_REGEN_ENABLED`, as `Bar.lua` does.
- `tests/test_addon.py` runs `Bar.lua` against `tests/lua/mock_wow.lua` (needs `lupa`). Extend the stand-in when you use a new WoW API, but the stand-in can't prove WoW accepts your code: test in game too.
- Tested client: WoW Forever 1.60.1, build 71139, interface 16001, on macOS.

## Status, so you know what's proven

- Working in game on macOS: the bar (including paging with forms), `@bar`, `@autorun` with a long press on D-pad ▲, `@target_enemy` and `@target_friend`.
- **Not yet confirmed in game**: the `@interact` / `@back` paddles. They pass the offline tests; the first in-game try hit the default numpad zoom keys, which means the addon's paddle bindings hadn't taken hold. `/rq interact` reports what happened. Check it before building on it.
- Nothing has run on Windows yet.

## Checks before a pull request

```bash
uv pip install -e '.[dev]'
.venv/bin/python -m pytest -q
```

- All tests pass on your platform, and Mac-only imports stay guarded (`sys.platform == "darwin"`, or a `try` import) so the tests also run on Windows.
- Say in the PR what you tested in game and on which OS, and what you couldn't test.
- One topic per pull request.

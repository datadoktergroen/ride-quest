# Ride Quest

Pedal your Zwift trainer to move in World of Warcraft. The Zwift controller buttons become your hotbar.

- **Pedal gate:** the controller only works while the gate is open. It opens when any one rule holds: a sharp rise in power (at least +50 W in one reading, landing at 1.5× the median of the previous 3), a 3 s average of at least 80% of your FTP, or a 15 s average of at least 70%. A sharp drop (below half the recent median) closes it at once, releases every key and taps `W` to stop autorun. All values and rules are set on the page.
- **Act:** each controller button sends a key or key combo of your choice. The key stays down for as long as you hold the button, so a D-pad mapped to `A`/`D` steers.
- **Resistance:** if the trainer supports FTMS control, you can set a simulated grade. Map two buttons to `@harder` and `@easier` and they work like gears.
- **Strava:** every ride is recorded. Post it with your power, cadence and in-game stats, plus a map of the route you walked in Azeroth.
- **Safety:** keys only go out while the target app (default `Wow`, the name macOS gives the WoW window) is in front. Switch to another app and Ride Quest releases every key.

## Run

```bash
cd ~/ride-quest
uv venv && uv pip install -e .
.venv/bin/ride-quest
```

This opens http://127.0.0.1:8777, where you set the gate and the mappings. Settings are saved to `~/.ride-quest/config.json`.

Options:

| Flag | What it does |
| --- | --- |
| `--sim` | No Bluetooth. A slider fakes watts and on-screen buttons fake controller presses. |
| `--dry-run` | Show the keys in the UI without typing them. |
| `-v` | Verbose logs. |

## Desktop app

Ride Quest also comes as a regular Mac app: its own window, a Dock icon, and the watts in the menu bar.

```bash
uv pip install -e . pyinstaller
scripts/build-app.sh --install
```

This builds `dist/Ride Quest.app` and copies it to `/Applications`. Then open it like any other app.

- Closing the window keeps Ride Quest running, so you can ride with WoW in front. Click the Dock icon or the menu bar item to bring the window back. ⌘Q quits and saves the current ride.
- Links to Strava and Connect Strava open in your browser. Downloads (TCX, share image) go to `~/Downloads`.
- Logs go to `~/.ride-quest/ride-quest.log`.
- Only one Ride Quest can run at a time, because both use port 8777. Quit the terminal one first.
- To try the window without building: `.venv/bin/ride-quest-app` (add `--sim` for the simulator).

## macOS permissions (one time)

The app that launches Ride Quest needs two permissions. That's Ride Quest.app itself, or Terminal, iTerm, or whichever terminal you use.

1. **Bluetooth.** macOS asks on the first scan. Allow it.
2. **Accessibility.** This lets Ride Quest type into other apps. Go to System Settings → Privacy & Security → Accessibility and add Ride Quest.app or your terminal app. Then restart it. The app you build yourself isn't signed with a developer certificate, so after a rebuild macOS may ask again: remove Ride Quest from the list and add it back.

## Posting to Strava

**The map.** An indoor ride has no GPS, so the map comes from the game. The small Ride Quest addon (in `wow-addon/RideQuest`, or click *Install WoW addon* on the page) notes your position every few seconds, along with level, XP, money, quest turn-ins and deaths. Ride Quest turns those coordinates into a GPS track and places Azeroth in an empty stretch of the South Pacific, the way Zwift places Watopia. WoW only writes addon data to disk on `/reload` or logout, so type `/reload` before posting. `/rq` in game shows how many points are logged. The addon keeps three days of history.

**Rides.** A ride starts when you pedal and ends 5 minutes after you stop, when you click *Finish ride*, or when you quit Ride Quest. Rides shorter than a minute are dropped. They are saved in `~/.ride-quest/rides/`.

**Connect Strava once.**

1. Create your own API app at https://www.strava.com/settings/api. Any name and website will do. Set *Authorization Callback Domain* to `localhost`.
2. Paste its Client ID and Client Secret into the *Rides & Strava* panel. They are stored in `~/.ride-quest/strava.json`, readable only by you.
3. Click *Connect Strava* and allow uploads.

**Post.** Click *Preview* on a ride, edit the title and text if you like, then click *Post to Strava*. It is uploaded as a Virtual Ride. *Download TCX* gives you the file to upload by hand instead.

**Share image.** The preview also draws your route on the real WoW zone map, with nothing else on it (Strava shows the stats). Strava doesn't let apps attach photos, so click *Save image* (or *Show in Finder*) and add it on Strava yourself: open the activity, then Edit → add photos. Zone bounds come from WoW's UiMapAssignment table (via wago.tools, bundled in `ridequest/data/zones.json`); the map art is Wowhead's copy of the in-game map, downloaded once per zone to `~/.ride-quest/maps/`. Map art © Blizzard Entertainment.

## Hardware

- **Trainer:** anything with standard FTMS or Cycling Power, such as a Zwift Ride/Hub, Kickr, or Tacx. FTMS also gives cadence and resistance control.
- **Controllers:** Zwift Ride is the main target. Zwift Play and Click are decoded as well, but older firmware on those may need an encrypted handshake, and Ride Quest doesn't implement it.
- **Close the Zwift app** (and the Zwift Companion app on your phone) first. A BLE device usually accepts only one connection, so Zwift would take it.
- Wake the devices before you start: pedal a few strokes and press a controller button.

## Mapping buttons

Click **Learn a button** and press a controller button. Its ID shows up in the table. Then click ⌨ next to it and press the key or combo you want, or type it:

- `1`, `space`, `tab`, `shift+tab`, `ctrl+f1`, numpad keys like `num_divide` or `num1`
- `@harder` / `@easier`: resistance up or down
- `@pause`: stop and resume all output
- A long press: `w >2s @autorun` holds W, and if you keep holding for 2 s it also starts autorun (once)
- The Ride Quest addon's actions, below: `@bar`, `@autorun`, `@target_enemy`, `@target_friend`, `@interact`, `@back`

The button names in the default mapping come from community reverse-engineering. Learn mode always records what your hardware actually sends, so a wrong default label doesn't stop a mapping from working.

## In WoW: the Ride Quest bar

The addon (`wow-addon/RideQuest`) does two jobs: it logs your route for Strava, and it adds the **Ride Quest bar**, an action bar laid out in the shape of the Zwift Ride. Each controller button presses the bar button in the same place on screen, so what you see is what you press. Install it with *Install WoW addon* on the page (or copy the folder into `Interface/AddOns`), then restart WoW once.

- The bar shows your main action bar (slots 1–12), so it follows your form like the main bar does: in bear form the same button casts your bear spell. Drag spells onto it as usual.
- `/rq bar` unlocks it to move (drag the orange handle), `/rq bar` again locks it. `/rq bar hide` / `show`.
- Ride Quest presses it with keys a laptop doesn't have (numpad, F14–F18), so it never clashes with typing or your own keybinds. The addon binds those keys itself; you set nothing up in WoW's key bindings.

| Mapping | What it does in WoW | Key sent |
| --- | --- | --- |
| `@bar` | presses this button's place on the bar (A/B/Y/Z, both shifters' + and −, both third buttons, D-pad ◀ ▶) | numpad 0–9, F14, F15 |
| `@autorun` | Start Autorun | F16 |
| `@target_enemy` / `@target_friend` | target the nearest enemy / friend | F17 / F18 |
| `@interact` | in a quest, chat or loot window: accept the quest, turn it in (taking the only reward), pick the next quest or chat line, loot all. With no window open: WoW's Interact key, which talks to, loots or opens what's in front of you or targeted | numpad + |
| `@back` | closes or declines the open window; with none open, clears your target | numpad − |

The default mapping uses all of these: the bar on A/B/Y/Z, the right shifter, both third buttons and D-pad ◀ ▶; D-pad ▲ walks (hold 2 s for autorun) and ▼ walks back; the left shifter targets; the left front bar strafes (Q/E) and the right front bar is `@interact` (in) and `@back` (out).

`@interact` turns on WoW's *Soft Target Interact* setting, so it reaches NPCs and objects in front of you without targeting them first. With several quest rewards it asks you to pick one with the mouse. Vendors, flight masters, mail and the bank still need the mouse. `/rq interact` shows how the paddles are set up.

**Stopping autorun.** When you stop pedalling, Ride Quest releases every key and taps `W` once (the "Tap when the gate closes" setting). That tap ends WoW's autorun.

**After changing the addon:** `/reload` picks up edits to its existing files; a new file needs a full WoW restart.

## Development

```bash
uv pip install -e '.[dev]'
.venv/bin/python -m pytest -q
```

`tests/test_addon.py` loads the addon's `Bar.lua` against a stand-in WoW API (`tests/lua/mock_wow.lua`). It checks the addon's logic, not that WoW accepts it, so also test in game. `scripts/probe_keys.py` with `/rq probe` finds out which keys reach WoW on your machine.

## Other platforms and controllers

Ride Quest runs on macOS today. Windows and other controllers (a PlayStation pad, for example) are welcome: see [CONTRIBUTING.md](CONTRIBUTING.md) for how the pieces fit together and what a port has to change.

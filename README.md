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

The button names in the default mapping come from community reverse-engineering. Learn mode always records what your hardware actually sends, so a wrong default label doesn't stop a mapping from working.

## About WoW's rules

Ride Quest is a remapped input device: one physical press sends one key. It doesn't automate anything, and that is the line Blizzard draws. Private servers may have rules of their own.

## WoW setup for the default mapping

Ride Quest sends keys; WoW decides what they do. Set these up once in game:

| Controller | Key | In WoW |
| --- | --- | --- |
| Right front bar | `F` | Key Bindings → Targeting → **Interact With Target** = F |
| Left D-pad ◀ | `Ctrl+T` | Key Bindings → Targeting → **Target Nearest Friendly** = Ctrl+T |
| Left D-pad ▶ | `Ctrl+Y` | the **Accept** macro below |
| Left D-pad ▲ | `W` | Move forward (default) |
| Right third button | `Ctrl+U` | the **Confirm** macro below |

**Accept macro.** Type `/macro`, click New, name it `Accept`, pick any icon, and paste:

```
/click QuestFrameAcceptButton
/click QuestFrameCompleteButton
/click QuestFrameCompleteQuestButton
```

This accepts a quest, continues a turn-in, and completes it. A quest with a reward choice still needs a mouse click. Then bind the macro to Ctrl+Y by typing this once in chat:

```
/run SetBindingMacro("CTRL-Y","Accept") SaveBindings(GetCurrentBindingSet())
```

**Confirm macro.** WoW has no key binding for the Accept / Yes / Okay button of pop-up dialogs. Make a macro named `Confirm` with:

```
/click StaticPopup1Button1
```

and bind it to Ctrl+U by typing once in chat:

```
/run SetBindingMacro("CTRL-U","Confirm") SaveBindings(GetCurrentBindingSet())
```

Escape cancels a dialog, so map another button to `esc` if you want both.

**Stopping autorun.** When you stop pedalling, Ride Quest releases every key and taps `W` once (the "Tap when the gate closes" setting). That tap ends WoW's autorun.

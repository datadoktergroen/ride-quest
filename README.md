# Ride Quest

Pedal your Zwift trainer to move in World of Warcraft. The Zwift controller buttons become your hotbar.

- **Pedal gate:** the controller only works while the gate is open. A sharp rise in power opens it (at least +50 W in one reading, landing at 1.5× your recent median). After that you must hold a share of your FTP: 90% from 3 s, 80% from 15 s, 70% from 30 s. A sharp drop (below half the recent median) or falling under the bar closes it, releases every key and taps `W` to stop autorun. All values are set on the page.
- **Act:** each controller button sends a key or key combo of your choice. The key stays down for as long as you hold the button, so a D-pad mapped to `A`/`D` steers.
- **Resistance:** if the trainer supports FTMS control, you can set a simulated grade. Map two buttons to `@harder` and `@easier` and they work like gears.
- **Safety:** keys only go out while the target app (default `Wow`, the name macOS gives the WoW window) is in front. Switch to another app and Ride Quest releases every key.

## Run

```bash
cd ~/ride-quest
uv venv && uv pip install -e .
.venv/bin/ride-quest
```

This opens http://127.0.0.1:8777, where you set the threshold and the mappings. Settings are saved to `~/.ride-quest/config.json`.

Options:

| Flag | What it does |
| --- | --- |
| `--sim` | No Bluetooth. A slider fakes watts and on-screen buttons fake controller presses. |
| `--dry-run` | Show the keys in the UI without typing them. |
| `-v` | Verbose logs. |

## macOS permissions (one time)

The app that launches Ride Quest needs two permissions: Terminal, iTerm, or whichever one you use.

1. **Bluetooth.** macOS asks on the first scan. Allow it.
2. **Accessibility.** This lets Ride Quest type into other apps. Go to System Settings → Privacy & Security → Accessibility and add your terminal app. Then restart the terminal.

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

import math
import struct
import time

from ridequest import protocol as p
from ridequest.hub import Hub
from ridequest import config as config_mod


def varint(n):
    out = bytearray()
    while True:
        b = n & 0x7F
        n >>= 7
        out.append(b | (0x80 if n else 0))
        if not n:
            return bytes(out)


def field_varint(f, v):
    return varint(f << 3) + varint(v)


def field_bytes(f, b):
    return varint((f << 3) | 2) + varint(len(b)) + b


def test_ftms_power_and_cadence():
    # flags: speed present (bit0=0), cadence (bit2), power (bit6)
    data = struct.pack("<HHHh", 0x0044, 2500, 180, 215)
    assert p.parse_ftms_indoor_bike(data) == (215, 90.0)


def test_cps_power():
    assert p.parse_cps_measurement(struct.pack("<Hh", 0, 180)) == 180


def test_ride_buttons_inverted_mask():
    all_released = 0xFFFFFFFF
    msg = bytes([p.MSG_RIDE]) + field_varint(1, all_released & ~0x10 & ~0x2000)
    kind, pressed, _ = p.decode_controller(msg)
    assert kind == "ride" and pressed == {"a", "shift_down_right"}
    _, pressed, _ = p.decode_controller(bytes([p.MSG_RIDE]) + field_varint(1, all_released))
    assert pressed == set()


def test_ride_analog_paddle():
    press = field_varint(1, 1) + field_varint(2, 159)  # zigzag(-80) == 159
    msg = bytes([p.MSG_RIDE]) + field_varint(1, 0xFFFFFFFF) + field_bytes(3, press)
    _, pressed, _ = p.decode_controller(msg)
    assert pressed == {"paddle_right_in"}


def test_play_and_click():
    msg = bytes([p.MSG_PLAY]) + field_varint(1, 0) + field_varint(2, 0) + field_varint(4, 1)
    assert p.decode_controller(msg)[1] == {"right_y"}
    msg = bytes([p.MSG_CLICK]) + field_varint(1, 1) + field_varint(2, 0)
    assert p.decode_controller(msg)[1] == {"minus"}


def test_battery_and_garbage():
    assert p.decode_controller(bytes([p.MSG_BATTERY]) + field_varint(1, 77))[2] == 77
    assert p.decode_controller(bytes([p.MSG_RIDE, 0x0A, 0xFF]))[0] == "malformed"


def test_grade_packet():
    assert p.ftms_set_grade(2.5) == bytes([0x11, 0, 0, 0xFA, 0x00, 40, 51])


def make_hub(gate_open=True):
    import copy
    from ridequest.ride import RideRecorder
    hub = Hub(copy.deepcopy(config_mod.DEFAULTS), dry_run=True, recorder=RideRecorder(None))
    hub.config["target_app"] = ""
    hub.gate.open = gate_open
    return hub


def test_button_hold_and_shared_keys():
    hub = make_hub()
    hub.config["mappings"] = {"a": "shift+1", "b": "shift+2"}
    hub.on_button("a", True)
    hub.on_button("b", True)
    hub.on_button("a", False)
    assert hub.keys.counts == {"shift": 1, "2": 1}  # shift still held for b
    hub.on_button("b", False)
    assert hub.keys.counts == {}
    assert hub.keys.sent == ["↓shift", "↓1", "↓2", "↑1", "↑2", "↑shift"]


def test_learn_mode_swallows_press():
    hub = make_hub()
    hub.learning = True
    hub.on_button("y", True)
    assert hub.snapshot()["learned"] == "y" and hub.keys.sent == []


def test_real_ride_samples():
    # Captured from a real Zwift Ride
    idle = "2308ffffffff0f1a04080010001a04080110001a04080210001a0408031000"
    assert p.decode_controller(bytes.fromhex(idle))[1] == set()
    assert p.decode_controller(bytes.fromhex(idle.replace("08ffffffff0f", "08feffffff0f")))[1] == {"left"}
    assert p.decode_controller(bytes.fromhex(idle.replace("08ffffffff0f", "08ffbfffff0f")))[1] == {"shift_down_right"}
    assert p.decode_controller(bytes.fromhex("2308ffffffff0f1a05080110c801"))[1] == {"paddle_right_out"}
    assert p.decode_controller(bytes.fromhex("191027"))[2] == 39


def test_two_controllers_report_one_press():
    hub = make_hub()
    hub.config["mappings"] = {"a": "1"}
    for addr in ("left", "right"):
        hub.on_device_button(addr, "a", True)
    hub.on_device_button("left", "a", False)
    assert hub.keys.sent == ["↓1"]
    hub.on_device_button("right", "a", False)
    assert hub.keys.sent == ["↓1", "↑1"]


def _ride(hub, watts):
    hub.on_power(watts, 80)
    hub._tick(time.monotonic())


def test_numpad_and_number_row_keys():
    from ridequest.keys import parse_combo
    assert parse_combo("num_divide") == ["num_divide"]
    assert parse_combo("shift+num1") == ["shift", "num1"]
    assert parse_combo("ctrl+pageup") == ["ctrl", "page_up"]


def test_test_mode_lets_keys_through_briefly():
    hub = make_hub()
    hub.config["target_app"] = "Wow"
    hub.focused = False
    hub.config["mappings"] = {"a": "1"}
    hub.on_button("a", True)
    hub.on_button("a", False)
    assert hub.keys.sent == []           # WoW not in front: held back
    hub.ping_test_mode()
    hub.on_button("a", True)
    assert hub.keys.sent == ["↓1"]
    hub.test_until = 0                   # test box lost focus
    assert not hub._output_allowed()


def test_menubar_title():
    from ridequest.menubar import status_title
    assert status_title(None) == "🚴 –"
    assert status_title({"watts": None}) == "🚴 no trainer"
    assert status_title({"watts": 50, "avg_watts": 48, "gate_open": False}) == "⚪️ 48 W"
    assert status_title({"watts": 90, "avg_watts": 91, "gate_open": True}) == "🟢 91 W"
    assert status_title({"watts": 200, "avg_watts": 195, "paused": True}) == "⏸ 195 W"




def test_every_button_needs_the_gate():
    hub = make_hub(gate_open=False)
    hub.config["mappings"] = {"up": "w", "a": "1"}
    hub.on_button("a", True)
    hub.on_button("a", False)
    assert hub.keys.sent == []          # not pedalling: nothing goes out
    hub.on_button("up", True)           # hold forward, then start pedalling
    _ride(hub, 100)
    assert hub.keys.sent == ["↓w"]      # forward kicks in once the gate opens
    _ride(hub, 0)
    assert hub.keys.sent[-1] == "↑w"    # stop pedalling: forward stops
    _ride(hub, 100)
    assert hub.keys.sent[-1] == "↓w"    # still holding: moving again


def test_unknown_ride_bits_still_show_up():
    idle = "2308ffffffff0f1a04080010001a04080110001a04080210001a0408031000"
    msg = bytes.fromhex(idle.replace("08ffffffff0f", "08fffffbff0f"))  # bit 0x10000 cleared
    _, pressed, _ = p.decode_controller(msg)
    assert pressed == {"button_0x10000"}


def test_shifter_buttons_from_press_test():
    # Press test on a real Ride: left 0x100/0x200/0x400, right 0x1000/0x2000/0x4000
    names = {0x100: "shift_up_left", 0x200: "shift_down_left", 0x400: "third_left",
             0x1000: "shift_up_right", 0x2000: "shift_down_right", 0x4000: "third_right"}
    for bit, name in names.items():
        msg = bytes([p.MSG_RIDE]) + field_varint(1, 0xFFFFFFFF & ~bit)
        assert p.decode_controller(msg)[1] == {name}


def test_gate_close_taps_stop_key_once():
    hub = make_hub(gate_open=False)
    hub.config["mappings"] = {}
    _ride(hub, 100)
    assert hub.gate_open and hub.keys.sent == []
    _ride(hub, 0)
    assert hub.keys.sent == ["↓w", "↑w"]      # autorun cancelled
    _ride(hub, 0)
    assert hub.keys.sent == ["↓w", "↑w"]      # only once per close


def test_gate_close_no_stop_tap_outside_wow():
    hub = make_hub(gate_open=False)
    hub.config["target_app"] = "Wow"
    hub.focused = False
    _ride(hub, 100)
    _ride(hub, 0)
    assert hub.keys.sent == []


# ---- OR power gate ------------------------------------------------------------

from ridequest.gate import PowerGate

GATE = {"ftp_watts": 325, "start_rise_watts_per_s": 50, "start_baseline_factor": 1.5,
        "stop_drop_ratio": 0.5, "rise_hold_s": 3, "windows": [[3, 0.80], [15, 0.70]]}


def feed(gate, watts_per_second, t0=0.0):
    """One reading per second, like the Kickr. Returns the events with their reading index."""
    out = []
    for k, w in enumerate(watts_per_second):
        e = gate.on_reading(t0 + k, w, GATE)
        if e:
            out.append((k, e))
    return out


def test_steady_300_opens_without_a_sharp_rise():
    # the bug: easing up to 300 W never opened the old gate
    ramp = [0, 40, 80, 120, 160, 200, 240, 280, 300, 300, 300, 300]
    events = feed(PowerGate(), ramp)
    assert events and events[0][1] == "open"          # 3 s average reaches 80% FTP (260 W)
    assert len(events) == 1                           # and it stays open


def test_sharp_rise_opens_at_once():
    assert feed(PowerGate(), [0, 0, 1, 104, 211]) == [(3, "open")]


def test_rise_alone_holds_3_s_then_needs_an_average():
    g = PowerGate()
    events = feed(g, [0, 120, 120, 120, 120, 120, 120])  # rise to 120 W: well under 80% of 325
    assert events[0] == (1, "open") and events[1][1] == "close" and events[1][0] == 5


def test_15_s_window_keeps_you_going_at_70_percent():
    g = PowerGate()
    watts = [0, 300, 300, 300] + [235] * 20       # 235 W ~ 72% FTP: under the 3 s rule, over 15 s
    events = feed(g, watts)
    assert events == [(1, "open")]


def test_sharp_drop_closes_and_old_average_cannot_reopen():
    g = PowerGate()
    events = feed(g, [0, 300, 300, 300, 300, 300, 40, 0, 0, 0, 0])
    assert events == [(1, "open"), (6, "close")]
    assert "sharp drop" in g.last_reason


def test_wobble_at_soft_baseline_does_not_open():
    ramp = [0, 40, 80, 120, 150, 150, 150]
    assert feed(PowerGate(), ramp + [210, 150, 150]) == []


def test_gate_closes_without_readings():
    g = PowerGate()
    feed(g, [0, 300])
    assert g.check_stale(10.0) == "close"


def test_letters_keep_their_key_code_with_shift_held():
    import sys
    if sys.platform != "darwin":
        return
    from ridequest.keys import KeyOutput
    ko = KeyOutput()
    assert ko._to_pynput("l").vk == 37      # the L key, not 0 (the A key)
    assert ko._to_pynput("r").vk == 15
    assert ko._to_pynput("a").vk == 0


# ---- rides, WoW route, Strava export --------------------------------------------

from ridequest.ride import RideRecorder, summarize
from ridequest import wowtrack, export

T0 = 1_790_000_000


def _record(n=120, watts=200):
    rec = RideRecorder(None)
    rec.on_reading(T0 - 1, 0, 0, False)            # idle before: no ride yet
    assert rec.current is None
    for k in range(n):
        rec.on_reading(T0 + k, watts, 85, k > 5)
    rec.on_gate_open()
    rec.on_press("a"); rec.on_press("a"); rec.on_press("up")
    return rec


def test_ride_recorder_and_summary():
    rec = _record()
    ride = rec.finish()
    s = summarize(ride)
    assert s["duration_s"] == 120 and s["avg_watts"] == 200 and s["np_watts"] == 200
    assert s["kj"] == 24 and s["presses"] == 3 and s["top_buttons"][0] == ("a", 2)
    assert s["gate_open_s"] == 114 and s["gate_opens"] == 1


def test_short_ride_is_dropped_and_idle_finishes():
    rec = _record(n=30)
    assert rec.finish() is None
    rec = _record()
    rec.tick(T0 + 120 + 400)
    assert rec.current is None


SV = '''
RideQuestDB = {
["points"] = {
"%d,1429,0.4100,0.6500,0,-8900.0,100.0,10,500,7600,1000",
"%d,1429,0.4110,0.6510,0,-8890.0,100.0,10,900,7600,1000",
"%d,1429,0.4120,0.6520,0,-8880.0,100.0,11,200,8800,1250",
"%d,1436,0.5,0.5,0,-9500.0,500.0,11,300,8800,1250",
},
["events"] = {
"%d,quest,123",
"%d,kill,Kobold Vermin",
},
["maps"] = {
[1429] = "Elwynn Forest",
[1436] = "Westfall",
},
}
''' % (T0, T0 + 2, T0 + 4, T0 + 6, T0 + 3, T0 + 5)


def test_wow_log_to_route_and_stats():
    log = wowtrack.parse(SV)
    assert len(log["points"]) == 4 and log["maps"][1436] == "Westfall"
    route = wowtrack.Route(log, T0, T0 + 120)
    w = route.stats()
    assert w["zones"] == ["Elwynn Forest", "Westfall"]
    assert w["xp"] == 400 + 6700 + 200 + 100
    assert w["level_from"] == 10 and w["level_to"] == 11 and w["quests"] == 1 and w["kills"] == 1
    assert round(w["distance_m"]) == round(20 * 0.9144)      # the 600-yard hop to Westfall is a jump
    lat1, _, _ = route.position(T0)
    lat2, _, _ = route.position(T0 + 1)
    assert lat2 > lat1                                       # +X is north: moving north


def test_tcx_and_post_text():
    ride = _record().finish()
    route = wowtrack.Route(wowtrack.parse(SV), T0, T0 + 120)
    xml = export.tcx(ride, route)
    assert xml.count("<Trackpoint>") == 120 and "<ns3:Watts>200</ns3:Watts>" in xml
    assert "<LatitudeDegrees>" in xml
    from xml.dom.minidom import parseString
    xml_doc = parseString(xml.encode())                      # well-formed
    assert xml_doc.documentElement.tagName == "TrainingCenterDatabase"
    assert export.title(ride, route) == "Ride Quest: Elwynn Forest → Westfall"
    d = export.description(ride, route)
    assert "Elwynn Forest, Westfall" in d and "level 10 → 11" in d and "1 quest " in d + " " and "+2s 50c" in d
    assert "<Position>" not in export.tcx(ride, None)
    assert "button presses" not in d and "W avg" not in d
    assert 9.0 < export.speed_from_power(200) < 11.0          # ~35 km/h on the flat
    assert export.speed_from_power(0) == 0


def test_share_image_on_zone_map(monkeypatch):
    from PIL import Image
    from ridequest import wowmap
    z = wowmap.ZONES["1429"]                                  # Elwynn Forest
    assert z["name"] == "Elwynn Forest" and z["area"] == 12
    x, y = wowmap.project(z, -8900.0, 100.0)
    assert 0 < x < 1 and 0 < y < 1
    monkeypatch.setattr(wowmap, "map_art", lambda area: Image.new("RGB", (1024, 683), (90, 120, 60)))
    ride = _record().finish()
    route = wowtrack.Route(wowtrack.parse(SV), T0, T0 + 120)
    assert wowmap.pick_zone(route) == "1429"
    png = wowmap.render(route)
    assert png[:8] == b"\x89PNG\r\n\x1a\n"
    assert Image.open(__import__("io").BytesIO(png)).width == wowmap.OUT_W


def test_route_cleanup_cuts_knots_and_merges_passes():
    from ridequest import wowmap
    # A knot on the way: walk north, a few steps out to a mob and back, carry on north.
    knot = [(0, 0), (0, 20), (0, 40), (25, 44), (50, 46), (24, 41), (2, 42), (0, 60), (0, 80)]
    out = wowmap._cut_knots(knot)
    assert (25, 44) not in out and (50, 46) not in out and out[-1] == (0, 80)
    # A round loop is a real one you walked: keep it.
    circle = [(60 + 30 * math.sin(a / 8 * 2 * math.pi), 30 - 30 * math.cos(a / 8 * 2 * math.pi)) for a in range(9)]
    walk = [(0, 0), (30, 0)] + circle + [(90, 0), (120, 0)]
    assert len(wowmap._cut_knots(walk)) == len(walk)
    # Out and back along a road, 4 px apart: the way back lands on the way out.
    out_and_back = [(x, 0.0) for x in range(0, 400, 12)] + [(x, 4.0) for x in range(396, -1, -12)]
    merged = wowmap._merge_passes([out_and_back])[0]
    back = merged[len(merged) // 2 + 10:-10]
    assert all(abs(y) < 0.01 for _, y in back)


def test_bar_mapping_presses_the_bars_key():
    hub = make_hub()
    hub.config["mappings"] = {"a": "@bar", "left": "@bar", "up": "@bar"}
    hub.on_button("a", True)
    hub.on_button("left", True)
    hub.on_button("up", True)        # D-pad up has no place on the bar: nothing
    assert hub.keys.counts == {"num1": 1, "f14": 1}
    hub.on_button("a", False)
    hub.on_button("left", False)
    assert hub.keys.counts == {}
    assert hub.snapshot()["bar_slots"]["a"] == "bar slot 1 (num1)"


def test_bar_layout_matches_the_addon():
    import re
    from pathlib import Path
    from ridequest import bar
    from ridequest.keys import parse_combo
    lua = (Path(__file__).parent.parent / "wow-addon" / "RideQuest" / "Bar.lua").read_text()
    rows = re.findall(r'\{input = "(\w+)",\s*slot = (\d+),\s*key = "(\w+)"', lua)
    assert {i: (int(s), k) for i, s, k in rows} == {i: (s, bar.wow_key(k)) for i, (s, k) in bar.BAR.items()}
    assert sorted(s for s, _ in bar.BAR.values()) == list(range(1, 13))  # one main bar page
    for _, key in bar.BAR.values():
        assert parse_combo(key) == [key]
    keys = re.findall(r'\{action = "(@\w+)",\s*key = "(\w+)"', lua)
    assert dict(keys) == {a: bar.wow_key(k) for a, k in bar.ADDON_ACTIONS.items()}
    commands = re.findall(r'\{action = "(@\w+)",\s*key = "(\w+)",\s*command = "(\w+)"', lua)
    assert {a: c for a, _, c in commands}["@target_enemy"] == "TARGETNEARESTENEMY"
    assert "SetOverrideBinding(header, true, c.key, c.command)" in lua


def test_long_press_taps_once_after_holding():
    from ridequest.hub import split_long
    assert split_long("w >2s ctrl+s") == ("w", 2.0, "ctrl+s")
    assert split_long("@bar >1.5s @pause") == ("@bar", 1.5, "@pause")
    assert split_long("shift+tab") == ("shift+tab", 0.0, "")
    hub = make_hub()
    hub._output_allowed = lambda: True
    hub.config["mappings"] = {"up": "w >2s ctrl+s", "down": "s >2s @autorun"}
    hub.on_button("up", True)
    assert hub.keys.counts == {"w": 1}
    start = hub.held_since["up"]
    hub._tick(start + 1.0)
    assert "↓ctrl" not in hub.keys.sent            # not yet
    hub._tick(start + 2.1)
    hub._tick(start + 3.0)
    assert hub.keys.sent.count("↓s") == 1          # tapped once, while w stays held
    assert hub.keys.counts == {"w": 1}
    hub.on_button("up", False)
    assert hub.keys.counts == {}
    hub.on_button("up", True)                      # a short press: no autorun
    hub.on_button("up", False)
    hub._tick(time.monotonic() + 5)
    assert hub.keys.sent.count("↓s") == 1
    hub.on_button("down", True)                    # @autorun: the addon's autorun key
    hub._tick(hub.held_since["down"] + 2.5)
    assert "↓f16" in hub.keys.sent and hub.keys.counts == {"s": 1}

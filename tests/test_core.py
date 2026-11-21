import struct
import time

from ridequest import protocol as p
from ridequest.hub import Hub, MOVE_SOURCE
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
    assert kind == "ride" and pressed == {"a", "shift_up_right"}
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


def make_hub():
    import copy
    hub = Hub(copy.deepcopy(config_mod.DEFAULTS), dry_run=True)
    hub.config["target_app"] = ""
    return hub


def test_movement_threshold_and_hysteresis():
    hub = make_hub()
    hub.config["movement"]["threshold_watts"] = 100
    t = time.monotonic()
    for w in (150, 150, 150):
        hub.on_power(w, 90)
    hub._tick(t)
    assert hub.moving and hub.keys.is_held(MOVE_SOURCE)
    hub.power_samples.clear()
    hub.on_power(92, 80)  # below 100 but within 15 W hysteresis -> keep moving
    hub._tick(time.monotonic())
    assert hub.moving
    hub.power_samples.clear()
    hub.on_power(60, 60)
    hub._tick(time.monotonic())
    assert not hub.moving and not hub.keys.is_held(MOVE_SOURCE)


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
    assert p.decode_controller(bytes.fromhex(idle.replace("08ffffffff0f", "08ffbfffff0f")))[1] == {"shift_up_right"}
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
    hub.power_samples.clear()
    hub.on_power(watts, 80)
    hub._tick(time.monotonic())


def test_walk_below_run_threshold_and_run_above():
    hub = make_hub()  # defaults: move at 60 W, run at 120 W, hysteresis 15 W
    _ride(hub, 80)
    assert hub.moving and hub.walking
    assert hub.keys.sent == ["↓w", "↓num_divide", "↑num_divide"]
    _ride(hub, 115)  # below run threshold: keep walking
    assert hub.walking
    _ride(hub, 130)
    assert not hub.walking and hub.keys.sent[-2:] == ["↓num_divide", "↑num_divide"]
    _ride(hub, 110)  # within hysteresis below 120: keep running
    assert not hub.walking
    _ride(hub, 100)
    assert hub.walking


def test_no_toggle_while_unfocused_or_stopped():
    hub = make_hub()
    hub.focused = False
    _ride(hub, 80)
    assert not hub.walking and hub.keys.sent == []  # toggle waits until WoW is in front
    hub.focused = True
    _ride(hub, 80)
    assert hub.walking
    _ride(hub, 0)
    assert not hub.moving and hub.walking  # standing still keeps the game in walk mode


def test_walk_disabled_runs():
    hub = make_hub()
    hub.config["movement"]["walk_enabled"] = False
    _ride(hub, 80)
    assert hub.moving and not hub.walking and "↓num_divide" not in hub.keys.sent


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
    assert status_title({"watts": 50, "avg_watts": 48, "moving": False}) == "🧍 48 W"
    assert status_title({"watts": 90, "avg_watts": 91, "moving": True, "walking": True}) == "🚶 91 W"
    assert status_title({"watts": 200, "avg_watts": 195, "moving": True, "walking": False}) == "🏃 195 W"
    assert status_title({"watts": 200, "avg_watts": 195, "paused": True}) == "⏸ 195 W"

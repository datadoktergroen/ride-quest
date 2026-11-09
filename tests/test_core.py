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

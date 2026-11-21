"""Decoders for the trainer (FTMS / Cycling Power) and Zwift controllers (Ride / Play / Click).

The Zwift controller protocol is not public. The layout here follows the community
reverse-engineering (Makinolo's write-ups, SwiftControl). Button names are labels only:
the UI's "learn" mode binds whatever ID a physical press produces, so a wrong label
never breaks a mapping.
"""
from __future__ import annotations

import struct

# ---- UUIDs ---------------------------------------------------------------

def uuid16(short: int) -> str:
    return f"0000{short:04x}-0000-1000-8000-00805f9b34fb"

FTMS_SERVICE = uuid16(0x1826)
FTMS_INDOOR_BIKE_DATA = uuid16(0x2AD2)
FTMS_CONTROL_POINT = uuid16(0x2AD9)
CPS_SERVICE = uuid16(0x1818)
CPS_MEASUREMENT = uuid16(0x2A63)

ZWIFT_SERVICES = {
    "00000001-19ca-4651-86e5-fa29dcdd09d1",  # Play / Click / older Ride firmware
    uuid16(0xFC82),                          # Ride (newer firmware)
}
ZWIFT_ASYNC = "00000002-19ca-4651-86e5-fa29dcdd09d1"    # notify: button events
ZWIFT_SYNC_RX = "00000003-19ca-4651-86e5-fa29dcdd09d1"  # write: commands
ZWIFT_SYNC_TX = "00000004-19ca-4651-86e5-fa29dcdd09d1"  # indicate: replies

RIDE_ON = b"RideOn"

# ---- Trainer -------------------------------------------------------------

def parse_cps_measurement(data: bytes) -> int | None:
    """Cycling Power Measurement: flags(u16) + instantaneous power(s16) + optional fields."""
    if len(data) < 4:
        return None
    return struct.unpack_from("<h", data, 2)[0]


def parse_ftms_indoor_bike(data: bytes) -> tuple[int | None, float | None]:
    """FTMS Indoor Bike Data -> (power W, cadence rpm). Fields appear in flag-bit order."""
    if len(data) < 2:
        return None, None
    flags = int.from_bytes(data[0:2], "little")
    i = 2
    power = cadence = None
    try:
        if not flags & 0x0001:  # bit0 "more data" == 0 -> instantaneous speed present
            i += 2
        if flags & 0x0002:      # average speed
            i += 2
        if flags & 0x0004:      # instantaneous cadence, 0.5 rpm
            cadence = int.from_bytes(data[i:i + 2], "little") / 2
            i += 2
        if flags & 0x0008:      # average cadence
            i += 2
        if flags & 0x0010:      # total distance (u24)
            i += 3
        if flags & 0x0020:      # resistance level
            i += 2
        if flags & 0x0040:      # instantaneous power
            power = struct.unpack_from("<h", data, i)[0]
    except (struct.error, IndexError):
        pass
    return power, cadence


def ftms_request_control() -> bytes:
    return bytes([0x00])


def ftms_set_grade(grade_percent: float) -> bytes:
    """Set Indoor Bike Simulation Parameters: wind 0, grade, crr 0.004, cw 0.51."""
    grade = max(-10.0, min(20.0, grade_percent))
    return struct.pack("<BhhBB", 0x11, 0, int(round(grade * 100)), 40, 51)


# ---- Minimal protobuf ----------------------------------------------------

def _varint(buf: bytes, i: int) -> tuple[int, int]:
    result = shift = 0
    while True:
        b = buf[i]
        i += 1
        result |= (b & 0x7F) << shift
        if not b & 0x80:
            return result, i
        shift += 7


def parse_protobuf(buf: bytes) -> list[tuple[int, int, object]]:
    """Decode into [(field, wire_type, value)]. Raises on malformed input."""
    out = []
    i = 0
    while i < len(buf):
        key, i = _varint(buf, i)
        field, wt = key >> 3, key & 7
        if wt == 0:
            v, i = _varint(buf, i)
        elif wt == 2:
            ln, i = _varint(buf, i)
            v = bytes(buf[i:i + ln])
            if len(v) != ln:
                raise ValueError("truncated")
            i += ln
        elif wt == 5:
            v = bytes(buf[i:i + 4]); i += 4
        elif wt == 1:
            v = bytes(buf[i:i + 8]); i += 8
        else:
            raise ValueError(f"wire type {wt}")
        out.append((field, wt, v))
    return out


def _zigzag(n: int) -> int:
    return (n >> 1) ^ -(n & 1)


# ---- Zwift controllers ---------------------------------------------------

MSG_TRAINER_DATA = 0x03  # periodic power/cadence/speed from Zwift-protocol trainers; FTMS covers it
MSG_PLAY = 0x07
MSG_EMPTY = 0x15
MSG_BATTERY = 0x19
MSG_RIDE = 0x23
MSG_CLICK = 0x37

# Zwift Ride button bitmask. A bit is CLEARED while the button is pressed.
RIDE_BUTTONS = {
    # Verified on a real Zwift Ride: D-pad, A/B, and the three buttons by each shifter.
    0x00001: "left",
    0x00002: "up",
    0x00004: "right",
    0x00008: "down",
    0x00010: "a",
    0x00020: "b",
    0x00040: "y",
    0x00080: "z",                 # by pattern (A/B/Y/Z are 0x10-0x80)
    0x00100: "shift_up_left",
    0x00200: "shift_down_left",
    0x00400: "third_left",
    0x00800: "powerup_left",      # by pattern: 4th button of the left group
    0x01000: "shift_up_right",
    0x02000: "shift_down_right",
    0x04000: "third_right",
    0x08000: "powerup_right",     # by pattern: 4th button of the right group
}
RIDE_ANALOG_LOCATIONS = {0: "paddle_left", 1: "paddle_right"}
ANALOG_THRESHOLD = 50  # analog range is roughly -100..100

PLAY_FIELDS = {2: "y", 3: "z", 4: "a", 5: "b", 6: "onoff", 7: "shift"}
CLICK_FIELDS = {1: "plus", 2: "minus"}


def decode_controller(data: bytes) -> tuple[str, set[str] | None, int | None]:
    """Decode one async notification.

    Returns (kind, pressed_buttons, battery). pressed_buttons is None when the
    message carries no button state (keep-alive, battery, unknown).
    """
    if not data:
        return "empty", None, None
    mtype, body = data[0], bytes(data[1:])
    try:
        if mtype == MSG_RIDE:
            return "ride", _decode_ride(body), None
        if mtype == MSG_PLAY:
            return "play", _decode_play(body), None
        if mtype == MSG_CLICK:
            return "click", _decode_click(body), None
        if mtype == MSG_BATTERY:
            for field, wt, v in parse_protobuf(body):
                if field in (1, 2) and wt == 0:  # Ride sends it in field 2
                    return "battery", None, int(v)
            return "battery", None, None
        if mtype in (MSG_EMPTY, MSG_TRAINER_DATA):
            return "keepalive", None, None
    except (ValueError, IndexError):
        return "malformed", None, None
    return f"unknown_0x{mtype:02x}", None, None


def _decode_ride(body: bytes) -> set[str]:
    pressed: set[str] = set()
    for field, wt, v in parse_protobuf(body):
        if field == 1 and wt == 0:
            mask = int(v)
            for i in range(32):  # idle is all ones, so any cleared bit is a pressed button
                bit = 1 << i
                if not mask & bit:
                    pressed.add(RIDE_BUTTONS.get(bit, f"button_0x{bit:x}"))
        elif field == 3 and wt == 2:
            # One analog input per entry: {1: location, 2: zigzag value}. Seen on a real
            # Ride: location 0/1 = left/right brake-lever paddle, full pull = 100.
            loc, val = 0, 0
            for f3, wt3, x in parse_protobuf(v):
                if f3 == 1 and wt3 == 0:
                    loc = int(x)
                elif f3 == 2 and wt3 == 0:
                    val = _zigzag(int(x))
            if abs(val) >= ANALOG_THRESHOLD:
                base = RIDE_ANALOG_LOCATIONS.get(loc, f"analog{loc}")
                inward = val > 0 if loc == 0 else val < 0  # the right bar is mirrored
                pressed.add(f"{base}_{'in' if inward else 'out'}")
    return pressed


def _decode_play(body: bytes) -> set[str]:
    fields = {f: v for f, wt, v in parse_protobuf(body) if wt == 0}
    side = "right" if fields.get(1, 1) == 0 else "left"
    pressed: set[str] = set()
    for f, name in PLAY_FIELDS.items():
        if fields.get(f, 1) == 0:  # 0 = pressed
            pressed.add(f"{side}_{name}")
    for f, raw in fields.items():
        if f >= 8:
            val = _zigzag(int(raw))
            if val >= ANALOG_THRESHOLD:
                pressed.add(f"{side}_analog{f}_pos")
            elif val <= -ANALOG_THRESHOLD:
                pressed.add(f"{side}_analog{f}_neg")
    return pressed


def _decode_click(body: bytes) -> set[str]:
    fields = {f: v for f, wt, v in parse_protobuf(body) if wt == 0}
    return {name for f, name in CLICK_FIELDS.items() if fields.get(f, 1) == 0}

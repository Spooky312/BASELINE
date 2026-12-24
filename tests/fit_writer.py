"""Writes small, real FIT files, so tests run the app's actual FIT decoder.
Nothing here is real data. Field numbers are from Garmin's public FIT profile."""
from __future__ import annotations

import struct
from datetime import datetime, timezone

EPOCH = datetime(1989, 12, 31, tzinfo=timezone.utc).timestamp()     # FIT time starts here
START = datetime(2026, 3, 1, 7, tzinfo=timezone.utc).timestamp()

ENUM, UINT8, UINT16, UINT32, SINT32, UINT32Z = 0x00, 0x02, 0x84, 0x86, 0x85, 0x8C
FORMAT = {ENUM: "B", UINT8: "B", UINT16: "H", UINT32: "I", SINT32: "i", UINT32Z: "I"}
MISSING = {ENUM: 0xFF, UINT8: 0xFF, UINT16: 0xFFFF, UINT32: 0xFFFFFFFF, SINT32: 0x7FFFFFFF, UINT32Z: 0}

# name -> (message number, {field: (number, type, scale, offset)})
MESSAGES = {
    "file_id": (0, {"type": (0, ENUM, 1, 0)}),
    "session": (18, {"timestamp": (253, UINT32, 1, 0), "start_time": (2, UINT32, 1, 0), "sport": (5, ENUM, 1, 0),
                     "sub_sport": (6, ENUM, 1, 0), "pool_length": (44, UINT16, 100, 0), "pool_length_unit": (46, ENUM, 1, 0)}),
    "record": (20, {"timestamp": (253, UINT32, 1, 0), "position_lat": (0, SINT32, 1, 0), "position_long": (1, SINT32, 1, 0),
                    "altitude": (2, UINT16, 5, 500), "heart_rate": (3, UINT8, 1, 0), "cadence": (4, UINT8, 1, 0),
                    "distance": (5, UINT32, 100, 0), "speed": (6, UINT16, 1000, 0), "power": (7, UINT16, 1, 0)}),
    "event": (21, {"timestamp": (253, UINT32, 1, 0), "event": (0, ENUM, 1, 0), "event_type": (1, ENUM, 1, 0)}),
    "device_info": (23, {"timestamp": (253, UINT32, 1, 0), "device_type": (1, UINT8, 1, 0), "manufacturer": (2, UINT16, 1, 0),
                         "serial_number": (3, UINT32Z, 1, 0), "source_type": (25, ENUM, 1, 0)}),
    "length": (101, {"timestamp": (253, UINT32, 1, 0), "start_time": (2, UINT32, 1, 0), "total_elapsed_time": (3, UINT32, 1000, 0),
                     "total_timer_time": (4, UINT32, 1000, 0), "total_strokes": (5, UINT16, 1, 0), "swim_stroke": (7, ENUM, 1, 0),
                     "length_type": (12, ENUM, 1, 0)}),
    "time_in_zone": (216, {"reference_mesg": (0, UINT16, 1, 0), "time_in_hr_zone": (2, UINT32, 1000, 0),
                           "hr_zone_high_boundary": (6, UINT8, 1, 0), "hr_calc_type": (10, ENUM, 1, 0)}),
}
RUNNING, CYCLING, SWIMMING = 1, 2, 5
TREADMILL, INDOOR_CYCLING, LAP_SWIMMING, OPEN_WATER = 1, 6, 17, 18
FREESTYLE, BACKSTROKE, DRILL = 0, 1, 4
TIMER, TIMER_START, TIMER_STOP = 0, 0, 4
ANT_PLUS, BIKE_POWER = 1, 11


def crc(data: bytes) -> int:
    table = (0x0000, 0xCC01, 0xD801, 0x1400, 0xF001, 0x3C00, 0x2800, 0xE401,
             0xA001, 0x6C00, 0x7800, 0xB401, 0x5000, 0x9C01, 0x8801, 0x4400)
    value = 0
    for byte in data:
        for nibble in (byte & 0xF, byte >> 4):
            value = (value >> 4) & 0x0FFF ^ table[value & 0xF] ^ table[nibble]
    return value


def fit(*messages: tuple[str, dict]) -> bytes:
    """A FIT file from (message name, {field: value}). Times are Unix seconds,
    degrees are degrees, and None is written as FIT's own "missing" value."""
    body = b""
    for name, values in (("file_id", {"type": 4}), *messages):
        number, fields = MESSAGES[name]
        used = {k: fields[k] for k in values}
        body += struct.pack("<BBBHB", 0x40, 0, 0, number, len(used))
        body += b"".join(struct.pack("<BBB", num, struct.calcsize(FORMAT[kind]) * len(values[key]
                                     if isinstance(values[key], tuple) else (values[key],)), kind)
                         for key, (num, kind, _, _) in used.items())
        body += b"\x00"
        for key, (_, kind, scale, offset) in used.items():
            field = values[key]
            for v in field if isinstance(field, tuple) else (field,):
                if v is None:
                    v = MISSING[kind]
                elif key in ("timestamp", "start_time"):
                    v = round(v - EPOCH)
                elif key.startswith("position_"):
                    v = round(v * 2 ** 31 / 180)
                else:
                    v = round((v + offset) * scale)
                body += struct.pack("<" + FORMAT[kind], v)
    head = struct.pack("<BBHI4s", 14, 0x20, 2140, len(body), b".FIT")
    head += struct.pack("<H", crc(head))
    return head + body + struct.pack("<H", crc(head + body))


def records(n: int, start: float = START, every: int = 1, **fields) -> list[tuple[str, dict]]:
    """n records. A field can be a value, or a function of the record's number."""
    return [("record", {"timestamp": start + i * every, **{k: v(i) if callable(v) else v for k, v in fields.items()}})
            for i in range(n)]


def session(sport: int, sub_sport: int = 0, **more) -> tuple[str, dict]:
    return "session", {"timestamp": START + 1, "start_time": START, "sport": sport, "sub_sport": sub_sport, **more}


def event(kind: int, at: float) -> tuple[str, dict]:
    return "event", {"timestamp": at, "event": TIMER, "event_type": kind}


def pool_swim(plan: list[tuple], pool: float = 25, yards: bool = False) -> bytes:
    """plan: (seconds, strokes, stroke) for a length, or (seconds,) for a rest."""
    out, at = [], START
    for seconds, *swim in plan:
        strokes, stroke = swim or (None, None)
        out.append(("length", {"timestamp": at + seconds, "start_time": at, "total_elapsed_time": seconds,
                               "total_timer_time": seconds, "total_strokes": strokes, "swim_stroke": stroke,
                               "length_type": 1 if swim else 0}))
        at += seconds
    hr = records(int(at - START) // 5 + 1, every=5, heart_rate=140)
    return fit(*hr, *out, session(SWIMMING, LAP_SWIMMING, pool_length=pool * (0.9144 if yards else 1), pool_length_unit=int(yards)))

"""Static, non-identifying fixture review. Never connects to a board or writes settings."""
import argparse
import json
from pathlib import Path

# Match config.h, guard.h and the only board accepted by build_rover.py.
BOARD = {"target": "esp32s3", "board": "bread-compact-wifi-lcd", "flash_mib": 16,
         "screen": "ST7789-240x280", "sda": 1, "scl": 2, "bus_hz": 400000,
         "pca_address": 0x40, "pwm_hz": 1000, "channels": [0, 1, 2, 3]}
PINS = ("cliff", "front", "la", "lb", "ra", "rb")
CANDIDATES = {8, 9, 21, 38, 47, 48}
CONFIRM = ("schematic_checked", "power_isolated", "logic_levels_checked", "driver_table_checked",
           "independent_stop_checked", "contacts_nc_checked", "encoder_mapping_checked")
TEMPLATE = dict(BOARD, **dict.fromkeys(PINS + CONFIRM), imu=None, imu_address=None,
                upright_z=None, tilt_limit_deg=None, front_address=None, floor_address=None,
                motion=False, balance=False, simulation=False)


def same(value, expected):
    return json.dumps(value, sort_keys=True) == json.dumps(expected, sort_keys=True)


def issues(record):
    if not isinstance(record, dict) or set(record) - TEMPLATE.keys():
        return ["unexpected fields or format"]
    errors = []
    for key, expected in TEMPLATE.items():
        if record.get(key) is None:
            errors.append("unconfirmed " + key)
        elif expected is not None and not same(record[key], expected):
            errors.append("mismatch " + key)
    for key in CONFIRM:
        if record.get(key) is not None and record[key] is not True:
            errors.append("unverified " + key)
    used = set()
    for key in PINS:
        pin = record.get(key)
        if pin is None:
            continue
        if type(pin) is not int or pin not in CANDIDATES or pin in used:
            errors.append("reserved, duplicate or invalid GPIO " + key)
        else:
            used.add(pin)
    for key, match in (("imu", lambda x: x == "MPU-6050"),
                       ("imu_address", lambda x: same(x, 0x68)),
                       ("upright_z", lambda x: type(x) is int and x in (-1, 1)),
                       ("tilt_limit_deg", lambda x: type(x) is int and 0 < x < 90)):
        if record.get(key) is not None and not match(record[key]):
            errors.append("unsupported " + key)
    # Only the shared bus is covered here. A mux requires separate fixture review.
    occupied = {0x40, 0x38, 0x68}
    for key in ("front_address", "floor_address"):
        address = record.get(key)
        if address is None:
            continue
        if type(address) is not int or not 0x08 <= address <= 0x77 or address in occupied:
            errors.append("I2C collision or invalid address " + key)
        else:
            occupied.add(address)
    return errors


def unique(pairs):
    if len(dict(pairs)) != len(pairs):
        raise ValueError("duplicate field")
    return dict(pairs)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("record", type=Path, nargs="?", help="omit for a blank template")
    args = parser.parse_args()
    if not args.record:
        print(json.dumps(TEMPLATE, indent=2))
        return
    try:
        if args.record.stat().st_size > 4096:
            raise ValueError()
        errors = issues(json.loads(args.record.read_text("utf8"), object_pairs_hook=unique))
    except (OSError, ValueError, RecursionError):
        parser.error("invalid fixture JSON, duplicate fields or unreadable record")
    print(json.dumps(dict(static_match=not errors, errors=errors, motion=False, balance=False)))
    if errors:
        raise SystemExit(1)


if __name__ == "__main__":
    main()

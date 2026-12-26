#!/usr/bin/env python3
"""
Bian Rover V1.5 — Turnkey Wireless HTTP OTA Upgrade Script (Zero External Dependencies)

Usage:
  # Check robot status only (read-only)
  python scripts/ota_upgrade_rover.py --check-only

  # Upload compiled firmware .bin over Wi-Fi and verify partition flip + version
  python scripts/ota_upgrade_rover.py --bin C:\\Users\\HCLG\\Projects\\xiaozhi-esp32\\build\\xiaozhi.bin
"""

if __name__ == "__main__":
    import os
    if os.environ.get("BIAN_LEGACY_OPT_IN") != "1":
        raise SystemExit("Legacy entry disabled. Use server/bian_runtime.py and docs/OPERATIONS.md")


import argparse
import json
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

DEFAULT_ROVER_IP = "192.168.1.144"
DEFAULT_BIN_PATH = r"C:\Users\HCLG\Projects\xiaozhi-esp32\build\xiaozhi.bin"

# Bypass system HTTP/SOCKS proxies (e.g. Mihomo/Clash) so LAN requests always hit the robot directly
_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def get_status(ip: str, timeout: float = 5.0) -> dict:
    url = f"http://{ip}/api/status"
    with _OPENER.open(url, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def print_status(label: str, st: dict) -> None:
    chassis = st.get("chassis", {})
    print(
        f"[{label}] version={st.get('version')} "
        f"partition={st.get('running_partition')}->{st.get('next_ota_partition')} "
        f"compile={st.get('compile_time')} rssi={st.get('rssi')}dBm "
        f"uptime={st.get('uptime_s')}s "
        f"pca9685={chassis.get('pca9685_online')} awake={chassis.get('pca_awake')}"
    )


def upload_ota(ip: str, bin_path: Path, timeout: float = 120.0) -> str:
    data = bin_path.read_bytes()
    if len(data) < 4096 or data[0] != 0xE9:
        raise ValueError(
            f"Invalid ESP32 firmware image: {bin_path} "
            f"(size={len(data)}, magic=0x{data[0]:02x}, expected 0xE9)"
        )
    print(f"[OTA] Uploading {bin_path} ({len(data):,} bytes) -> http://{ip}/api/ota ...")
    req = urllib.request.Request(
        f"http://{ip}/api/ota",
        data=data,
        method="POST",
        headers={
            "Content-Type": "application/octet-stream",
            "Content-Length": str(len(data)),
        },
    )
    with _OPENER.open(req, timeout=timeout) as resp:
        body = resp.read().decode("utf-8", errors="ignore")
        print(f"[OTA] Upload response (HTTP {resp.status}): {body}")
        return body


def wait_for_reboot(ip: str, old_partition: str, old_uptime: int, wait_s: int = 45) -> dict:
    print(f"[OTA] Waiting up to {wait_s}s for robot to reboot and reconnect...")
    time.sleep(5)
    deadline = time.time() + wait_s
    last_err = None
    while time.time() < deadline:
        try:
            st = get_status(ip, timeout=3.0)
            new_part = st.get("running_partition", "")
            new_uptime = int(st.get("uptime_s", 999999))
            if new_part != old_partition or new_uptime < old_uptime:
                return st
        except Exception as e:
            last_err = e
        time.sleep(2)
    raise TimeoutError(f"Robot did not come back with new firmware within {wait_s}s (last_err={last_err})")


def main() -> int:
    parser = argparse.ArgumentParser(description="Bian Rover V1.5 Wireless OTA Upgrade Tool")
    parser.add_argument("--ip", default=DEFAULT_ROVER_IP, help=f"Robot LAN IP (default: {DEFAULT_ROVER_IP})")
    parser.add_argument("--bin", default=DEFAULT_BIN_PATH, help=f"Firmware .bin path (default: {DEFAULT_BIN_PATH})")
    parser.add_argument("--check-only", action="store_true", help="Only query robot status without flashing")
    parser.add_argument("--wait", type=int, default=45, help="Seconds to wait for reboot verification")
    args = parser.parse_args()

    try:
        before = get_status(args.ip)
    except Exception as e:
        print(f"[ERROR] Cannot reach robot at http://{args.ip}/api/status: {e}", file=sys.stderr)
        return 1

    print_status("BEFORE", before)
    if args.check_only:
        return 0

    bin_path = Path(args.bin)
    if not bin_path.is_file():
        print(f"[ERROR] Firmware file not found: {bin_path}", file=sys.stderr)
        return 2

    old_part = before.get("running_partition", "")
    old_uptime = int(before.get("uptime_s", 0))

    try:
        upload_ota(args.ip, bin_path)
    except urllib.error.HTTPError as e:
        print(f"[ERROR] OTA upload HTTP {e.code}: {e.read().decode('utf-8', 'ignore')}", file=sys.stderr)
        return 3
    except Exception as e:
        print(f"[ERROR] OTA upload failed: {e}", file=sys.stderr)
        return 3

    try:
        after = wait_for_reboot(args.ip, old_part, old_uptime, wait_s=args.wait)
    except Exception as e:
        print(f"[ERROR] Post-OTA verification failed: {e}", file=sys.stderr)
        return 4

    print_status("AFTER ", after)
    if after.get("running_partition") == old_part:
        print("[WARN] Partition did not flip! Firmware may have rolled back.", file=sys.stderr)
        return 5

    print("[SUCCESS] Wireless OTA upgrade verified! Dual-partition flip succeeded.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

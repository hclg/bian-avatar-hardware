"""Offline check for a fresh V5 board. Never print enrollment values or touch a device."""
import argparse
import csv
import hmac
import os
from pathlib import Path
import re
import sys
import tomllib

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "server"))
import bian_identity as identity


def check(config, private_csv, discovery, websocket):
    device = os.environ["BIAN_DEVICE_ID"].lower()
    client = os.environ["BIAN_CLIENT_ID"]
    if not re.fullmatch(r"(?:[0-9a-f]{2}:){5}[0-9a-f]{2}", device):
        return "device format"
    if not re.fullmatch(r"[A-Za-z0-9_:.-]{1,80}", client):
        return "client format"
    if config.get("legacy_discovery") or "offer_release" in config:
        return "gateway policy"
    if config["advertise"] != identity.route(websocket, "wss"):
        return "advertised endpoint"
    if private_csv.is_symlink() or not private_csv.is_file() or private_csv.stat().st_mode & 0o077:
        return "private file permissions"
    with private_csv.open(encoding="ascii", newline="") as source:
        rows = list(csv.reader(source, strict=True))
    if len(rows) != 9 or len(rows[4]) != 4:
        return "fresh enrollment layout"
    token = rows[4][3]
    if rows != [
        ["key", "type", "encoding", "value"],
        ["bian_board", "namespace", "", ""],
        ["uuid", "data", "string", client],
        ["bian_ws", "namespace", "", ""],
        ["token", "data", "string", token],
        ["url", "data", "string", websocket],
        ["version", "data", "i32", "1"],
        ["bian", "namespace", "", ""],
        ["ota_url", "data", "string", identity.route(discovery, "https")],
    ]:
        return "board fields or routes"
    expected = identity.active(config["registry"], identity.key(device, client))
    if not re.fullmatch(r"[A-Za-z0-9_-]{43}", token) or not expected or not hmac.compare_digest(
        expected, identity.digest(token)
    ):
        return "registration"
    return None


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("config", type=Path)
    parser.add_argument("private_csv", type=Path)
    parser.add_argument("discovery")
    parser.add_argument("websocket")
    args = parser.parse_args()
    try:
        with args.config.open("rb") as source:
            error = check(tomllib.load(source), args.private_csv, args.discovery, args.websocket)
    except Exception:
        error = "unavailable or malformed input"
    if error:
        raise SystemExit("HOLD: " + error)
    print("Offline registration matches. Board identity, installation and pairing unverified.")

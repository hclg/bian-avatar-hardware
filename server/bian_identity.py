"""Offline one-rover enrollment. A device identifier is never a credential."""

import argparse
import csv
import hashlib
import hmac
import json
import os
from pathlib import Path
import re
import secrets
import sqlite3
from urllib.parse import urlsplit
from contextlib import closing


def digest(value):
    return hashlib.sha256(value.encode("ascii")).hexdigest()


def key(device, client):
    return digest(device.lower() + "\0" + client)


def active(database, ident):
    # A missing, empty, locked or corrupted registry fails closed, including live sockets.
    try:
        with closing(
            sqlite3.connect(
                Path(database).resolve().as_uri() + "?mode=ro", uri=True, timeout=0.05
            )
        ) as db:
            row = db.execute(
                "SELECT fingerprint FROM rover WHERE id=?", (ident,)
            ).fetchone()
            return row[0] if row else None
    except sqlite3.Error:
        return None


def authorize(request, database, ident):
    value = request.headers.get("Authorization", "")
    expected = active(database, ident)
    if (
        expected
        and not request.headers.get("Origin")
        and value.isascii()
        and value.startswith("Bearer ")
        and hmac.compare_digest(expected, digest(value[7:]))
    ):
        return expected
    return None


def route(value, kind):
    target = urlsplit(value)
    if (
        target.scheme != kind
        or not target.hostname
        or target.username is not None
        or target.query
        or target.fragment
        or not value.isascii()
        or any(c.isspace() or c in ',\\"' for c in value)
    ):
        raise ValueError("invalid device route")
    return value


def enroll(database, operation, identity, output=None, previous=None):
    ident = key(identity["device"], identity["client"])
    if not all(
        re.fullmatch(r"[A-Za-z0-9_:.-]{1,80}", identity[k])
        for k in ("device", "client")
    ):
        raise ValueError("invalid identifiers")
    if operation not in ("enroll", "rotate", "migrate", "revoke"):
        raise ValueError("unknown operation")
    with closing(sqlite3.connect(database)) as db, db:
        db.execute(
            "CREATE TABLE IF NOT EXISTS rover (id TEXT PRIMARY KEY, fingerprint TEXT UNIQUE)"
        )
        db.execute("CREATE TABLE IF NOT EXISTS retired (fingerprint TEXT PRIMARY KEY)")
        db.execute("BEGIN IMMEDIATE")
        row = db.execute(
            "SELECT fingerprint FROM rover WHERE id=?", (ident,)
        ).fetchone()
        if bool(row) != (operation in ("rotate", "revoke")):
            raise ValueError("unexpected registration state")
        if row and row[0]:
            db.execute("INSERT OR IGNORE INTO retired VALUES(?)", (row[0],))
        if operation == "revoke":
            db.execute("UPDATE rover SET fingerprint=NULL WHERE id=?", (ident,))
            return
        if operation == "migrate":
            token = previous.read_text("ascii").strip()
            if db.execute("SELECT 1 FROM retired WHERE fingerprint=?", (digest(token),)).fetchone():
                raise ValueError("retired credentials must never be re-imported")
            if not token.isprintable() or " " in token or len(token) < 32:
                raise ValueError("cannot migrate weak credential")
        else:
            token = secrets.token_urlsafe(32)
            rows = [
                ("key", "type", "encoding", "value"),
                ("bian_board", "namespace", "", ""),
                ("uuid", "data", "string", identity["client"]),
                ("bian_ws", "namespace", "", ""),
                ("token", "data", "string", token),
                ("url", "data", "string", route(identity["ws"], "wss")),
                ("version", "data", "i32", "1"),
                ("bian", "namespace", "", ""),
                ("ota_url", "data", "string", route(identity["ota"], "https")),
            ]
            if identity.get("ws_backup"):
                backup = route(identity["ws_backup"], "wss")
                if backup == identity["ws"] or not identity.get("backup"):
                    raise ValueError("need a separate owned backup pair")
                rows.insert(
                    rows.index(("bian", "namespace", "", "")),
                    ("backup_url", "data", "string", backup),
                )
            if identity.get("backup"):
                if identity["backup"] == identity["ota"]:
                    raise ValueError("duplicate discovery endpoint")
                rows.append(
                    (
                        "ota_url_backup",
                        "data",
                        "string",
                        route(identity["backup"], "https"),
                    )
                )
            if "release" in identity:
                item = identity["release"]
                if not re.fullmatch(r"[0-9]{1,5}(?:[.][0-9]{1,5}){2}", item["version"]):
                    raise ValueError("invalid release version")
                rows.extend(
                    [
                        ("release_url", "data", "string", route(item["url"], "https")),
                        ("release_ver", "data", "string", item["version"]),
                    ]
                )
            with os.fdopen(
                os.open(output, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600),
                "w",
                encoding="ascii",
                newline="",
            ) as handle:
                csv.writer(handle).writerows(rows)
                handle.flush()
                os.fsync(handle.fileno())
        db.execute(
            "INSERT INTO rover VALUES (?, ?) ON CONFLICT(id) DO UPDATE SET fingerprint=excluded.fingerprint",
            (ident, digest(token)),
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("operation", choices=["enroll", "revoke", "rotate", "migrate"])
    parser.add_argument("database", type=Path)
    parser.add_argument(
        "identity",
        type=Path,
        help="private JSON with device, client, ws, ota and optional backup",
    )
    parser.add_argument(
        "--output", type=Path, help="new private NVS csv, never commit or send via chat"
    )
    parser.add_argument(
        "--previous", type=Path, help="legacy token file only for migration"
    )
    args = parser.parse_args()
    if (args.operation in ("enroll", "rotate") and not args.output) or (
        args.operation == "migrate" and not args.previous
    ):
        parser.error("missing private file argument")
    try:
        enroll(
            args.database,
            args.operation,
            json.loads(args.identity.read_text("utf8")),
            args.output,
            args.previous,
        )
    except (KeyError, ValueError, OSError, sqlite3.Error):
        parser.error("operation rejected, verify private inputs and registration state")

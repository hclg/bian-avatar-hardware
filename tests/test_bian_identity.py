"""Registry lifecycle through the same gateway routes used by the board."""

import asyncio
import csv
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from aiohttp import WSServerHandshakeError
from aiohttp.test_utils import TestClient, TestServer

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "server"))
from bian_gateway import Gateway
from bian_identity import enroll, active, key


class Identity(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self.db = root / "registry"
        self.csv = root / "nvs"
        self.args = {
            "device": "car",
            "ws_backup": "wss://secondary.invalid/xiaozhi/v1/",
            "client": "unit",
            "ws": "wss://own.invalid/xiaozhi/v1/",
            "ota": "https://own.invalid/xiaozhi/ota/",
            "backup": "https://backup.invalid/xiaozhi/ota/",
        }

    def test_migration_and_bad_config(self):
        with self.assertRaises(ValueError):
            enroll(
                self.db, "enroll", dict(self.args, ws="ws://plain.invalid"), self.csv
            )
        with self.assertRaises(ValueError):
            enroll(
                self.db,
                "enroll",
                dict(self.args, ws_backup="ws://insecure.invalid"),
                self.csv,
            )
        self.csv.write_text("x" * 42)
        enroll(self.db, "migrate", self.args, previous=self.csv)
        self.assertIsNotNone(active(self.db, key("car", "unit")))
        with self.assertRaises(ValueError):
            enroll(self.db, "enroll", self.args, self.csv)
        with self.assertRaises(FileExistsError):
            enroll(self.db, "rotate", self.args, self.csv)
        self.assertNotIn(b"x" * 42, self.db.read_bytes())

    def test_retired_secret_cannot_migrate_as_a_different_device(self):
        self.csv.write_text("y" * 42)
        enroll(self.db, "migrate", self.args, previous=self.csv)
        enroll(self.db, "revoke", self.args)
        with self.assertRaises(ValueError):
            enroll(self.db, "migrate", dict(self.args, device="other"), previous=self.csv)
        self.assertIsNone(active(self.db, key("car", "unit")))
        self.assertIsNone(active(self.db, key("other", "unit")))

    async def test_rotate_revoke_and_disconnect(self):
        enroll(self.db, "enroll", self.args, self.csv)
        with self.csv.open() as f:
            token = next(row[3] for row in csv.reader(f) if row[0] == "token")
        rows = list(csv.reader(self.csv.read_text().splitlines()))
        self.assertLess(
            [r[0] for r in rows].index("backup_url"), [r[0] for r in rows].index("bian")
        )
        self.assertNotIn(token.encode(), self.db.read_bytes())
        if os.name == "posix":
            self.assertEqual(self.csv.stat().st_mode & 0o777, 0o600)
        opus = os.getenv("BIAN_TEST_OPUS")
        with patch.dict(
            os.environ, {"BIAN_CLIENT_ID": "unit", "BIAN_DEVICE_ID": "car"}, clear=True
        ):
            app = Gateway(
                dict(
                    advertise=self.args["ws"],
                    registry=self.db,
                    offer_release={"version": "5.0.8", "reboot_idle": True,
                                   "url": "https://bian.hclogo.cn/bian/firmware/5.0.8.bin"},
                    libopus=opus,
                )
            ).application()
        headers = {"Device-Id": "car", "Client-Id": "unit"}
        async with TestClient(TestServer(app, host="127.0.0.1")) as client:
            self.assertEqual(
                (await client.post("/xiaozhi/ota/", headers=headers)).status, 403
            )
            self.assertEqual((await (await client.get("/health")).json())["rover_events"],
                             dict(discovery_auth=0, ws_auth=0, hello=0))
            headers["Authorization"] = "Bearer " + token
            reply = await client.post("/xiaozhi/ota/", headers=headers)
            self.assertEqual(reply.status, 200)
            self.assertNotIn(token, await reply.text())
            self.assertEqual((await reply.json())["firmware"]["version"], "5.0.8")
            ws = await client.ws_connect("/xiaozhi/v1/", headers=headers)
            await ws.send_json(
                dict(
                    type="hello",
                    transport="websocket",
                    audio_params=dict(
                        format="opus", sample_rate=16000, channels=1, frame_duration=60
                    ),
                )
            )
            self.assertEqual((await ws.receive_json(timeout=2))["type"], "hello")
            stats = dict(type="voice_stats", detector=1, local_frames=0, wakes=0, starts=0,
                         captured=0, read_failed=0, encoded=0, sent=0, dropped=0, reconnects=0,
                         firmware="5.0.7", slot=0x410000, valid=1)
            await ws.send_json(dict(stats, valid=0))
            await ws.send_json(dict(stats, detector=0))
            await ws.send_json(dict(stats, firmware="5.0.8"))
            await ws.send_json(stats)
            hint = await ws.receive_json(timeout=2)
            self.assertEqual((hint["type"], hint["version"]), ("ota_check", "5.0.8"))
            await ws.send_json(stats)
            enroll(self.db, "rotate", self.args, self.csv.with_suffix(".new"))
            await asyncio.wait_for(ws.receive(), 2)
            self.assertTrue(ws.closed)
            with self.assertRaises(WSServerHandshakeError):
                await client.ws_connect("/xiaozhi/v1/", headers=headers)
            state = await (await client.get("/health")).json()
            self.assertFalse(state["device"])
            self.assertEqual(state["rover_events"], dict(discovery_auth=1, ws_auth=1, hello=1))
            enroll(self.db, "revoke", self.args)
            self.assertEqual((await client.get("/ready")).status, 503)

"""Synthetic tests for explicit permanent ordinary software access codes."""
import asyncio
from contextlib import closing
import json
import os
from pathlib import Path
import re
import secrets
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

import test_bian_owner as fixture
from test_bian_relay import frame
import bian_identity as identity
import bian_owner
import bian_providers
import bian_remote
import bian_runtime

REPO = Path(__file__).resolve().parents[1]


def write_toml(path, cfg):
    lines = []
    tables = []
    for k, v in cfg.items():
        if isinstance(v, dict):
            tables.append((k, v))
        elif isinstance(v, bool):
            lines.append(f"{k} = {'true' if v else 'false'}")
        elif isinstance(v, int):
            lines.append(f"{k} = {v}")
        else:
            lines.append(f"{k} = {json.dumps(v)}")
    for name, table in tables:
        lines.append(f"\n[{name}]")
        for k, v in table.items():
            if isinstance(v, bool):
                lines.append(f"{k} = {'true' if v else 'false'}")
            elif isinstance(v, int):
                lines.append(f"{k} = {v}")
            else:
                lines.append(f"{k} = {json.dumps(v)}")
    path.write_text("\n".join(lines) + "\n", encoding="utf8")


class PermanentSoftwareCode(unittest.IsolatedAsyncioTestCase):
    client, state, event, act, raw = (
        getattr(fixture.Owner, name) for name in ("client", "state", "event", "act", "raw")
    )

    async def asyncSetUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        env = patch.dict(os.environ, CREDENTIALS_DIRECTORY=str(self.root))
        env.start()
        self.addCleanup(env.stop)
        self.ag_key = secrets.token_urlsafe(32)
        key_path = self.root / "BIAN_AG_KEY"
        key_path.write_text(self.ag_key)
        key_path.chmod(0o400)
        self.db_path = self.root / "owner.sqlite"
        self.cfg = dict(
            role="gateway",
            software_only=True,
            software_owner=True,
            owner_origin=fixture.ORIGIN,
            owner_database=str(self.db_path),
            journal=str(self.root / "usage"),
            gateway_inference="transition_ag",
            move=False,
            share_context=False,
            cloud_calls_per_day=5,
            budget_database=str(self.root / "ag.db"),
            llm=dict(url="http://127.0.0.1:9881/v1", model="local", display_name="loopback"),
            ag=dict(
                enabled=True,
                cloud=True,
                credential="BIAN_AG_KEY",
                max_tokens=256,
                model="gemini-test",
                url="https://127.0.0.1:8143/v1",
            ),
        )
        self.cfg_path = self.root / "gateway.toml"
        write_toml(self.cfg_path, self.cfg)
        self.old_code = secrets.token_urlsafe(32)
        self._seed_prod_like_expired_db(self.old_code)
        self.headers = dict(
            Host="companion.invalid",
            Origin=fixture.ORIGIN,
            Authorization="Bearer " + self.old_code,
        )
        self.thread = secrets.token_hex(16)
        self.calls = []
        self.answer = frame("合成深思考答复")

        async def fake_request(cfg, path, **kwargs):
            self.calls.append((cfg["model"], kwargs["json"]["messages"]))
            return json.dumps(self.answer).encode()

        mock = patch.object(bian_providers, "request", fake_request)
        mock.start()
        self.addCleanup(mock.stop)
        await self.restart()

    def _seed_prod_like_expired_db(self, token):
        """Replicate deployed 5ce08feb DB: expired software-owner-v1, empty personal_owner,
        no online_owner / remote_pages / permanent_owner tables."""
        binding = bian_owner.scope(bian_owner.SOFTWARE, identity.digest(fixture.ORIGIN))
        expired_until = int(time.time()) - 3600
        with closing(sqlite3.connect(self.db_path)) as db, db:
            db.execute("PRAGMA journal_mode=WAL")
            db.execute("CREATE TABLE owner (id TEXT PRIMARY KEY, binding TEXT, token TEXT, until INTEGER)")
            db.execute("CREATE TABLE personal_owner (id TEXT PRIMARY KEY, token TEXT NOT NULL)")
            db.execute(
                "INSERT INTO owner VALUES(?,?,?,?)",
                (bian_owner.SOFTWARE, binding, identity.digest(token), expired_until),
            )

    async def restart(self):
        self.g = bian_runtime.check(self.cfg)
        self.server = await self.client(self.g.application("voice"))
        self.addAsyncCleanup(self.g.meter.drain)

    def run_owner_cli(self, *args):
        env = dict(os.environ, PYTHONPATH=str(REPO / "server"))
        return subprocess.run(
            [sys.executable, "-B", str(REPO / "server/bian_owner.py"), *args],
            capture_output=True,
            text=True,
            env=env,
            timeout=10,
        )

    def set_token(self, token):
        self.headers["Authorization"] = "Bearer " + token

    async def test_prod_transition_ag_expired_upgrade_beyond_7d_restart_remote_and_revoke(self):
        # 1. Expired old code fails with 401; regular grant on transition_ag is still refused.
        self.assertEqual((await self.raw(dict(op="state"))).status, 401)
        out_rejected = self.root / "rejected.txt"
        res = self.run_owner_cli("grant", str(self.cfg_path), "--software", "--output", str(out_rejected))
        self.assertNotEqual(res.returncode, 0)
        self.assertFalse(out_rejected.exists())

        # 2. Explicit permanent operation succeeds on existing expired transition_ag DB.
        out_perm = self.root / "permanent.txt"
        res = self.run_owner_cli("permanent", str(self.cfg_path), "--software", "--output", str(out_perm))
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(out_perm.stat().st_mode & 0o777, 0o600)
        new_code = out_perm.read_text().strip()
        self.assertRegex(new_code, r"\A[A-Za-z0-9_-]{43}\Z")
        self.assertNotEqual(new_code, self.old_code)

        # Verify DB schema: until IS NULL (no fake far-future int), explicit permanent_owner row,
        # no personal/online expansion.
        with closing(sqlite3.connect(self.db_path)) as db:
            owner_row = db.execute("SELECT id, binding, token, until FROM owner").fetchall()
            perm_row = db.execute("SELECT id, binding, token FROM permanent_owner").fetchall()
            personal_rows = db.execute("SELECT * FROM personal_owner").fetchall()
            online_rows = db.execute("SELECT * FROM online_owner").fetchall()
        self.assertEqual(len(owner_row), 1)
        self.assertIsNone(owner_row[0][3])
        self.assertEqual(perm_row, [(owner_row[0][0], owner_row[0][1], owner_row[0][2])])
        self.assertEqual(personal_rows, [])
        self.assertEqual(online_rows, [])

        # 3. Old code remains dead; new code works; duplicate permanent call is refused.
        self.assertEqual((await self.raw(dict(op="state"))).status, 401)
        self.set_token(new_code)
        st = await self.state()
        self.assertTrue(st["software"])
        self.assertNotIn("online", st)
        self.assertEqual(st["remote"], {"ag": True})

        out_dup = self.root / "duplicate.txt"
        dup = self.run_owner_cli("permanent", str(self.cfg_path), "--software", "--output", str(out_dup))
        self.assertNotEqual(dup.returncode, 0)
        self.assertFalse(out_dup.exists())
        # Active permanent code is untouched after refused duplicate call.
        self.assertTrue((await self.state())["software"])

        # 4. Restart gateway: permanent code still works and passes preflight check.
        await self.restart()
        self.assertTrue((await self.state())["software"])

        # 5. Beyond 7 days (+30 days and +10 years): permanent code still valid,
        #    while per-page AG approval stays strictly time-limited (15 min).
        base_now = time.time()
        for delta_days in (30, 3650):
            future = base_now + delta_days * 86400
            with patch.object(bian_owner.time, "time", return_value=future), \
                 patch.object(bian_remote.time, "time", return_value=future):
                self.assertTrue((await self.state())["software"])
                proof = dict(provider="ag", proof=secrets.token_hex(32))
                info = await self.act(dict(op="access", **proof))
                self.assertEqual(info["until"], 0)
                bian_remote.change(self.cfg, "ag", info["request"], approve=True, verified=True, minutes=15)
                approved = await self.act(dict(op="access", **proof))
                self.assertEqual(approved["until"], int(future) + 900)
                reply = await self.act(await self.event("chat", thread=self.thread, remote="once", text="整理书桌建议", **proof))
                self.assertEqual(reply["via"], "gemini")
            # 16 minutes later: AG page approval expired (403), permanent software code still valid.
            after_page = future + 960
            with patch.object(bian_owner.time, "time", return_value=after_page), \
                 patch.object(bian_remote.time, "time", return_value=after_page):
                self.assertTrue((await self.state())["software"])
                self.assertEqual(
                    (await self.raw(await self.event("chat", thread=self.thread, remote="once", text="再来一个建议", **proof))).status,
                    403,
                )

        # 6. Revoke permanent code: immediately 401, remote_pages cleared, cannot revive.
        rev = self.run_owner_cli("revoke", str(self.cfg_path), "--software")
        self.assertEqual(rev.returncode, 0, rev.stderr)
        self.assertEqual((await self.raw(dict(op="state"))).status, 401)
        with closing(sqlite3.connect(self.db_path)) as db:
            self.assertEqual(db.execute("SELECT * FROM owner").fetchall(), [])
            self.assertEqual(db.execute("SELECT * FROM permanent_owner").fetchall(), [])
            self.assertEqual(db.execute("SELECT * FROM remote_pages").fetchall(), [])

        # 7. Intentional rotation after revoke succeeds; revoked code stays 401.
        out_rot = self.root / "rotated.txt"
        rot = self.run_owner_cli("permanent", str(self.cfg_path), "--software", "--output", str(out_rot))
        self.assertEqual(rot.returncode, 0, rot.stderr)
        rot_code = out_rot.read_text().strip()
        self.assertNotEqual(rot_code, new_code)
        self.assertEqual((await self.raw(dict(op="state"))).status, 401)
        self.set_token(rot_code)
        self.assertTrue((await self.state())["software"])

    async def test_corrupt_or_missing_fields_never_become_permanent_and_rollback_fails_closed(self):
        # Issue a permanent code first so permanent_owner table exists.
        out_perm = self.root / "perm.txt"
        bian_owner.provision(self.cfg, output=out_perm, software=True, permanent=True)
        code = out_perm.read_text().strip()
        self.set_token(code)
        self.assertTrue((await self.state())["software"])

        # Case A: Simulate rollback to 5ce08feb (old check: time.time() < row[2]) on permanent row.
        with closing(sqlite3.connect(self.db_path)) as db:
            row = db.execute("SELECT binding,token,until FROM owner WHERE id=?", (bian_owner.SOFTWARE,)).fetchone()
        self.assertIsNone(row[2])
        with self.assertRaises(TypeError):
            _ = time.time() < row[2]
        with self.assertRaises(TypeError):
            _ = row[2] <= time.time()

        # Case B: Missing permanent_owner row with owner.until = NULL -> 401.
        with closing(sqlite3.connect(self.db_path)) as db, db:
            db.execute("DELETE FROM permanent_owner")
        self.assertEqual((await self.raw(dict(op="state"))).status, 401)

        # Case C: Missing permanent_owner table with owner.until = NULL -> 401.
        with closing(sqlite3.connect(self.db_path)) as db, db:
            db.execute("DROP TABLE permanent_owner")
        self.assertEqual((await self.raw(dict(op="state"))).status, 401)

        # Case D: Mismatched token/binding in permanent_owner -> 401.
        with closing(sqlite3.connect(self.db_path)) as db, db:
            db.execute("CREATE TABLE permanent_owner (id TEXT PRIMARY KEY, binding TEXT NOT NULL, token TEXT NOT NULL)")
            db.execute("INSERT INTO permanent_owner VALUES(?,?,?)", (bian_owner.SOFTWARE, row[0], "0" * 64))
        self.assertEqual((await self.raw(dict(op="state"))).status, 401)

        # Case E: Malformed string/zero/expired until values -> 401 even if permanent_owner matches.
        with closing(sqlite3.connect(self.db_path)) as db, db:
            db.execute("UPDATE permanent_owner SET token=? WHERE id=?", (row[1], bian_owner.SOFTWARE))
            for bad_until in ("forever", "", 0, int(time.time()) - 10):
                db.execute("UPDATE owner SET until=? WHERE id=?", (bad_until, bian_owner.SOFTWARE))
                db.commit()
                self.assertEqual((await self.raw(dict(op="state"))).status, 401)

        # Case F: Device owner (non-software) can NEVER become permanent even with forged DB rows.
        dev_db = self.root / "dev.sqlite"
        dev_cfg = dict(
            role="gateway",
            software_only=False,
            software_owner=False,
            owner_origin=fixture.ORIGIN,
            owner_database=str(dev_db),
            journal=str(self.root / "dev_usage"),
        )
        with patch.dict(os.environ, BIAN_DEVICE_ID="aa:bb:cc:dd:ee:ff", BIAN_CLIENT_ID="c1", BIAN_ROVER_TOKEN="r" * 32):
            with self.assertRaises(ValueError):
                bian_owner.provision(dev_cfg, "aa:bb:cc:dd:ee:ff", "c1", self.root / "dev.txt", permanent=True)
            ident = identity.key("aa:bb:cc:dd:ee:ff", "c1")
            fp = identity.digest("r" * 32)
            bind = bian_owner.scope(ident, fp)
            tok = identity.digest(secrets.token_urlsafe(32))
            with closing(sqlite3.connect(dev_db)) as db, db:
                db.execute("CREATE TABLE owner (id TEXT PRIMARY KEY, binding TEXT, token TEXT, until INTEGER)")
                db.execute("CREATE TABLE permanent_owner (id TEXT PRIMARY KEY, binding TEXT NOT NULL, token TEXT NOT NULL)")
                db.execute("INSERT INTO owner VALUES(?,?,?,NULL)", (ident, bind, tok))
                db.execute("INSERT INTO permanent_owner VALUES(?,?,?)", (ident, bind, tok))
                self.assertIsNone(bian_owner.valid_owner(db, ident, bind, time.time()))

    async def test_scope_and_option_guards_and_timed_defaults_unchanged(self):
        # Reject invalid option combinations for permanent.
        for kw in (
            dict(software=False, output=self.root / "a.txt", permanent=True),
            dict(software=True, output=None, permanent=True),
            dict(software=True, output=self.root / "b.txt", permanent=True, hours=24),
            dict(software=True, output=self.root / "c.txt", permanent=True, personal=True),
            dict(software=True, output=self.root / "d.txt", permanent=True, online=True),
        ):
            with self.assertRaises(ValueError):
                bian_owner.provision(self.cfg, **kw)

        # transition_ag requires existing owner_database file for permanent.
        missing_cfg = dict(self.cfg, owner_database=str(self.root / "nonexistent.sqlite"))
        with self.assertRaises(ValueError):
            bian_owner.provision(missing_cfg, output=self.root / "e.txt", software=True, permanent=True)

        # Existing output file fails atomically (O_EXCL) and rolls back DB changes.
        existing_out = self.root / "exists.txt"
        existing_out.write_text("keep")
        with closing(sqlite3.connect(self.db_path)) as db:
            before = db.execute("SELECT * FROM owner").fetchall()
        with self.assertRaises(FileExistsError):
            bian_owner.provision(self.cfg, output=existing_out, software=True, permanent=True)
        with closing(sqlite3.connect(self.db_path)) as db:
            self.assertEqual(db.execute("SELECT * FROM owner").fetchall(), before)

        # Model-free / regular timed grant rules remain unchanged (default 24h, max 168h).
        mf_db = self.root / "mf.sqlite"
        mf_cfg = dict(
            role="gateway",
            software_only=True,
            software_owner=True,
            owner_origin=fixture.ORIGIN,
            owner_database=str(mf_db),
            gateway_inference="off",
        )
        for bad_hours in (0, -1, 169, 1000):
            with self.assertRaises(ValueError):
                bian_owner.provision(mf_cfg, output=self.root / f"bad{bad_hours}.txt", software=True, hours=bad_hours)
        timed_out = self.root / "timed.txt"
        t0 = int(time.time())
        bian_owner.provision(mf_cfg, output=timed_out, software=True)
        with closing(sqlite3.connect(mf_db)) as db:
            row = db.execute("SELECT until FROM owner WHERE id=?", (bian_owner.SOFTWARE,)).fetchone()
        self.assertTrue(t0 + 24 * 3600 - 5 <= row[0] <= t0 + 24 * 3600 + 5)

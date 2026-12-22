"""Check clean payloads and startup failures without a model or daemon."""

import ast
import shutil
import json
import os
import sys
import tempfile
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "server")]
import bian_kit
import check_bian_runtime
from bian_runtime import check


class Matrix(unittest.TestCase):
    def test_worker_probe_keeps_first_stage_and_cleanup_without_exception_text(self):
        import asyncio
        import contextlib
        import io
        import worker_probe as probe
        errors = io.StringIO()
        with contextlib.redirect_stderr(errors), patch.object(
                probe, "usage", side_effect=OSError("sensitive example")):
            with self.assertRaises(OSError):
                asyncio.run(probe.faults())
        self.assertNotIn("sensitive",errors.getvalue())
        failure = json.loads(errors.getvalue())
        self.assertEqual((failure["mode"],failure["stage"]), ("hang","initial_usage"))
        self.assertEqual(failure["before"]["state"],"ready")
        self.assertEqual(failure["cleanup"]["state"],"closed")
        self.assertEqual(failure["cleanup"]["starts"],1)
        self.assertEqual(failure["cleanup"]["reaped"],1)

    def test_probe_can_measure_idle_child_before_its_deliberate_exit(self):
        import asyncio
        import contextlib
        import io
        import time
        import worker_probe as probe
        sample = probe.usage
        def delayed(children):
            time.sleep(.12)  # longer than the fixture's original 60 ms head start
            return sample(children)
        output = io.StringIO()
        with patch.object(probe,"MODES",("idle_exit",)), patch.object(probe,"usage",delayed), \
                contextlib.redirect_stdout(output):
            asyncio.run(probe.faults())
        row = json.loads(output.getvalue())
        self.assertEqual((row["last_error"],row["requests"]),("exit",1))
        self.assertEqual((row["starts"],row["reaped"]),(2,2))

    def test_first_failure_overrides_counts_and_exit(self):
        import kit_matrix as m
        rows = [dict(mode=name, n=11, peers=11, starts=n, reaped=n, peer_starts=1,
                     peer_reaped=1, rejected=176 if name in ("abort", "hang") else 0,
                     peer_ready_ms=5) for name in m.MODES for n in [33 if name=="fail" else 22]]
        self.assertTrue(m.probe_summary(rows, None, 0, False)["ok"])
        self.assertFalse(m.probe_summary(rows, None, 1, False)["ok"])
        self.assertFalse(m.probe_summary(rows, {"stage":"competition"}, 0, False)["ok"])
        self.assertFalse(m.probe_summary(rows[:-1], None, 0, False)["ok"])
        rows[2]["peer_reaped"] = 0
        self.assertFalse(m.probe_summary(rows, None, 0, False)["ok"])

    def test_expected_injection_requires_specific_stage_and_full_cleanup(self):
        from kit_matrix import probe_summary
        row = dict(stage="peer_startup", peer=dict(state="disabled"),
                   peer_cleanup=dict(starts=3, reaped=3, state="closed"))
        self.assertTrue(probe_summary([], row, 1, True)["ok"])
        for bad in (dict(row, stage="target"), dict(row, target={}), dict(row, peer_cleanup={}), None):
            self.assertFalse(probe_summary([], bad, 1, True)["ok"])

    def test_occupied_port_cannot_pass_reclamation(self):
        import socket
        from kit_matrix import released
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            sock.listen(1)
            port = sock.getsockname()[1]
            self.assertFalse(released(port))
        self.assertTrue(released(port))


class Bundle(unittest.TestCase):
    def test_missing_module_not_satisfied_by_parent_or_user_site(self):
        with tempfile.TemporaryDirectory() as temp:
            clean = Path(temp) / "clean"
            server = clean / "server"
            server.mkdir(parents=True)
            for name in [
                "addressee_detector",
                *("bian_" + n for n in bian_kit.MODULES),
            ]:
                shutil.copyfile(
                    ROOT / "server" / (name + ".py"), server / (name + ".py")
                )
            with patch.object(check_bian_runtime, "ROOT", clean):
                self.assertEqual(check_bian_runtime.check(), 0)
                (server / "bian_identity.py").rename(clean.parent / "bian_identity.py")
                with self.assertRaises(FileNotFoundError):
                    check_bian_runtime.check()

    def test_legacy_scripts_guard_before_imports(self):
        # Inspect the guard without importing any old service, utility or launcher.
        for entry in (
            "server/main.py",
            "server/bian_server_daemon.py",
            "server/bian_server_switch.py",
            "server/pc_control_agent.py",
            "bian-app/bian_desktop.py",
            "bian-app/bian_jarvis_launcher.py",
            "scripts/ota_upgrade_rover.py",
        ):
            tree = ast.parse((ROOT / entry).read_bytes())
            guard = next(node for node in tree.body if not isinstance(node, ast.Expr))
            self.assertIsInstance(guard, ast.If)
            self.assertIn("BIAN_LEGACY_OPT_IN", ast.unparse(guard))
            self.assertTrue(
                any(isinstance(node, ast.Raise) for node in ast.walk(guard))
            )

    def test_tamper_and_extra(self):
        with tempfile.TemporaryDirectory() as temp:
            d = Path(temp)
            payload = d / "app"
            payload.write_bytes(b"abc")
            manifest = d / "manifest.json"
            manifest.write_text(json.dumps(dict(files=bian_kit.index(d))))
            checksum = bian_kit.digest(manifest)
            bian_kit.verify(d, checksum)
            payload.write_bytes(b"def")
            with self.assertRaises(ValueError):
                bian_kit.verify(d, checksum)
            payload.write_bytes(b"abc")
            (d / "unexpected").touch()
            with self.assertRaises(ValueError):
                bian_kit.verify(d, checksum)
            with self.assertRaises(ValueError):
                bian_kit.check_nuget(d)
            with self.assertRaises(ValueError):
                bian_kit.verify(d, "bogus")

    def test_same_manifest_must_bind_the_approved_asset_digest(self):
        with tempfile.TemporaryDirectory() as temp:
            kit = Path(temp)
            path = kit / "assets" / "opus"
            path.parent.mkdir()
            path.write_bytes(b"approved")
            approved = {"opus": {"sha256": bian_kit.digest(path)}}
            record = kit / "manifest.json"
            for data, assets in ((b"approved", approved), (b"different", approved), (b"extra", {})):
                path.write_bytes(data)
                record.write_text(json.dumps(dict(files=bian_kit.index(kit), assets=assets)))
                if data == b"approved":
                    bian_kit.verify(kit, bian_kit.digest(record))
                else:
                    with self.subTest(data=data), self.assertRaisesRegex(ValueError, "asset"):
                        bian_kit.verify(kit, bian_kit.digest(record))

    def test_offline_rejects_nested_wheel_directory_before_copy(self):
        from types import SimpleNamespace
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            wheels = root / "wheelhouse"
            (wheels / "unrelated").mkdir(parents=True)
            (wheels / "unrelated" / "note").write_text("not a wheel")
            args = SimpleNamespace(folder=root/"kit",offline=True,wheels=wheels,nuget=None,
                                   role="gateway",assets=None,full=False,target="host")
            with patch.object(bian_kit.shutil, "copytree", side_effect=AssertionError("unexpected recursion")):
                with self.assertRaisesRegex(ValueError, "unlocked wheel"):
                    bian_kit.build(args)
            self.assertFalse(args.folder.exists())

    def test_optional_speech_rejects_partial_or_unknown_dependencies(self):
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder) / "wheels"
            source.mkdir()
            for item, error in ((None, "incomplete"), ("unknown.whl", "unlocked")):
                if item:
                    (source / item).write_bytes(b"not a locked wheel")
                with self.assertRaisesRegex(ValueError, error):
                    bian_kit.stage_speech(source, Path(folder), "linux")
                self.assertFalse((Path(folder) / "speech-wheels").exists())

    def test_offline_has_no_implicit_download_and_checks_embedded_platform(self):
        from types import SimpleNamespace
        from unittest.mock import Mock
        with patch.object(bian_kit, "wheels", side_effect=AssertionError("implicit download")):
            with self.assertRaisesRegex(ValueError,"offline"):
                bian_kit.build(SimpleNamespace(offline=True,wheels=None))
        archive = Mock()
        archive.namelist.return_value = ["synthetic.dist-info/WHEEL"]
        archive.read.return_value = b"Tag: cp312-cp312-win_amd64\n"
        bian_kit.wheel_tags(archive,"synthetic-1-cp312-cp312-win_amd64.whl")
        for wrong in ("cp312-cp312-manylinux_2_28_x86_64","cp310-cp310-win_amd64","py3-none-any"):
            with self.assertRaisesRegex(ValueError,"tags"):
                bian_kit.wheel_tags(archive,"synthetic-1-"+wrong+".whl")

    def test_wrong_install_target_fails_before_writing(self):
        from types import SimpleNamespace
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "install"
            args = SimpleNamespace(folder=Path(folder), digest="unused", destination=path)
            with patch.object(bian_kit, "verify", return_value={"target": "linux"}), \
                 patch.object(bian_kit.platform, "system", return_value="Windows"):
                with self.assertRaisesRegex(ValueError, "target"):
                    bian_kit.install(args)
            self.assertFalse(path.exists())

    def test_prepare_failure_releases_only_its_new_version_directory(self):
        from types import SimpleNamespace
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            args = SimpleNamespace(folder=root/"kit", offline=True, wheels=root,
                                   role="gateway", assets=None, full=True)
            with self.assertRaisesRegex(ValueError, "missing approved"):
                bian_kit.build(args)
            self.assertFalse(args.folder.exists())
            args.folder.mkdir()
            keep = args.folder/"keep"
            keep.write_text("unrelated")
            with self.assertRaises(FileExistsError):
                bian_kit.build(args)
            self.assertEqual(keep.read_text(),"unrelated")

    def test_partial_environment_failure_allows_fresh_install_in_same_destination(self):
        from types import SimpleNamespace
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            media = root/"media"
            media.mkdir()
            record = media/"manifest.json"
            record.write_text(json.dumps(dict(target="host",role="hub",files={})))
            args = SimpleNamespace(folder=media,digest=bian_kit.digest(record),destination=root/"staged")

            def interrupted(path, **kwargs):
                path.mkdir()
                (path/"partial").write_bytes(b"partial")
                raise OSError("interrupted")

            with patch.object(bian_kit.venv,"create",side_effect=interrupted):
                with self.assertRaisesRegex(OSError,"interrupted"):
                    bian_kit.install(args)
            self.assertFalse(args.destination.exists())
            with patch.object(bian_kit.venv,"create"), patch.object(bian_kit.subprocess,"run"):
                bian_kit.install(args)
                with self.assertRaisesRegex(ValueError,"new external"):
                    bian_kit.install(args)
            self.assertTrue((args.destination/"data").is_dir())
            self.assertEqual(bian_kit.digest(record),args.digest)

    def test_replaced_directory_is_not_removed_or_mistaken_for_the_first_fault(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)/"kit"
            with self.assertRaisesRegex(RuntimeError,"first") as raised:
                with bian_kit.new_version(out):
                    out.rename(out.with_name("original"))
                    out.mkdir()
                    (out/"keep").write_text("safe")
                    raise RuntimeError("first")
            self.assertIn("cleanup skipped",raised.exception.__notes__[0])
            self.assertEqual((out/"keep").read_text(),"safe")

    def test_config_fail_closed(self):
        with (
            tempfile.TemporaryDirectory() as folder,
            patch.dict(
                os.environ, {"BIAN_DESKTOP_TOKEN": uuid.uuid4().hex}, clear=True
            ),
        ):
            base = dict(role="hub", database=str(Path(folder) / "state"))
            check(base)
            self.assertFalse(Path(base["database"]).exists())
            for fields in [
                dict(move=True),
                dict(hub_port=0),
                dict(require_voice=True),
                dict(llm={"url": "https://cloud.invalid", "model": "test"}),
                dict(asr={"binary": "not-installed", "model": "missing"}),
                dict(bridge_url="wss://hub.invalid/bian/hub"),
            ]:
                with self.assertRaises(ValueError):
                    check(dict(base, **fields))

    def test_optional_stock_and_role_mismatch(self):
        core = dict.fromkeys(("python", "opus", "asr", "tts", "voice"))
        bian_kit.check_assets("gateway", core, full=True)
        for key in ("llm", "inference"):
            with self.assertRaisesRegex(ValueError, "missing approved"):
                bian_kit.check_assets("gateway", core | {key: {}}, full=True)
        with self.assertRaisesRegex(ValueError, "missing approved"):
            bian_kit.check_assets("hub", {}, inference=True)
        for cfg in (dict(role="gateway", planner={}), dict(role="gateway", agent=True),
                    dict(role="hub", hindsight="http://127.0.0.1:8888"),
                    dict(role="hub", bridge=True), dict(role="hub", agent="false")):
            with self.assertRaises(ValueError):
                check(cfg)

class StorageCheck(unittest.TestCase):
    def test_corruption_collision_and_offline_recovery(self):
        import sqlite3
        from contextlib import closing
        with tempfile.TemporaryDirectory() as d, patch.dict(os.environ,BIAN_DESKTOP_TOKEN=uuid.uuid4().hex):
            db = Path(d)/"state"
            cfg = dict(role="hub",database=str(db))
            for invalid in (dict(database=d),dict(journal=str(db)),dict(journal=str(db)+"-wal"),
                            dict(budget_database=str(db),cloud_calls_per_day=1)):
                with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                    check(cfg | invalid)
            db.write_bytes(b"broken database")
            with self.assertRaises(ValueError):
                check(cfg)
            self.assertEqual(db.read_bytes(),b"broken database")
            db.unlink()
            with closing(sqlite3.connect(db)) as conn:
                conn.execute("CREATE TABLE tmp(value)")
            check(cfg)
            alt = db.with_name("log")
            os.link(db,alt)
            with self.assertRaises(ValueError):
                check(dict(cfg,journal=str(alt)))

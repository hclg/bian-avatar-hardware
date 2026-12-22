"""Synthetic archives only. Never load a library or execute a binary."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "server"), str(ROOT / "scripts")]
import bian_assets as stock
import bian_kit

ELF = b"\x7fELF\x02\x01" + bytes(12) + b"\x3e\x00fixture"


class Assets(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.assets = self.base / "assets"
        self.assets.mkdir()
        self.dest = self.base / "out"
        (self.assets / "opus").write_bytes(ELF)
        for name, prefix in (("asr", "vosk/"), ("voice", stock.CN), ("tts", ("bin/", "share/"))):
            with zipfile.ZipFile(self.assets / name, "w") as archive:
                for path in stock.REQUIRED:
                    if path.startswith(prefix):
                        archive.writestr(path, ELF)
        for var, name in (("WHEEL","asr"), ("MODEL","voice")):
            p = patch.object(stock, var, stock.sha(self.assets / name))
            p.start()
            self.addCleanup(p.stop)

    def test_preflight_rechecks_tree_and_recovery(self):
        config = dict(role="gateway", voice_stock=str(self.dest),
                      voice_digest=stock.stage(self.assets, self.dest))
        active = dict(config)
        stock.configure(active)
        self.assertTrue(active["require_voice"])
        self.assertEqual(active["tts"]["engine"], "espeak-ng")
        path = self.dest / stock.DATA / "cmn_dict"
        path.unlink()
        with self.assertRaises(ValueError):
            stock.configure(dict(config))
        path.write_bytes(b"changed")
        with self.assertRaises(ValueError):
            stock.configure(dict(config))
        path.write_bytes(ELF)
        stock.configure(dict(config))
        with self.assertRaises(ValueError):
            stock.configure(dict(config, asr={"engine": "other"}))

    def test_wrong_arch_missing_model_no_partial_install(self):
        (self.assets / "opus").write_bytes(b"wrong")
        with self.assertRaises(ValueError):
            stock.stage(self.assets, self.dest)
        self.assertFalse(self.dest.exists())
        (self.assets / "opus").write_bytes(ELF)
        with self.assertRaises(FileNotFoundError):
            stock.stage(self.assets, self.dest, True)
        (self.assets / "voice").write_bytes(b"changed")
        with self.assertRaises(ValueError):
            stock.stage(self.assets, self.dest)
        self.assertFalse(self.dest.exists())

    def test_reject_zip_traversal_and_inventory_escape(self):
        with zipfile.ZipFile(self.assets / "tts", "a") as archive:
            archive.writestr(stock.DATA + "/../../../bad", b"x")
        with self.assertRaises(ValueError):
            stock.stage(self.assets, self.dest)
        spec = self.assets / "inventory"
        (self.base / "outside").write_bytes(ELF)
        spec.write_text(json.dumps([dict(name="other", file="../outside", version="1",
            source="https://example.invalid/pkg", license="test", approved=True,
            sha256=stock.sha(self.base / "outside"))]))
        with self.assertRaises(ValueError):
            bian_kit.copy_approved(spec, self.dest)
        self.assertFalse(self.dest.exists())

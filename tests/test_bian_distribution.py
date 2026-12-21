"""Check clean payloads and startup failures without a model or daemon."""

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
from bian_runtime import check


class Bundle(unittest.TestCase):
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

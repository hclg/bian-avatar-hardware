"""Synthetic manifests and wiring only. The full runs use compare_rover and rover_stock."""
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import compare_rover as rebuild
import check_rover_fixture as fixture


class Rebuild(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def image(self, folder):
        folder.mkdir()
        record = dict.fromkeys(rebuild.FIELDS, "fixture")
        for name in rebuild.IMAGES:
            (folder / name).write_bytes(name.encode())
        record.update(sdk=rebuild.SDK, target="esp32s3", simulation=False, reproducible=True,
                      files={name: rebuild.sha(folder / name) for name in rebuild.IMAGES})
        (folder / "unsigned.json").write_text(json.dumps(record))
        return folder

    def test_config_or_elf_drift_is_a_failure(self):
        a, b = self.image(self.root / "a"), self.image(self.root / "b")
        original = rebuild.compare(a, b)
        for key in ("config", "elf", "source", "version", "boot_elf", "components"):
            (b / "unsigned.json").write_text(json.dumps(dict(original, **{key: "different"})))
            with self.assertRaisesRegex(ValueError, key):
                rebuild.compare(a, b)

    def test_missing_or_damaged_binary(self):
        a = self.image(self.root / "a")
        (a / "bian.bin").write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "bian.bin"):
            rebuild.inspect(a)
        (a / "bian.bin").unlink()
        with self.assertRaisesRegex(ValueError, "bian.bin"):
            rebuild.inspect(a)

    def test_empty_stock_and_separate_homes(self):
        with self.assertRaisesRegex(ValueError, "COMPONENTS"):
            rebuild.check_stock(None)
        a, b = (rebuild.isolated(self.root / name) for name in ("a", "b"))
        for key in ("HOME", "IDF_COMPONENT_CACHE_PATH", "TMPDIR", "XDG_CACHE_HOME"):
            self.assertNotEqual(a[key], b[key])
            self.assertFalse(list(Path(a[key]).iterdir()))
        self.assertNotIn("BIAN_ROVER_TOKEN", a)
        with self.assertRaises(FileExistsError):
            rebuild.isolated(self.root / "a")

    def test_static_fixture_rejects_unknown_reserved_and_conflicting_inputs(self):
        self.assertTrue(fixture.issues(fixture.TEMPLATE))
        sample = dict(fixture.TEMPLATE, **dict.fromkeys(fixture.CONFIRM, True),
                      **dict(zip(fixture.PINS, sorted(fixture.CANDIDATES))),
                      imu="MPU-6050", imu_address=104, upright_z=-1, tilt_limit_deg=10,
                      front_address=41, floor_address=42)
        self.assertFalse(fixture.issues(sample))
        for key, value in (("target", "esp32"), ("motion", True), ("balance", True),
                           ("simulation", True), ("ra", 1), ("rb", 8), ("cliff", 0),
                           ("la", None), ("floor_address", 41), ("front_address", 64),
                           ("upright_z", True), ("tilt_limit_deg", 0), ("sda", True),
                           ("power_isolated", False), ("extra", "redacted")):
            with self.subTest(key=key):
                self.assertTrue(fixture.issues(dict(sample, **{key: value})))

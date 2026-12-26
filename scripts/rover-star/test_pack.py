"""Offline structural tests. No device, private packet or local archive needed."""
import json
from pathlib import Path
import runpy
import struct
import unittest

PK = runpy.run_path(str(Path(__file__).with_name("pack.py")))


def gif(frames=6):
    head = b"GIF89a" + struct.pack("<HHBBB", 180, 180, 128, 0, 0) + bytes(6)
    loop = b"\x21\xff\x0bNETSCAPE2.0\x03\x01\0\0\0"
    control = b"\x21\xf9\x04\x09\x0a\0\0\0"
    desc = b"," + struct.pack("<HHHHB", 0, 0, 180, 180, 0)
    # Minimal sub-blocks for the container parser. Decoder tests use actual exported frames.
    return head + loop + (control + desc + b"\x02\x02\x44\x01\0") * frames + b";"


def synthetic_bundle(swap=False):
    links = [{"name": n, "file": n + ".gif"} for n in PK["FACES"]]
    if swap:
        links[0]["file"], links[1]["file"] = links[1]["file"], links[0]["file"]
    index = dict(version=1, emoji_collection=links, srmodels="model", text_font="font")
    files = {"index.json": json.dumps(index).encode(), "model": b"test", "font": b"test"}
    files.update({item["file"]: gif() for item in links})
    table, body = bytearray(), bytearray()
    for key, data in files.items():
        table.extend(PK["ENTRY"].pack(key.encode(), len(data), len(body), 180, 180))
        body.extend(b"ZZ" + data)
    data = table + body
    return PK["HEADER"].pack(len(files), sum(data) & 65535, len(data)) + data


class OfflinePack(unittest.TestCase):
    def test_loop_and_frame_count(self):
        for count in (6, 11, 13, 16):
            self.assertEqual(PK["frame_count"](gif(count)), count)

    def test_invalid_gif(self):
        good = gif()
        for bad in (gif(5), gif(17), good[:-4], good + b"x",
                    good.replace(b"NETSCAPE", b"NOREPEAT"),
                    good.replace(b"\xf9\x04\x09", b"\xf9\x04\x01")):
            with self.assertRaises(ValueError):
                PK["frame_count"](bad)

    def test_index_and_transposition(self):
        self.assertEqual(len(PK["split"](synthetic_bundle())), 30)
        with self.assertRaisesRegex(ValueError, "mismatched"):
            PK["split"](synthetic_bundle(swap=True))

    def test_reject_unknown_source(self):
        with self.assertRaisesRegex(ValueError, "partition"):
            PK["build"](b"", b"", None)
        with self.assertRaisesRegex(ValueError, "unrecognized"):
            PK["base_files"](synthetic_bundle())

    def test_truncation_or_corruption(self):
        raw = synthetic_bundle()
        for bad in (raw[:-1], raw + b"\0", raw[:100] + bytes([raw[100] ^ 1]) + raw[101:]):
            with self.assertRaises(ValueError):
                PK["split"](bad)


class DisplayLayoutTests(unittest.TestCase):
    def setUp(self):
        self.layout = runpy.run_path(str(Path(__file__).with_name("layout.py")))

    def image(self, *, overlap=False, duplicate=False):
        labels = self.layout["NAMES"]
        index = dict(version=1, emoji_collection=[
            {"name": n, "file": n + ".gif"} for n in labels])
        files = {"index.json": json.dumps(index).encode(), "model": b"a", "font": b"b"}
        files.update({n + ".gif": gif(1 if n in self.layout["MOUTHS"] else 6) for n in labels})
        count = len(files)
        table = bytearray()
        payload = bytearray(4096 - PK["HEADER"].size - count * PK["ENTRY"].size)
        first = len(payload)
        for name, value in files.items():
            off = first if overlap and name == "model" else len(payload)
            key = "model" if duplicate and name == "font" else name
            table.extend(PK["ENTRY"].pack(key.encode(), len(value), off, 180, 180))
            payload.extend(b"ZZ" + value)
            if name == "index.json":
                payload.extend(b"\xff" * 128)
        body = table + payload
        return (PK["HEADER"].pack(count, sum(body) & 65535, len(body)) + body).ljust(PK["LIMIT"], b"\xff")

    def test_explicit_still_only(self):
        self.assertEqual(PK["frame_count"](gif(1), still=True), 1)
        for data, flag in ((gif(1), False), (gif(8), True)):
            with self.assertRaises(ValueError):
                PK["frame_count"](data, still=flag)

    def test_offset_layout(self):
        files = self.layout["read_active"](self.image())
        self.assertEqual(len(files), 33)
        self.assertEqual(files["mouth_round.gif"][0], gif(1))

    def test_overlap_or_duplicate_rejected(self):
        for option in ("overlap", "duplicate"):
            with self.assertRaises(ValueError):
                self.layout["read_active"](self.image(**{option: True}))

    def test_require_complete_recovery_image(self):
        with self.assertRaisesRegex(ValueError, "recovery image"):
            self.layout["plan"](b"short", b"", None)


if __name__ == "__main__":
    unittest.main()

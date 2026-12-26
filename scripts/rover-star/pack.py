"""Repack the archived V3 display bundle offline. No network, flash or OTA code."""
import argparse
import hashlib
import json
from pathlib import Path
import struct

HEADER = struct.Struct("<III")
ENTRY = struct.Struct("<32sIIHH")
LIMIT = 0x800000
BASE_SHA256 = "e147c957208070b7f91bc16a500425b384de33047d55ec42a68280815a13d55a"
TABLE_SHA256 = "4811619cacae08ef2e0e71b7220c6033a346ca5da7ca179082408c963ef530b5"
FACES = {name + ".gif" for name in (
    "neutral", "relaxed", "sleepy", "happy", "laughing", "winking", "loving",
    "embarrassed", "thinking", "surprised", "crying", "angry")}


def require(ok, label):
    if not ok:
        raise ValueError(label)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def split(blob):
    require(HEADER.size < len(blob) <= LIMIT, "bundle size")
    count, checksum, length = HEADER.unpack_from(blob)
    payload = blob[HEADER.size:]
    require(count == 15 and len(payload) == length and (sum(payload) & 65535) == checksum,
            "header or checksum")
    body = payload[count * ENTRY.size:]
    offset = 0
    files = {}
    for i in range(count):
        label, size, pos, width, height = ENTRY.unpack_from(payload, ENTRY.size * i)
        name = label.rstrip(b"\0").decode("ascii")
        end = pos + 2 + size
        require(name not in files and pos == offset and size and end <= len(body)
                and body[pos:pos + 2] == b"ZZ", "file bounds or marker")
        files[name] = (body[pos + 2:end], width, height)
        offset = end
    require(offset == len(body), "trailing data")
    index = json.loads(files["index.json"][0])
    require(index["version"] == 1 and set(files) == FACES | {
        "index.json", index["srmodels"], index["text_font"]}, "unexpected resources")
    links = index["emoji_collection"]
    require({item["file"] for item in links} == FACES
            and len(links) == len({item["name"] for item in links}) == 21, "emotion links")
    return files


def build(archive, partition_table, gifs):
    require(digest(partition_table) == TABLE_SHA256, "unrecognized partition table")
    require(digest(archive) == BASE_SHA256, "unrecognized archived resource pack")
    before = split(archive)
    table, body = bytearray(), bytearray()
    for name, (data, width, height) in before.items():
        if name in FACES:
            data = (gifs / name).read_bytes()
            require((width, height) == (180, 180)
                    and data.startswith(b"GIF89a" + struct.pack("<HH", width, height))
                    and data[10] & 128 and data.endswith(b";")
                    and b"NETSCAPE2.0" in data and data != before[name][0], "invalid asset " + name)
        table.extend(ENTRY.pack(name.encode("ascii"), len(data), len(body), width, height))
        body.extend(b"ZZ" + data)
    payload = table + body
    out = HEADER.pack(len(before), sum(payload) & 65535, len(payload)) + payload
    after = split(out)
    require(list(after) == list(before), "resource ordering")
    for name, item in after.items():
        if name in FACES:
            require(item[0] == (gifs / name).read_bytes(), "GIF round trip")
        else:
            require(item == before[name], "changed non-visual resource")
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("archive", "partition_table", "gifs", "output"):
        parser.add_argument(key, type=Path)
    args = parser.parse_args()
    require(args.output.suffix == ".hold", "use a fresh .hold path for this offline candidate")
    blob = build(args.archive.read_bytes(), args.partition_table.read_bytes(), args.gifs)
    with args.output.open("xb") as f:
        f.write(blob)
    require(args.output.read_bytes() == blob, "write verification")
    print(f"HOLD | {len(blob)} / {LIMIT} bytes | SHA256 {digest(blob)}")
    print("12 animations, 21 mappings. Speech models, font and index match the local archive.")


if __name__ == "__main__":
    main()

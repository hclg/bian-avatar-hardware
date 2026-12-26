"""Offline layout for the existing V3 LVGL offset table. No serial or network I/O.

Retain the active model in place, prepare new visual files in a verified blank
tail and change only the first sector to select them. The first sector is not
atomic. Restoring it must always remain possible via a separate USB path.
"""
import json
from pathlib import Path
from runpy import run_path

pack = run_path(str(Path(__file__).with_name("pack.py")))
HEADER, ENTRY = pack["HEADER"], pack["ENTRY"]
require, digest = pack["require"], pack["digest"]
SECTOR = 4096
START = 0x490000
MOUTHS = ("mouth_rest", "mouth_round", "mouth_wide")
NAMES = pack["FACES"] + MOUTHS


def read_active(image):
    """Read offset-based entries exactly as the V3 LVGL reader does."""
    require(len(image) == pack["LIMIT"], "expected complete assets partition")
    count, checksum, size = HEADER.unpack_from(image)
    limit = HEADER.size + size
    base = HEADER.size + count * ENTRY.size
    require(count == len(NAMES) + 3 and base <= SECTOR < limit <= len(image), "size or entry count")
    require(sum(image[HEADER.size:limit]) & 65535 == checksum, "checksum")
    files, regions = {}, []
    for i in range(count):
        key, n, offset, w, h = ENTRY.unpack_from(image, HEADER.size + i * ENTRY.size)
        key = key.rstrip(b"\0").decode("ascii")
        at = base + offset
        end = at + 2 + n
        require(key not in files and SECTOR <= at < end <= limit and n > 0, "bounds or duplicate")
        require(image[at:at+2] == b"ZZ", "bad marker")
        regions.append((at, end))
        files[key] = (image[at+2:end], w, h)
    regions.sort()
    require(all(a[1] <= b[0] for a, b in zip(regions, regions[1:])), "overlap")
    require(regions[-1][1] == limit and "index.json" in files, "incomplete region")
    index = json.loads(files["index.json"][0])
    links = index["emoji_collection"]
    require(len(links) == len(NAMES) and {link["name"] for link in links} == set(NAMES), "labels")
    for link in links:
        name = link["name"]
        require(link == {"name": name, "file": name + ".gif"} and link["file"] in files, "mapping")
        data, w, h = files[link["file"]]
        require((w, h) == (180, 180), "dimensions")
        pack["frame_count"](data, still=name in MOUTHS)
    return files


def plan(original, table, gif_dir):
    """Return (selector sector, staged tail). Never export the unused flash gap."""
    require(len(original) == pack["LIMIT"], "need full recovery image")
    before = pack["base_files"](original)
    require(HEADER.size + HEADER.unpack_from(original)[2] < START, "active data in staging area")
    require(original[START:] == b"\xff" * (len(original)-START), "staging area not blank")
    files = pack["split"](pack["build"](original, table, gif_dir))
    index = json.loads(files["index.json"][0])
    for name in MOUTHS:
        data = (gif_dir / (name + ".gif")).read_bytes()
        pack["frame_count"](data, still=True)
        files[name + ".gif"] = (data, 180, 180)
        index["emoji_collection"].append({"name": name, "file": name + ".gif"})
    files["index.json"] = (json.dumps(index, ensure_ascii=False, indent=4).encode(), 0, 0)
    require(len({digest(files[name + ".gif"][0]) for name in NAMES}) == len(NAMES), "duplicate GIF")
    n = len(files)
    base = HEADER.size + ENTRY.size*n
    require(base <= SECTOR, "selector exceeds one sector")
    # V3 stores offsets relative to the end of its file table. Moving that
    # table must never relocate the model or make it refer to a different blob.
    model = index["srmodels"]
    i = list(before).index(model)
    old_at = HEADER.size + len(before)*ENTRY.size + ENTRY.unpack_from(original, HEADER.size+i*ENTRY.size)[2]
    require(old_at >= SECTOR and old_at + 2 + len(before[model][0]) <= START, "model overlaps writes")
    entries, staged = bytearray(), bytearray()
    for key, (data, w, h) in files.items():
        if key == model:
            at = old_at
        else:
            # Keep payload pointers aligned for the font and image decoders.
            staged.extend(b"\xff" * (-(len(staged)+2) % 4))
            at = START + len(staged)
            staged.extend(b"ZZ" + data)
        entries.extend(ENTRY.pack(key.encode("ascii"), len(data), at-base, w, h))

    size = START + len(staged) - HEADER.size
    checksum = (sum(entries) + sum(original[base:START]) + sum(staged)) & 65535
    first = HEADER.pack(n, checksum, size) + entries + original[base:SECTOR]
    staged.extend(b"\xff" * (-len(staged) % SECTOR))
    require(START + len(staged) <= len(original), "no staging space")
    prepared = original[:START] + staged + original[START+len(staged):]
    require(pack["base_files"](prepared) == before, "staging changed active content")
    final = first + prepared[SECTOR:]
    after = read_active(final)
    require(after == files, "layout mismatch")
    require(all(after[k] == before[k] for k in (model, index["text_font"])), "protected resource drift")
    require(original[:SECTOR] + final[SECTOR:] == prepared, "selector restoration failed")
    return first, bytes(staged)

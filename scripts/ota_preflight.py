"""Offline evidence only. No transport, upload, serial, USB, signing or release path."""
import argparse
import json
from pathlib import Path
import re
import struct

from build_rover import SLOT, SOURCE, fingerprint, sha
from check_rover_fixture import BOARD, unique
from compare_rover import compare

# Name, type, subtype, address, size from the pinned v2 16 MiB layout.
LAYOUT = [
    ("nvs",1,2,0x9000,0x4000), ("otadata",1,0,0xd000,0x2000),
    ("phy_init",1,1,0xf000,0x1000), ("ota_0",0,16,0x20000,SLOT),
    ("ota_1",0,17,0x410000,SLOT), ("assets",1,130,0x800000,0x800000),
]
CHECKS = ("driver_and_wiring_verified","independent_stop_verified","stable_slot_verified",
          "nvs_backup_verified","rollback_bootloader_verified","identity_and_tls_verified",
          "production_key_verified","recovery_rehearsed")
TEMPLATE = dict.fromkeys((*BOARD,"current_version","current_slot","partition_sha256",
                          "manual_driving_required",*CHECKS))


def partitions(binary):
    if len(binary)!=3072 or binary[192:194]!=b"\xeb\xeb" or binary[224:]!=b"\xff"*(3072-224):
        raise ValueError("unexpected partition count or format")
    for i,expected in enumerate(LAYOUT):
        magic,kind,subtype,start,size,label,flags=struct.unpack_from("<HBBII16sI",binary,i*32)
        if (magic!=0x50aa or flags or
                (label.rstrip(b"\0").decode("ascii"),kind,subtype,start,size)!=expected):
            raise ValueError("unexpected partition "+expected[0])


def version(text):
    if not isinstance(text,str) or not re.fullmatch(r"[0-9]{1,5}(?:\.[0-9]{1,5}){2}",text):
        raise ValueError("invalid application version")
    return tuple(map(int,text.split(".")))


def validate(output):
    left,right=output/"one/images",output/"second-path/images"
    if left.samefile(right):
        raise ValueError("need independent builds")
    for folder in (left,right):
        manifest=folder/"unsigned.json"
        if manifest.is_symlink() or manifest.stat().st_size>8192:
            raise ValueError("invalid manifest")
        json.loads(manifest.read_text(),object_pairs_hook=unique)
    info=compare(left,right)
    if (info["source"]!=fingerprint(SOURCE) or info["components"]!=sha(SOURCE/"dependencies.lock")
            or info["simulation"] is not False or info["reproducible"] is not True):
        raise ValueError("source, components or build mode mismatch")
    partitions((left/"partition-table.bin").read_bytes())
    image=(left/"bian.bin").read_bytes()
    version(info["version"])
    if (not 4096<len(image)<=SLOT-4096 or image[0]!=0xe9 or image[12:14]!=b"\x09\x00"
            or image[48:80].rstrip(b"\0")!=info["version"].encode("ascii")
            or image[80:112].rstrip(b"\0")!=b"bian" or image[176:208].hex()!=info["elf"]):
        raise ValueError("wrong image target, descriptor or size")
    return info


def health_matches(info, record, health):
    # A supplied report is evidence to compare, never permission or proof of a live link.
    expected_slot = {"ota_0":"ota_1","ota_1":"ota_0"}.get(record.get("current_slot"))
    if not expected_slot or not isinstance(health,dict):
        return False
    expected = dict(version=info["version"],project="bian",running_slot=expected_slot,
                    elf=info["elf"],image_state="VALID",authenticated_hello=True,
                    server_hz=24000,output_hz=24000,frame_ms=health.get("frame_ms"))
    return (type(expected["frame_ms"]) is int and expected["frame_ms"] in (20,40,60)
            and json.dumps(health,sort_keys=True)==json.dumps(expected,sort_keys=True))


def assess(info,record,health=None):
    if not isinstance(record,dict) or set(record)-TEMPLATE.keys():
        raise ValueError("unexpected evidence; do not submit secrets or device IDs")
    held=["unsigned build", "no release authorization"]
    matched=health_matches(info,record,health)
    if not matched:
        held.append("post-boot health unverified")
    for name,value in BOARD.items():
        if json.dumps(record.get(name))!=json.dumps(value):
            held.append("unverified board "+name)
    for key in CHECKS:
        if record.get(key) is not True:
            held.append("missing "+key)
    if record.get("manual_driving_required") is not False:
        held.append("stop-only firmware cannot preserve manual driving")
    if record.get("current_slot") not in ("ota_0","ota_1"):
        held.append("unknown running slot")
    if record.get("partition_sha256")!=info["files"]["partition-table.bin"]:
        held.append("unknown or incompatible partition table")
    try:
        if version(record.get("current_version"))>=version(info["version"]):
            held.append("not a newer version")
    except ValueError:
        held.append("unknown running version")
    return dict(result="HOLD",offline_build_verified=True,release_allowed=False,
                ota_required_for_ui=False,board_access=False,health_report_matches=matched,version=info["version"],
                images=info["files"],blockers=held)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("builds",type=Path,nargs="?")
    p.add_argument("--evidence",type=Path)
    p.add_argument("--health",type=Path)
    a=p.parse_args()
    if not a.builds:
        if a.evidence or a.health:
            p.error("supply the two builds")
        print(json.dumps(TEMPLATE,indent=2))
    else:
        try:
            if any(p and (p.is_symlink() or p.stat().st_size>4096) for p in (a.evidence,a.health)):
                raise ValueError("invalid evidence file")
            record=json.loads(a.evidence.read_text(),object_pairs_hook=unique) if a.evidence else {}
            health=json.loads(a.health.read_text(),object_pairs_hook=unique) if a.health else None
            report=assess(validate(a.builds),record,health)
        except (OSError,TypeError,ValueError,KeyError,RecursionError) as error:
            p.error("invalid offline inputs: "+type(error).__name__)
        print(json.dumps(report,indent=2))
        raise SystemExit(3)  # HOLD, intentionally never a deployable success.

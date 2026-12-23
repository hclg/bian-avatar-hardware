"""A clean offline candidate still has no release authority."""
from pathlib import Path
import struct
import sys
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
import ota_preflight as preflight


class OfflinePreflight(unittest.TestCase):
    def test_no_path_to_a_release(self):
        info=dict(version="3.2.0",files={"partition-table.bin":"a"*64})
        self.assertIn("stop-only firmware cannot preserve manual driving",preflight.assess(info,{})["blockers"])
        known=dict(preflight.BOARD,**dict.fromkeys(preflight.CHECKS,True),current_slot="ota_0",
                   current_version="3.1.0",manual_driving_required=False,partition_sha256="a"*64)
        self.assertFalse(preflight.assess(info,known)["release_allowed"])
        for key,value,reason in (("manual_driving_required",True,"manual driving"),
                                 ("current_version","3.2.0","not a newer"),
                                 ("driver_and_wiring_verified",1,"driver"),
                                 ("partition_sha256","b"*64,"partition"),
                                 ("channels",[4,5,6,7],"channels")):
            report=preflight.assess(info,dict(known,**{key:value}))
            self.assertIn(reason," ".join(report["blockers"]))
        with self.assertRaises(ValueError):
            preflight.assess(info,{"token":"forbidden"})

    def test_post_boot_report_must_match_other_slot_version_and_audio(self):
        info=dict(version="3.2.0",elf="a"*64,files={"partition-table.bin":"b"*64})
        record=dict(current_slot="ota_1")
        health=dict(version="3.2.0",project="bian",running_slot="ota_0",elf="a"*64,image_state="VALID",
                    authenticated_hello=True,server_hz=24000,output_hz=24000,frame_ms=60)
        self.assertTrue(preflight.health_matches(info,record,health))
        self.assertFalse(preflight.assess(info,record,health)["release_allowed"])
        for key,value in (("running_slot","ota_1"),("version","3.1.0"),("authenticated_hello",1),
                          ("elf","b"*64),("image_state","PENDING_VERIFY"),("frame_ms",0)):
            self.assertFalse(preflight.health_matches(info,record,dict(health,**{key:value})))

    def test_layout_mismatch(self):
        data=bytearray(b"\xff"*3072)
        for i,(name,kind,subtype,start,size) in enumerate(preflight.LAYOUT):
            struct.pack_into("<HBBII16sI",data,i*32,0x50aa,kind,subtype,start,size,name.encode(),0)
        data[192:194]=b"\xeb\xeb"
        preflight.partitions(data)
        data[132]^=1
        with self.assertRaises(ValueError):
            preflight.partitions(data)

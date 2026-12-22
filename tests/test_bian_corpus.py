"""Only generated tones here. No claim about recognition or individual speakers."""
import json
from pathlib import Path
import tempfile
import unittest
import wave

import authorized_speech as corpus


class Deferred(unittest.TestCase):
    def test_no_materials_is_not_a_pass(self):
        import subprocess
        import sys
        cmd = [sys.executable, "-B", str(Path(__file__).with_name("recovery_eval.py")), "--inventory"]
        result = subprocess.run([cmd[0], '-I', '-S', *cmd[1:]], capture_output=True, text=True, timeout=8)
        self.assertEqual(result.returncode, 0)
        self.assertEqual(json.loads(result.stdout),
                         dict(status="not_evaluated", complete=False, groups=[], seconds=0))
        for bad in ("--strict", "--synthetic", "--split", "--restart"):
            args = [bad, "dev"] if bad == "--split" else [bad]
            result = subprocess.run(cmd + args, capture_output=True, text=True, timeout=8)
            self.assertNotEqual(result.returncode, 0)


class LocalConsent(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.manifest = self.root/"items.json"
        self.data = dict(approved=True,purpose="offline-evaluation",items=[],
                         rights_sha256=corpus.digest(b"fixture only"))
        (self.root/"rights.txt").write_bytes(b"fixture only")
        for n,split in enumerate(("dev","test"),1):
            name = self.root/"tone.wav"
            with wave.open(str(name),"wb") as audio:
                audio.setparams((1,2,16000,0,"NONE",""))
                audio.writeframes(bytes((n,1))*16000)
            sha = corpus.digest(name.read_bytes())
            name.rename(self.root/(sha+".wav"))
            self.data["items"].append(dict(split=split,sha256=sha,speaker=str(n)*32,
                                         reference="示例"+str(n),group="aside"))

    def select(self):
        self.manifest.write_text(json.dumps(self.data))
        return corpus.inventory(self.manifest,corpus.digest(self.manifest.read_bytes()),"test")

    def test_negatives_do_not_cover_positives_and_inventory_is_anonymous(self):
        entries,info = self.select()
        self.assertEqual(len(entries),1)
        self.assertEqual(info,dict(groups=["aside"],complete=False,seconds=1.))
        with self.assertRaises(ValueError):
            corpus.inventory(self.manifest,"0"*64,"test")

    def test_reused_waveform_prompt_or_speaker(self):
        a,b = self.data["items"]
        for field in ("speaker","reference","sha256"):
            original = b[field]
            b[field] = a[field]
            with self.assertRaises(ValueError):
                self.select()
            b[field] = original

    def test_rights_and_digest_and_group_allowlist(self):
        self.data["approved"] = False
        with self.assertRaises(ValueError):
            self.select()
        self.data["approved"] = True
        item = self.data["items"][0]
        for bad in ("private","continuous"):
            item["group"] = bad
            with self.assertRaises(ValueError):
                self.select()
        item["group"] = "aside"
        (self.root/"rights.txt").write_bytes(b"changed")
        with self.assertRaises(ValueError):
            self.select()
        (self.root/"rights.txt").write_bytes(b"fixture only")
        (self.root/(item["sha256"]+".wav")).write_bytes(b"changed")
        with self.assertRaises(ValueError):
            self.select()

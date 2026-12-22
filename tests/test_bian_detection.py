"""No engine substitution in the acoustic benchmark. These test policy and packaging only."""
import asyncio
import hashlib
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT/"server"), str(ROOT/"scripts")]
import bian_kit
from bian_acoustic import Monitor
from bian_keyword import aligned, DIGEST, Window


class Detection(unittest.TestCase):
    def test_time_evidence_and_refusals(self):
        hit = ("stop-停车", [.1, .18, .30, .42])
        self.assertEqual(aligned([hit, hit], 0., .64), "stop")
        for bad in (None, ("no-听车", hit[1]), ("stop-停下", hit[1]),
                    (hit[0], [.1, .27, .27, .40]), (hit[0], [.1, .2, .3, float("nan")]),
                    (hit[0], [.1, .2, .3, .80])):
            self.assertNotEqual(aligned([hit, bad], 0., .64), "stop")
        for hits, start, end in (([hit]*2,.31,.65), ([hit]*2,0.,1.),
                                  ([("stop-停", [.1,.2])]*2,0.,.4)):
            self.assertNotEqual(aligned(hits, start, end), "stop")

    def test_separate_corpora(self):
        import acoustic_cases as a
        import uplink_cases, factor_cases, short_cases, name_cases, detection_cases as d
        import speech_cases, composition_cases
        from addressee_detector import compact
        banks = [factor_cases, short_cases, name_cases, composition_cases]
        voices = {*a.DEV_IDS, *a.TEST_IDS, *uplink_cases.SPEAKERS}
        previous = [*speech_cases.GROUPS.values(), a.DEV, a.TEST, uplink_cases.HELD]
        for b in banks:
            voices.update(b.VOICES)
            previous.extend(b.DIALOGS)
        self.assertFalse(set(d.VOICES) & voices)
        fresh = {compact(p.text) for group in d.DIALOGS for p in group}
        self.assertEqual(len(fresh), 22)
        self.assertFalse(fresh.intersection(compact(p.text) for g in previous for p in g))
        self.assertEqual(hashlib.sha256(Path(d.__file__).read_bytes().replace(b"\r\n",b"\n")).hexdigest(),
                         "a0250736b2a24a69013406eb2ebd7d7f7a03871140252890902a5be0968e8b36")

    def test_fingerprints_and_denominators(self):
        import detection_compare as audit
        import json
        index = json.loads((ROOT/"tests/detection_inputs.json").read_text("utf8"))
        self.assertEqual(len(index),8)
        self.assertEqual([len(audit.labels(t)) for t in audit.TAGS], [24,24,24,72,66,66,66,3])
        label = "fresh-series"
        raw,inputs = index[label]
        rows = [dict(sid=sid,index=i,goal=goal,family=group,named=name,expected_stop=False,quiet=True,
                     stops=0,miss=False,false_stop=False,frames=1,decoded=1,uplink=True,keyword="off")
                for sid,i,goal,group,name in audit.labels(label)]
        data = dict(mode="series",fresh=True,full=False,timed=False,raw=raw,inputs=inputs,rows=rows)
        audit.check(label,data,False,index)
        for change in (dict(raw=""),dict(inputs=""),dict(rows=rows[:2]),dict(timed=True),
                       dict(rows=[dict(r,quiet=False) for r in rows])):
            with self.assertRaises(ValueError):
                audit.check(label,dict(data,**change),False,index)
        with self.assertRaises(ValueError):
            audit.compare([],[])

    def test_optional_manifest_needs_operator_approval(self):
        import json
        from bian_spot import KWS
        template = ROOT/"runtime/kws.example.json"
        items = json.loads(template.read_text("utf8"))
        self.assertEqual(len(items), 5)
        self.assertTrue(all(item["approved"] is False for item in items))
        self.assertEqual({r["file"]:r["sha256"] for r in items if r["file"]!="README.md"}, KWS)
        self.assertTrue(all(r["name"] == "kws-"+r["file"].lower() for r in items))
        with tempfile.TemporaryDirectory() as tmp, self.assertRaisesRegex(ValueError,"approved file"):
            bian_kit.copy_approved(template,Path(tmp))

    def test_inventory(self):
        data = (ROOT/"runtime/stop-keys.txt").read_bytes().replace(b"\r\n",b"\n")
        self.assertEqual(hashlib.sha256(data).hexdigest(), DIGEST)
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp)
            for role in ("hub", "gateway"):
                with self.assertRaises(ValueError):
                    bian_kit.stage_kws(src, src/"missing", dict(role=role,target="host",assets={}))
                self.assertFalse((src/"missing").exists())


class Events(unittest.IsolatedAsyncioTestCase):
    async def test_only_stop_once_when_current(self):
        monitor = Monitor.__new__(Monitor)
        voice = monitor.voice = Mock()
        voice.g.active = voice
        voice.ws.closed = False
        monitor.brake = None
        monitor.first = 1
        monitor.capture_id = voice.capture_id
        monitor.job = asyncio.current_task()
        for value in ("unknown", "competing", "weak", "stop", "stop"):
            event = asyncio.get_running_loop().create_future()
            event.set_result(value)
            monitor.keyword_done(event)
        voice.emergency.assert_called_once_with()
        self.assertEqual(monitor.source, "keyword")
        voice.valid.return_value = False
        monitor.brake = None
        monitor.keyword_done(event)
        self.assertIsNone(monitor.brake)

    async def test_busy_aborted_and_excessive(self):
        for abort in (False, True):
            job = Window(Mock())
            if abort:
                job.feed(bytes(96000))
                job.feed(bytes(320))
                with self.assertRaises(asyncio.CancelledError):
                    await job.job
            else:
                with patch.object(job.search, "push", side_effect=RuntimeError):
                    job.feed(b"\xff\x00"*160)
                    self.assertEqual(await job.job, "unavailable")

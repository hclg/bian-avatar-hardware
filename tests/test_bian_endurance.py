"""Pressure and corpus audit invariants. No recordings or engines needed."""
import concurrent.futures
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch

import endurance_report as report
import mandarin_eval as corpus
from bian_decoder import Gate


class WaitLimits(unittest.TestCase):
    def test_both_queues_reject_overflow_then_admit_after_cancellation(self):
        for urgent,limit in ((True,4),(False,32)):
            with self.subTest(urgent=urgent):
                gate = Gate()
                waiting = gate.priority if urgent else gate.normal
                full,expired = threading.Event(),threading.Event()
                original = gate.changed.wait

                def detect(*args):
                    if len(waiting)==limit:
                        full.set()
                    return original(*args)

                def join():
                    with gate.hold("natural" if urgent else "primary",urgent=urgent,
                                   retired=expired.is_set) as admitted:
                        return admitted

                with concurrent.futures.ThreadPoolExecutor(max_workers=limit) as pool:
                    with patch.object(gate.changed,"wait",detect), gate.hold("primary"):
                        tasks = [pool.submit(join) for _ in range(limit)]
                        try:
                            self.assertTrue(full.wait(3))
                            with self.assertRaisesRegex(RuntimeError,"queue full"):
                                join()
                        finally:
                            expired.set()
                        self.assertFalse(any(f.result(2) for f in tasks))
                        self.assertFalse(waiting)
                    expired.clear()
                    self.assertTrue(join())


class CounterAudit(unittest.TestCase):
    def test_primary_delay_must_match_frame_and_winning_path(self):
        stages = [("normal_done",5,12,100),("normal_done",6,12,101),
                  ("stop_request",5,12,102),("via_primary",5,12,103)]
        def delays():
            return list(report.intervals([dict(stages=stages)],"normal_done","stop_request","via_primary"))
        self.assertEqual(delays(),[2])
        stages.pop(0)
        with self.assertRaisesRegex(ValueError,"unmatched"):
            delays()
        stages[-1] = ("via_natural",5,12,103)
        self.assertEqual(delays(),[])

    def test_missing_limits_or_private_attributes_fail_closed(self):
        good = {k:1 for k in report.METRICS}
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)
            for change in ({"cycles":0},{"cpu_budget":2},{"native_threads":8},
                           {"note":"private"},{"wall_s":float("nan")},{"affinity_count":True}):
                (path/"usage.json").write_text(json.dumps(dict(good,**change)))
                with self.assertRaises(ValueError):
                    report.resources(path)
            (path/"usage.json").write_text(json.dumps(good))
            self.assertEqual(report.resources(path),good)
            (path/"flows.jsonl").write_text("")
            with self.assertRaises(ValueError):
                report.compare_runs(path,path)

    def test_changed_audio_or_missing_inference_pressure_rejected(self):
        n,pcm,opus = report.WAVES[1]
        header = dict(layout="split",isolated_stop=False,barge_primary=True,session=1,frames=n,
                      received=n,decoded=n,pcm=pcm,opus=opus,scenario="ordinary",load={"passes":1,"cpu_s":1})
        for change in ({"pcm":"other"},{"opus":"other"},{"session":2},{"decoded":n-1},
                       {"isolated_stop":True},{"load":None},{"load":{"passes":0,"cpu_s":0}}):
            with self.assertRaises(ValueError):
                report.validate(dict(header,**change),1,"ordinary",False)


class Mandarin(unittest.TestCase):
    @staticmethod
    def rows(*utterances):
        return [[str(i),str(i)+".wav",t,"","",str(192000),""] for i,t in enumerate(utterances)]

    def test_inventory_counts_only_and_unreviewed_positive_rejected(self):
        rows = self.rows("一段说明","在车站停靠","请听新闻")
        stats,clips = corpus.select(rows)
        self.assertEqual(stats,corpus.select(rows[::-1])[0])
        self.assertEqual((stats["continuous"],stats["near"],stats["embedded"],len(clips)),(1,1,1,3))
        self.assertNotIn("请听新闻",json.dumps(stats,ensure_ascii=False))
        for word in ("停车！","彼岸"):
            with self.assertRaises(ValueError):
                corpus.select(self.rows(word))

    def test_digest_and_split_isolation_before_decoding(self):
        with tempfile.TemporaryDirectory() as root:
            base = Path(root)
            with self.assertRaises(FileNotFoundError):
                corpus.cohort(base,"test")
            f = base/"dev.tsv"
            f.write_text("\t".join(self.rows("重复")[0]))
            with self.assertRaisesRegex(ValueError,"digest"):
                corpus.cohort(base,"dev")
            with patch.object(corpus,"checked",return_value=f), self.assertRaisesRegex(ValueError,"overlapping"):
                corpus.cohort(base,"test")

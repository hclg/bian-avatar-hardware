"""Synthetic counts and reservations. Never use a configured endpoint or an existing journal."""
import asyncio
from contextlib import closing
import json
from pathlib import Path
import secrets
import socket
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch

from aiohttp import web
from aiohttp.test_utils import TestServer

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "server"))
import bian_meter
from bian_meter import Meter, combined, summarize
from bian_providers import Providers, Unavailable


class Accounts(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.dir = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.log = self.dir / "usage"
        self.db = self.dir / "budget"
        self.rates = dict(seconds=.05, characters=.01, input=2, cached=.5, output=4)
        self.config = dict(cloud_calls_per_day=4, budget_database=str(self.db), timeout=.18,
                           prices=self.rates, journal=str(self.log))
        self.cloud = dict(cloud=True, model="count", url="https://counter.invalid/v1")

    def test_inconsistent_usage_is_not_a_price(self):
        for usage in (dict(prompt_tokens=6, completion_tokens=4, total_tokens=11),
                      dict(prompt_tokens=6, completion_tokens=4, prompt_tokens_details={"cached_tokens":7})):
            with self.subTest(usage=usage):
                turn = Meter(prices=self.rates).turn()
                key = turn.attempt("llm")
                turn.tokens(key, dict(prompt_tokens=3, completion_tokens=1))
                turn.tokens(key, usage)
                self.assertIsNone(turn.events[key]["cost"])
                self.assertEqual(turn.events[key]["source"], "missing")

    def test_duplicates_in_two_reports_keep_distinct_attempts(self):
        t = Meter(self.log, self.rates).turn()
        for _ in range(2):
            t.tokens(t.attempt("llm"), dict(prompt_tokens=12, completion_tokens=3,
                                           prompt_tokens_details={"cached_tokens":2}))
        t.finish("verified")
        a = json.loads(self.log.read_bytes())
        b = dict(a, turn=secrets.token_hex(16), role="hub", at=0,
                 attempts={"4":dict(a["attempts"]["1"], ms=111, start=120)})
        result = summarize(map(json.dumps, (a,b,a)))
        self.assertEqual(result["costs_and_counts"]["llm_attempts"], 2)
        self.assertEqual(result["costs_and_counts"]["duplicate_attempts"], 1)
        self.assertEqual(result["costs_and_counts"]["duplicate_lines"], 1)
        self.assertEqual(result["units"], dict(input=20, cached=4, output=6))
        self.assertAlmostEqual(result["recorded_cost"], .000066)
        self.assertEqual(result["outcomes"]["verified"], 1)
        b["attempts"]["4"]["cost"] = 40
        result = summarize(map(json.dumps, (a,b)))
        self.assertEqual(result["costs_and_counts"]["conflicting_attempts"], 1)
        self.assertIsNone(result["recorded_cost"])
        self.assertIsNone(result["cost_per_verified"])

    def test_bad_json_or_partial_usage_cannot_price_a_journal(self):
        turn = Meter(self.log, self.rates).turn()
        turn.tokens(turn.attempt("llm"), dict(prompt_tokens=2, completion_tokens=4))
        turn.finish("verified")
        line = self.log.read_text().strip()
        for bad in [line.replace('"input": 2','"input": 90, "input": 2'),
                    line.replace('"cached": 0, ',''), line.replace('"output": 4','"output": 1.5')]:
            self.assertNotEqual(line, bad)
            self.assertEqual(summarize([bad])["costs_and_counts"].get("invalid_lines"), 1)

    async def test_transport_refused_is_not_a_priced_synthesis(self):
        sock = self.enterContext(socket.socket())
        sock.bind(("127.0.0.1", 0))
        cfg = dict(self.config,tts=dict(self.cloud, voice="test", double_han=True))
        p = Providers(cfg)
        with patch("bian_providers.endpoint",return_value=f"http://127.0.0.1:{sock.getsockname()[1]}"):
            turn = Meter(self.log,self.rates).turn()
            with self.assertRaises((TimeoutError, OSError)):
                await p.synthesize("光A",turn)
            turn.finish("failed")
        self.assertIsNone(turn.events["0"]["cost"])
        s = combined([self.log])
        self.assertEqual(s["by_stage"]["tts.primary"]["not_sent"],1)
        self.assertEqual(s["by_stage"]["tts.primary"]["characters"],3)
        self.assertIsNone(s["recorded_cost"])
        self.assertEqual(s["costs_and_counts"]["unpriced_attempts"],1)

    async def test_report_detects_a_committed_credit_without_a_journal_line(self):
        p = Providers(dict(self.config, llm=self.cloud))
        self.assertTrue(p.budget.reserve())  # committed before cancellation or writer failure
        with patch("bian_providers.request", side_effect=TimeoutError) as call:
            t = Meter(self.log).turn()
            with self.assertRaises(Unavailable):
                await p.chat("计数", [], t)
            t.finish("unavailable")
        call.assert_awaited_once()
        snap = bian_meter.budget_snapshot(self.db)
        s = combined([self.log], budgets=[snap])
        self.assertEqual(s["budget"]["reserved"],2)
        self.assertEqual(s["budget"]["matched"],1)
        self.assertEqual(s["budget"]["without_record"],1)
        self.assertIsNone(s["recorded_cost"])
        self.assertNotIn("计数", self.log.read_text())
        self.assertNotIn(snap["ledger"], json.dumps(s))

    async def test_same_day_store_swap_cannot_issue_another_credit(self):
        p = Providers(dict(self.config, llm=self.cloud))
        self.assertTrue(p.budget.reserve())
        self.db.rename(self.dir / "old")
        other = Providers(dict(self.config,llm=self.cloud))
        self.assertTrue(other.budget.reserve())
        self.assertFalse(p.budget.reserve())

    def test_shared_turn_reference_is_not_a_shared_request(self):
        a = Meter(self.log, self.rates, role="gateway").turn()
        b = Meter(self.log, self.rates, role="hub").turn()
        b.id = a.id
        for t in [a,b]:
            t.tokens(t.attempt("llm"), dict(prompt_tokens=2, completion_tokens=1))
            t.finish("replied")
        rows = self.log.read_text().splitlines()
        report = summarize(rows)
        self.assertEqual(report["costs_and_counts"]["llm_attempts"], 2)
        self.assertAlmostEqual(report["recorded_cost"], .000016)
        echo = dict(json.loads(rows[0]), role="hub", at=0)
        for lines in ([rows[0], json.dumps(echo)], [json.dumps(echo), rows[0]]):
            copy = summarize(lines)
            self.assertEqual(copy["costs_and_counts"]["llm_attempts"],1)
            self.assertEqual(copy["by_role"]["gateway"]["known_cost"], .000008)
            self.assertEqual(copy["recorded_cost"], .000008)

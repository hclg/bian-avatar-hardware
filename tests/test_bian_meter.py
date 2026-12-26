import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "server"))
from bian_meter import Meter, summarize


class MeterTests(unittest.TestCase):
    def test_fallback_cache_and_cancel(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "events"
            m = Meter(path, dict(fallback_input=2, fallback_cached=1, fallback_output=4))
            t = m.turn()
            t.attempt("llm")
            b = t.attempt("llm", "fallback")
            for _ in range(2):
                t.tokens(
                    b,
                    dict(
                        prompt_tokens=120,
                        completion_tokens=10,
                        prompt_tokens_details={"cached_tokens": 50},
                    ),
                )
            t.finish("cancelled")
            t.finish("verified")
            row = path.read_text()
            stats = summarize([row, row])
            self.assertEqual(stats["turns"], 1)
            self.assertEqual(stats["outcomes"], {"cancelled": 1})
            self.assertEqual(stats["units"]["input"], 70)
            self.assertEqual(stats["costs_and_counts"]["known_cost"], 0.00023)
            self.assertEqual(stats["costs_and_counts"]["unpriced_attempts"], 1)
            self.assertIsNone(stats["cost_per_verified"])

    def test_partial_journal_and_incomplete_usage(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "events"
            turn = Meter(path).turn()
            turn.finish("verified")
            stats = summarize([path.read_text(), "{}", "{"])
            self.assertEqual(stats["costs_and_counts"]["invalid_lines"], 2)
            self.assertIsNone(stats["cost_per_verified"])
            turn = Meter().turn()
            turn.tokens(turn.attempt("llm"), {"prompt_tokens_details": 1})
            self.assertIsNone(turn.events["0"]["cost"])

    def test_disabled_and_schema(self):
        t = Meter().turn()
        with self.assertRaises(ValueError):
            t.record(t.attempt("asr"), "estimated", transcript="hello")
        t.finish("ignored")

    def test_cost_and_verified_denominator(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "events"
            m = Meter(path, dict(seconds=0.1, characters=0.01))
            t = m.turn()
            t.record(t.attempt("asr"), "measured", seconds=4)
            t.record(t.attempt("tts"), "estimated", characters=10)
            t.finish("verified")
            m.turn().finish("accepted")
            self.assertEqual(summarize(path.read_text().splitlines())["cost_per_verified"], 0.5)

    def test_malformed_nested_usage_never_counts_as_a_verified_turn(self):
        import json
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "events"
            turn = Meter(path).turn()
            turn.record(turn.attempt("llm", "agent"), "local")
            turn.finish("cancelled")
            good = path.read_text()
            lines = [good]
            for key, bad in (("cost", float("nan")), ("units", {"input": -1}),
                             ("units", True), ("route", []), ("ms", "0"), ("source", "fake")):
                row = json.loads(good)
                row["status"] = "verified"
                row["attempts"]["0"][key] = bad
                lines.append(json.dumps(row))
            stats = summarize(lines)
            self.assertEqual(stats["costs_and_counts"]["invalid_lines"], 6)
            self.assertEqual(stats["by_stage"]["llm.agent"]["incomplete_usage"], 1)
            self.assertEqual(stats["outcomes"], {"cancelled": 1})
            self.assertIsNone(stats["cost_per_verified"])

    def test_combined_service_journals_deduplicate_and_flag_conflicts(self):
        import json
        from bian_meter import combined
        with tempfile.TemporaryDirectory() as root:
            a, b = Path(root) / "gateway", Path(root) / "hub"
            m = Meter(a, dict(seconds=.1))
            t = m.turn()
            t.record(t.attempt("asr"), "measured", seconds=2)
            t.finish("verified")
            Meter(b).turn().finish("replied")
            result = combined([a, b, a])
            self.assertEqual(result["turns"], 2)
            self.assertEqual(result["costs_and_counts"]["duplicate_lines"], 1)
            self.assertEqual(result["cost_per_verified"], .2)
            row = json.loads(a.read_bytes())
            row["status"] = "cancelled"
            b.write_text(json.dumps(row))
            result = combined([a, b])
            self.assertIsNone(result["cost_per_verified"])
            self.assertEqual(result["costs_and_counts"]["conflicting_lines"], 1)
            self.assertNotIn(row["turn"], json.dumps(result))
            b.write_bytes(bytes([255]))
            self.assertIsNone(combined([a, b])["cost_per_verified"])
            b.unlink()
            with self.assertRaises(FileNotFoundError):
                combined([a, b])

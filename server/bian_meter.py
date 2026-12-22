"""Content-free turn journal. Rates are currency per unit (tokens per million)."""

import argparse
import asyncio
import hashlib
import json
import math
import os
import threading
import time
import uuid
from collections import Counter
from contextvars import ContextVar
from pathlib import Path

current = ContextVar("bian_turn", default=None)
_lock = threading.Lock()
UNITS = {
    "asr": ("seconds",),
    "tts": ("characters",),
    "llm": ("input", "cached", "output"),
    "tool": ("calls",),
}
SOURCES = {"measured", "estimated", "missing", "local"}
ROUTES = {"primary", "agent", "retry_primary", "fallback", "local", "mirror", "desktop"}
RESULTS = {"verified", "replied", "accepted", "ignored", "cancelled", "denied",
           "unavailable", "failed", "clarify"}


def quantity(value):
    return type(value) in (float, int) and 0 <= value <= 1e100 and math.isfinite(value)


def mirror_usage(report):
    """Optional service-reported counters, never a price or a client LLM call."""
    if not isinstance(report, dict) or not report:
        return False
    allowed = {"input_tokens", "output_tokens", "total_tokens", "cached_tokens", "thoughts_tokens"}
    if not report.keys() <= allowed or any(type(n) is not int or not 0 <= n < 2**63 for n in report.values()):
        return False
    if {"input_tokens", "output_tokens", "total_tokens"} <= report.keys():
        if report["input_tokens"] + report["output_tokens"] != report["total_tokens"]:
            return False
    return report.get("cached_tokens", 0) <= report.get("input_tokens", 0)


def valid_row(row):
    def duration(value):
        return type(value) is int and 0 <= value <= 2**63 - 1

    if (not isinstance(row, dict) or not isinstance(row.get("turn"), str) or not row["turn"]
            or not isinstance(row.get("status"), str) or row["status"] not in RESULTS
            or not duration(row.get("ms")) or "first_audio_ms" not in row
            or (row["first_audio_ms"] is not None and not duration(row["first_audio_ms"]))
            or (row.get("shadow") is not None and type(row["shadow"]) is not bool)
            or not isinstance(row.get("attempts"), dict)):
        return False
    for item in row["attempts"].values():
        if (not isinstance(item, dict) or not duration(item.get("ms"))
                or any(not isinstance(item.get(k), str) or item[k] not in choices
                       for k, choices in (("stage", UNITS), ("route", ROUTES), ("source", SOURCES)))
                or not isinstance(item.get("units"), dict)
                or not item["units"].keys() <= set(UNITS[item["stage"]])
                or not all(quantity(v) for v in item["units"].values())
                or ("mirror_usage" in item and (
                    item["stage"] != "tool" or item["route"] != "mirror"
                    or item["source"] != "missing" or not mirror_usage(item["mirror_usage"])))
                or "cost" not in item or (item["cost"] is not None and not quantity(item["cost"]))
                or (item["source"] == "missing" and item["cost"] is not None)
                or (item["source"] == "local" and item["cost"] != 0)):
            return False
    return True


class Meter:
    def __init__(self, path=None, prices=None):
        self.path = path
        self.prices = prices or {}
        for rate in self.prices.values():
            if not quantity(rate):
                raise ValueError("invalid unit price")
        self.errors = 0
        self.writer = asyncio.Lock()
        self.pending = set()

    def turn(self):
        return Turn(self)

    def schedule(self,event):
        # Do not keep a voice turn alive just for logging. The number of
        # detached events is bounded even if the disk is stalled.
        if not self.path:
            # No disk. Existing in-memory observers need the originating
            # task's context before another utterance can arrive.
            self.write(event)
            return
        if len(self.pending)>=64:
            self.errors += 1
            return
        from bian_limits import serialized
        task = asyncio.create_task(serialized(self.writer,self.write,event))
        self.pending.add(task)
        task.add_done_callback(self.pending.discard)

    async def drain(self):
        if self.pending:
            await asyncio.shield(asyncio.gather(*self.pending))

    def write(self, event):
        if not self.path:
            return
        # Telemetry failure must never block a stop or cause an action retry.
        try:
            with _lock:
                fd = os.open(self.path, os.O_CREAT | os.O_APPEND | os.O_WRONLY, 0o600)
                with os.fdopen(fd, "a", encoding="utf-8") as out:
                    out.write(json.dumps(event, allow_nan=False) + "\n")
        except OSError:
            self.errors += 1


class Turn:
    def __init__(self, meter):
        self.meter = meter
        self.id = uuid.uuid4().hex
        self.started = time.monotonic()
        self.events = {}
        self.first_audio_ms = None
        self.closed = False
        self.shadow = None

    def elapsed(self):
        return round((time.monotonic() - self.started) * 1000)

    def attempt(self, stage, route="primary"):
        if stage not in UNITS or route not in ROUTES:
            raise ValueError("invalid stage or route")
        key = str(len(self.events))
        self.events[key] = dict(
            stage=stage,
            route=route,
            start=self.elapsed(),
            source="missing",
            cost=None,
            units={},
            ms=None,
        )
        return key

    def record(self, key, source, **units):
        """Replace the snapshot for this attempt, never add stream totals twice."""
        e = self.events[key]
        stage = e["stage"]
        if source not in SOURCES or not units.keys() <= set(UNITS[stage]):
            raise ValueError("invalid usage schema")
        if any(not quantity(n) for n in units.values()):
            raise ValueError("invalid usage")
        cost = None
        if source == "local":
            cost = 0
        elif source != "missing" and units.keys() == set(UNITS[stage]):
            rates = self.meter.prices
            prefix = {"fallback": "fallback_", "agent": "agent_"}.get(e["route"], "")
            if all(prefix + u in rates for u in units if units[u]):
                cost = sum(rates.get(prefix + k, 0) * n for k, n in units.items())
                if stage == "llm":
                    cost /= 1_000_000
        e.update(source=source, units=units, cost=cost, ms=self.elapsed() - e["start"])

    def mirror(self, key, report):
        self.record(key, "missing", calls=1)
        if mirror_usage(report):
            self.events[key]["mirror_usage"] = dict(report)

    def tokens(self, key, usage):
        if not isinstance(usage, dict):
            return
        total, out = usage.get("prompt_tokens"), usage.get("completion_tokens")
        details = usage.get("prompt_tokens_details")
        if details is not None and not isinstance(details, dict):
            return
        cached = (details or {}).get("cached_tokens")
        if type(total) is not int or type(out) is not int or min(total, out) < 0:
            return
        if cached is None:
            # Without a breakdown, pricing all input at the uncached rate is an estimate.
            self.record(key, "estimated", input=total, cached=0, output=out)
        elif type(cached) is int and 0 <= cached <= total:
            self.record(key, "measured", input=total - cached, cached=cached, output=out)

    def defer(self, status):
        event = self._finish(status)
        if event is not None:
            self.meter.schedule(event)

    async def finish_async(self, status):
        event = self._finish(status)
        if event is None:
            return
        if not self.meter.path:
            self.meter.write(event)
        else:
            # Legacy synchronous callers and the standalone report need no runtime imports.
            from bian_limits import serialized
            await serialized(self.meter.writer,self.meter.write,event)

    def finish(self, status):
        event = self._finish(status)
        if event is not None:
            self.meter.write(event)

    def _finish(self, status):
        if self.closed:
            return
        if status not in RESULTS:
            raise ValueError("invalid result")
        self.closed = True
        for event in self.events.values():
            if event["ms"] is None:
                event["ms"] = self.elapsed() - event["start"]
        return dict(
            turn=self.id,
            at=int(time.time()),
            status=status,
            ms=self.elapsed(),
            first_audio_ms=self.first_audio_ms,
            shadow=self.shadow,
            attempts=self.events,
        )


def summarize(lines):
    seen = {}
    totals = Counter()
    units = Counter()
    outcomes = Counter()
    by_stage = {}
    latency = []
    first = []
    for line in lines:
        try:
            row = json.loads(line)
        except (ValueError, TypeError, RecursionError, UnicodeError):
            totals["invalid_lines"] += 1
            continue
        if not valid_row(row):
            totals["invalid_lines"] += 1
            continue
        fingerprint = hashlib.sha256(json.dumps(row, sort_keys=True, separators=(",", ":")).encode()).digest()
        if row["turn"] in seen:
            if fingerprint == seen[row["turn"]]:
                totals["duplicate_lines"] += 1
            else:
                totals["conflicting_lines"] += 1
            continue
        seen[row["turn"]] = fingerprint
        outcomes[row["status"]] += 1
        latency.append(row["ms"])
        if row["first_audio_ms"] is not None:
            first.append(row["first_audio_ms"])
        if row.get("shadow") is not None:
            totals["compared"] += 1
            totals["disagree"] += int(row["shadow"])
        for e in row["attempts"].values():
            units.update(e["units"])
            group = by_stage.setdefault(e["stage"] + "." + e["route"], Counter())
            group[e["source"]] += 1
            if e["units"].keys() != set(UNITS[e["stage"]]):
                group["incomplete_usage"] += 1
                totals["incomplete_usage"] += 1
            for name, value in e["units"].items():
                group[name] += value
            if "mirror_usage" in e:
                group["usage_reports"] += 1
                for name, value in e["mirror_usage"].items():
                    group["reported_" + name] += value
            group["ms"] += e["ms"] or 0
            if e["cost"] is None:
                group["unpriced"] += 1
            else:
                group["known_cost"] += e["cost"]
            totals[e["stage"] + "_attempts"] += 1
            totals["fallbacks"] += int(e["route"] in ("fallback", "retry_primary"))
            if e["cost"] is None:
                totals["unpriced_attempts"] += 1
            else:
                totals[e["source"] + "_cost"] += e["cost"]
                totals["known_cost"] += e["cost"]

    def p95(values):
        return sorted(values)[math.ceil(0.95 * len(values)) - 1] if values else None

    valid = outcomes["verified"]
    return dict(
        turns=len(seen),
        by_stage=by_stage,
        outcomes=dict(outcomes),
        units=dict(units),
        costs_and_counts=dict(totals),
        p95_ms=p95(latency),
        first_audio_send_p95_ms=p95(first),
        first_audio_samples=len(first),
        cost_per_verified=totals["known_cost"] / valid
        if (valid and not totals["unpriced_attempts"] and not totals["invalid_lines"]
            and not totals["conflicting_lines"] and not totals["incomplete_usage"])
        else None,
    )


def combined(paths):
    """Count service turns, not unique conversations or physical results."""
    def lines():
        for path in paths:
            with path.open("rb") as stream:
                yield from stream
    return summarize(lines())


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("journal", type=Path, nargs="+")
    try:
        result = combined(parser.parse_args().journal)
    except OSError:
        parser.error("cannot read every requested journal")
    print(json.dumps(result, indent=2))

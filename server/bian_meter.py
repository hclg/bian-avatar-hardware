"""Content-free turn journal. Rates are currency per unit (tokens per million)."""

import argparse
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


class Meter:
    def __init__(self, path=None, prices=None):
        self.path = path
        self.prices = prices or {}
        for rate in self.prices.values():
            if not isinstance(rate, (int, float)) or not math.isfinite(rate) or rate < 0:
                raise ValueError("invalid unit price")
        self.errors = 0

    def turn(self):
        return Turn(self)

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
        if stage not in UNITS or route not in ("primary", "agent", "retry_primary", "fallback", "local"):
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
        if any(type(n) not in (float, int) or n < 0 or not math.isfinite(n) for n in units.values()):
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

    def finish(self, status):
        if self.closed:
            return
        if status not in (
            "verified",
            "replied",
            "accepted",
            "ignored",
            "cancelled",
            "denied",
            "unavailable",
            "failed",
            "clarify",
        ):
            raise ValueError("invalid result")
        self.closed = True
        for event in self.events.values():
            if event["ms"] is None:
                event["ms"] = self.elapsed() - event["start"]
        self.meter.write(
            dict(
                turn=self.id,
                at=int(time.time()),
                status=status,
                ms=self.elapsed(),
                first_audio_ms=self.first_audio_ms,
                shadow=self.shadow,
                attempts=self.events,
            )
        )


def summarize(lines):
    seen = set()
    totals = Counter()
    units = Counter()
    outcomes = Counter()
    by_stage = {}
    latency = []
    first = []
    for line in lines:
        try:
            row = json.loads(line)
        except ValueError:
            totals["invalid_lines"] += 1
            continue
        if (not isinstance(row, dict) or not isinstance(row.get("turn"), str)
                or not isinstance(row.get("status"), str) or type(row.get("ms")) is not int
                or "first_audio_ms" not in row or not isinstance(row.get("attempts"), dict)
                or any(not isinstance(e, dict) or not {"units","stage","route","source","ms","cost"} <= e.keys()
                       for e in row.get("attempts", {}).values())):
            totals["invalid_lines"] += 1
            continue
        if row["turn"] in seen:
            continue
        seen.add(row["turn"])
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
        if valid and not totals["unpriced_attempts"] and not totals["invalid_lines"]
        else None,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("journal", type=Path)
    with parser.parse_args().journal.open(encoding="utf-8") as stream:
        print(json.dumps(summarize(stream), indent=2))

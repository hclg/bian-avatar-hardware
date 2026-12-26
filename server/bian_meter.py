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
from contextlib import closing
from datetime import date
import re
import sqlite3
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


def unique(pairs):
    data = dict(pairs)
    if len(data) != len(pairs):
        raise ValueError("repeated field")
    return data


def opaque(value):
    return isinstance(value, str) and bool(re.fullmatch("[0-9a-f]{32}", value))


def iso_day(value):
    try:
        return isinstance(value, str) and date.fromisoformat(value).isoformat() == value
    except ValueError:
        return False


def counter(value):
    return type(value) is int and 0 < value < 2**63


def valid_ticket(ticket):
    return (isinstance(ticket, dict) and ticket.keys() == {"ledger", "day", "slot"}
            and opaque(ticket["ledger"]) and iso_day(ticket["day"]) and counter(ticket["slot"]))


def valid_row(row):
    def duration(value):
        return type(value) is int and 0 <= value <= 2**63 - 1

    if (not isinstance(row, dict) or not isinstance(row.get("turn"), str) or not row["turn"]
            or not isinstance(row.get("status"), str) or row["status"] not in RESULTS
            or not duration(row.get("ms")) or "first_audio_ms" not in row
            or (row["first_audio_ms"] is not None and not duration(row["first_audio_ms"]))
            or (row.get("shadow") is not None and type(row["shadow"]) is not bool)
            or row.get("role", "unscoped") not in ("gateway", "hub", "unscoped")
            or not duration(row.get("budget_denied", 0))
            or not isinstance(row.get("attempts"), dict)):
        return False
    for item in row["attempts"].values():
        if (not isinstance(item, dict) or not duration(item.get("ms"))
                or any(not isinstance(item.get(k), str) or item[k] not in choices
                       for k, choices in (("stage", UNITS), ("route", ROUTES), ("source", SOURCES)))
                or not isinstance(item.get("units"), dict)
                or not item["units"].keys() <= set(UNITS[item["stage"]])
                or not all(quantity(v) and (name == "seconds" or type(v) is int)
                           for name, v in item["units"].items())
                or ("request_id" in item and not opaque(item["request_id"]))
                or item.get("owner","unscoped") not in ("gateway", "hub", "unscoped")
                or ("budget" in item and (
                    not valid_ticket(item["budget"]) or "request_id" not in item
                    or item["stage"] == "tool" or item["source"] == "local"
                    or item["route"] not in ("primary", "fallback")))
                or item.get("wire") not in (None, "not_sent", "sending", "response", "complete")
                or ("reasoning" in item and (item["stage"] != "llm" or not duration(item["reasoning"])
                    or item["reasoning"] > item["units"].get("output", -1)))
                or (item["source"] in ("estimated", "measured")
                    and item["units"].keys() != set(UNITS[item["stage"]]))
                or ("mirror_usage" in item and (
                    item["stage"] != "tool" or item["route"] != "mirror"
                    or item["source"] != "missing" or not mirror_usage(item["mirror_usage"])))
                or "cost" not in item or (item["cost"] is not None and not quantity(item["cost"]))
                or (item["source"] == "missing" and item["cost"] is not None)
                or (item["source"] == "local" and item["cost"] != 0)):
            return False
    return True


class Usage:
    """Small process counters, no turn IDs, prompts, units or provider names."""
    def __init__(self):
        self.turns = self.calls = self.unpriced = self.estimated = 0
        self.known = 0.0

    def add(self, events):
        self.turns += 1
        for attempt in events.values():
            self.calls += 1
            if attempt.get("cost") is None:
                self.unpriced += 1
            else:
                self.known += attempt["cost"]
                self.estimated += attempt.get("source") == "estimated"

    def summary(self):
        return dict(turns=self.turns, calls=self.calls, unpriced=self.unpriced,
                    estimated=self.estimated, known=round(self.known, 8))


class Meter:
    def __init__(self, path=None, prices=None, *, role="unscoped"):
        self.role = role
        self.usage = Usage()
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
        self.budget_denied = 0
        self.first_audio_ms = None
        self.closed = False
        self.shadow = None

    def elapsed(self):
        return round((time.monotonic() - self.started) * 1000)

    def attempt(self, stage, route="primary", *, budget=None):
        if stage not in UNITS or route not in ROUTES:
            raise ValueError("invalid stage or route")
        key = str(len(self.events))
        self.events[key] = dict(
            request_id=uuid.uuid4().hex,
            owner=self.meter.role,
            stage=stage,
            route=route,
            start=self.elapsed(),
            source="missing",
            cost=None,
            units={},
            ms=None,
        )
        if budget:
            self.events[key]["budget"] = dict(budget)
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
        if source != "local" and e.get("wire") in ("not_sent", "sending", "response") and stage != "llm":
            # For failed speech requests units describe the offered input only.
            source = "missing"
        if source == "local":
            cost = 0
        elif source != "missing" and units.keys() == set(UNITS[stage]):
            rates = self.meter.prices
            prefix = {"fallback": "fallback_", "agent": "agent_"}.get(e["route"], "")
            # Missing prices are not an explicit free plan, even for an all-zero report.
            required = [u for u, n in units.items() if n] or list(units)
            if all(prefix + u in rates for u in required):
                cost = sum(rates.get(prefix + k, 0) * n for k, n in units.items())
                if stage == "llm":
                    cost /= 1_000_000
        e.update(source=source, units=units, cost=cost, ms=self.elapsed() - e["start"])

    def mirror(self, key, report):
        self.record(key, "missing", calls=1)
        if mirror_usage(report):
            self.events[key]["mirror_usage"] = dict(report)

    def tokens(self, key, usage):
        # A stream may omit usage on intermediate frames. A contradictory
        # final snapshot, however, must invalidate any earlier partial price.
        if usage is None:
            return
        self.record(key, "missing")
        self.events[key].pop("reasoning", None)
        if not isinstance(usage, dict):
            return
        total, out = usage.get("prompt_tokens"), usage.get("completion_tokens")
        details = usage.get("prompt_tokens_details")
        if details is not None and not isinstance(details, dict):
            return
        cached = (details or {}).get("cached_tokens")
        if type(total) is not int or type(out) is not int or min(total, out) < 0:
            return
        if "total_tokens" in usage and (
                type(usage["total_tokens"]) is not int or usage["total_tokens"] != total + out):
            return
        if cached is None:
            # Without a breakdown, pricing all input at the uncached rate is an estimate.
            self.record(key, "estimated", input=total, cached=0, output=out)
        elif type(cached) is int and 0 <= cached <= total:
            self.record(key, "measured", input=total - cached, cached=cached, output=out)
        # OpenAI-compatible reasoning tokens are a subset of completion tokens.
        breakdown = usage.get("completion_tokens_details")
        if isinstance(breakdown, dict) and "reasoning_tokens" in breakdown:
            reasoning = breakdown["reasoning_tokens"]
            if type(reasoning) is int and 0 <= reasoning <= out and self.events[key]["units"]:
                self.events[key]["reasoning"] = reasoning
            else:
                self.record(key, "missing")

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
        self.meter.usage.add(self.events)
        for event in self.events.values():
            if event["ms"] is None:
                event["ms"] = self.elapsed() - event["start"]
        return dict(
            turn=self.id,
            role=self.meter.role,
            budget_denied=self.budget_denied,
            at=int(time.time()),
            status=status,
            ms=self.elapsed(),
            first_audio_ms=self.first_audio_ms,
            shadow=self.shadow,
            attempts=self.events,
        )


def budget_snapshot(path):
    """Read only the committed daily counters. Never ship the SQLite database itself."""
    if path.is_symlink() or not path.is_file():
        raise ValueError("expected budget file")
    with closing(sqlite3.connect(path.absolute().as_uri()+"?mode=ro", uri=True, timeout=.15)) as db:
        db.execute("BEGIN")
        row = db.execute("SELECT ledger FROM usage_identity WHERE k=1").fetchall()
        days = db.execute("SELECT day,calls FROM usage_days ORDER BY day").fetchall()
    if len(row) != 1 or len(days) != len(dict(days)):
        raise ValueError("invalid budget source")
    snap = dict(ledger=row[0][0], days=dict(days))
    checked_snapshots([snap])
    return snap


def checked_snapshots(snapshots):
    ledgers = {}
    for data in snapshots:
        if (not isinstance(data, dict) or data.keys() != {"ledger", "days"}
                or not opaque(data["ledger"]) or not isinstance(data["days"], dict)
                or not data["days"] or any(not iso_day(d) or not counter(n) for d,n in data["days"].items())):
            raise ValueError("invalid budget snapshot")
        if ledgers.setdefault(data["ledger"], data["days"]) != data["days"]:
            raise ValueError("conflicting snapshots")
    return ledgers


def summarize(lines, *, budgets=None):
    ledgers = checked_snapshots(budgets or [])
    seen = {}
    requests = {}
    tickets = set()
    by_role = {}
    audit = dict(checked=bool(ledgers), ledgers=len(ledgers), logged=0, conflicts=0, unlinked=0)

    totals = Counter()
    units = Counter()
    outcomes = Counter()
    by_stage = {}
    latency = []
    first = []
    for line in lines:
        try:
            row = json.loads(line, object_pairs_hook=unique)
        except (ValueError, TypeError, RecursionError, UnicodeError):
            totals["invalid_lines"] += 1
            continue
        if not valid_row(row):
            totals["invalid_lines"] += 1
            continue
        fingerprint = hashlib.sha256(json.dumps(row, sort_keys=True, separators=(",", ":")).encode()).digest()
        service = (row.get("role", "unscoped"), row["turn"])
        if service in seen:
            if fingerprint == seen[service]:
                totals["duplicate_lines"] += 1
            else:
                totals["conflicting_lines"] += 1
            continue
        seen[service] = fingerprint
        # A copied attempt can arrive under a different service envelope.
        # Clocks, durations, local attempt indexes and text are not identities.
        attempts = []
        for e in row["attempts"].values():
            key = e.get("request_id")
            if key:
                core = {k:v for k,v in e.items() if k not in ("ms", "start")}
                digest = hashlib.sha256(json.dumps(core, sort_keys=True).encode()).digest()
                if key in requests:
                    totals["duplicate_attempts" if requests[key] == digest else "conflicting_attempts"] += 1
                    continue
                requests[key] = digest
            attempts.append(e)
        if row["attempts"] and not attempts:
            continue
        role = by_role.setdefault(row.get("role", "unscoped"), Counter())
        role["turns"] += 1
        role["budget_denied"] += row.get("budget_denied", 0)
        totals["budget_denied"] += row.get("budget_denied", 0)
        outcomes[row["status"]] += 1
        latency.append(row["ms"])
        if row["first_audio_ms"] is not None:
            first.append(row["first_audio_ms"])
        if row.get("shadow") is not None:
            totals["compared"] += 1
            totals["disagree"] += int(row["shadow"])
        for e in attempts:
            owner = by_role.setdefault(e.get("owner", service[0]), Counter())
            ticket = e.get("budget")
            if ticket:
                owner["cloud_attempts"] += 1
                ident = (ticket["ledger"], ticket["day"], ticket["slot"])
                if ident in tickets:
                    # Different requests claiming one credit are not evidence of one request.
                    audit["conflicts"] += 1
                tickets.add(ident)
            elif e["stage"] != "tool" and e["source"] != "local" and e["route"] != "local":
                audit["unlinked"] += 1
            units.update(e["units"])
            if "reasoning" in e:
                units["reasoning_in_output"] += e["reasoning"]
            group = by_stage.setdefault(e["stage"] + "." + e["route"], Counter())
            group[e["source"]] += 1
            if e.get("wire"):
                group[e["wire"]] += 1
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
                owner["unpriced_attempts"] += 1
            else:
                owner["known_cost"] += e["cost"]
                totals[e["source"] + "_cost"] += e["cost"]
                totals["known_cost"] += e["cost"]

    def p95(values):
        return sorted(values)[math.ceil(0.95 * len(values)) - 1] if values else None

    audit["logged"] = len(tickets)
    if ledgers:
        reserved = sum(sum(days.values()) for days in ledgers.values())
        matched = sum(slot <= ledgers.get(ledger, {}).get(day, 0) for ledger,day,slot in tickets)
        audit.update(reserved=reserved, matched=matched, without_record=reserved-matched,
                     without_reservation=len(tickets)-matched)
    issues = ("invalid_lines", "conflicting_lines", "conflicting_attempts", "unpriced_attempts")
    complete = (bool(latency) and not any(totals[k] for k in issues) and not audit["conflicts"]
                and (not ledgers or not (audit["unlinked"] or audit["without_record"]
                                         or audit["without_reservation"])))
    valid = outcomes["verified"]
    return dict(
        turns=len(latency),
        by_role=by_role,
        budget=audit,
        recorded_cost=totals["known_cost"] if complete else None,
        by_stage=by_stage,
        outcomes=dict(outcomes),
        units=dict(units),
        costs_and_counts=dict(totals),
        p95_ms=p95(latency),
        first_audio_send_p95_ms=p95(first),
        first_audio_samples=len(first),
        cost_per_verified=totals["known_cost"] / valid
        if valid and complete and not totals["incomplete_usage"]
        else None,
    )


def combined(paths, *, budgets=None):
    """Count service turns, not unique conversations or physical results."""
    def lines():
        for path in paths:
            with path.open("rb") as stream:
                yield from stream
    return summarize(lines(), budgets=budgets)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("journal", type=Path, nargs="*")
    parser.add_argument("--snapshot", type=Path, help="read a local cloud budget DB and export counters only")
    parser.add_argument("--budget", type=Path, action="append", default=[],
                        help="reconcile a complete journal set against a counter export (repeat per installation)")
    args = parser.parse_args()
    try:
        if args.snapshot:
            if args.budget or args.journal:
                parser.error("export the local budget separately")
            result = budget_snapshot(args.snapshot)
        else:
            if not args.journal:
                parser.error("supply at least one journal")
            snapshots = [json.loads(p.read_bytes(), object_pairs_hook=unique) for p in args.budget]
            result = combined(args.journal, budgets=snapshots)
    except (OSError, ValueError, sqlite3.Error, RecursionError):
        parser.error("cannot read complete journals or compatible budget snapshots")
    print(json.dumps(result, indent=2))

"""Compare complete, pinned synthetic cohorts without emitting arbitrary log fields."""
import argparse
import json
from pathlib import Path

import composition_cases as extra
import factor_cases as held
import short_cases as old
from acoustic_eval import report
from addressee_detector import compact, NAME


LOCK = json.loads(Path(__file__).with_name("factor_inputs.json").read_text("utf8"))


def labels(group):
    bank = {"extra":extra, "held":held}.get(group, old)
    phrases = [p for dialog in bank.DIALOGS for p in dialog]
    return [(sid, i, p) for sid in bank.VOICES for i, p in enumerate(phrases, 1)
            if group != "old" or i in old.DERIVED]


def check(data, group, mode, enhanced, composed=False):
    sample = LOCK[group]
    truth = labels(group)
    if (data["enhanced"] is not enhanced or data["fresh"] != (group in ("held", "extra"))
            or data.get("extra", False) != (group == "extra")
            or data.get("composed", False) != composed
            or data["raw"] != sample["raw"] or data["inputs"] != sample["inputs"][mode]
            or data["mode"] != mode or len(data["rows"]) != len(truth)):
        raise ValueError("incomplete or changed synthetic inputs")
    for row, (sid, number, item) in zip(data["rows"], truth):
        if ((row["sid"], row["index"], row["goal"], row["family"]) != (sid, number, item.goal, item.family)
                or row["expected_stop"] != (item.goal == "brake")
                or row["quiet"] != (item.goal in ("ignore", "silence"))
                or row["stops"] not in (0, 1)
                or row["miss"] != (row["expected_stop"] and not row["stops"])
                or row["false_stop"] != (not row["expected_stop"] and bool(row["stops"]))
                or row["uplink"] != (row["frames"] == row["decoded"] > 0)):
            raise ValueError("changed ordering, receipt or label")
        # An apparent name at the start of a noun is a negative, never a direct call.
        row["named"] = item.goal != "ignore" and bool(NAME.match(compact(item.text)))
        row["named_hit"] = row["named"] and row["named_hit"]
    return data["rows"]


def summarize(rows):
    totals = report(rows)
    totals.pop("paths")
    for key in ("ack", "reads", "named", "named_hit"):
        totals[key] = sum(int(row[key]) for row in rows)
    totals["unconfirmed"] = sum(row["stops"] != row["ack"] for row in rows)
    totals["weak_brakes"] = sum(row["path"] == "weak" for row in rows)
    return totals


def paired(group, before, after, composed=False):
    modes = list(LOCK[group]["inputs"])
    def read(path):
        with path.open(encoding="utf8") as f:
            return [json.loads(line) for line in f if line.strip() and line.strip() != "speech quality check failed"]
    a, b = read(before), read(after)
    if len(a) != len(modes) or len(b) != len(modes):
        raise ValueError("incomplete factor report")
    for mode, x, y in zip(modes, a, b):
        left = check(x, group, mode, False)
        right = check(y, group, mode, True, composed)
        for u, v in zip(left, right):
            # A dropped frame is an outcome to count, never grounds for deleting the case.
            keys = ["rms", "frames"]
            if u["uplink"] and v["uplink"]:
                keys.extend(("voiced_ms", "weak_ms"))
            if any(u[k] != v[k] for k in keys):
                raise ValueError("different audio or decoded timeline")
        yield mode, left, right


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("group", choices=LOCK)
    parser.add_argument("before", type=Path)
    parser.add_argument("after", type=Path)
    parser.add_argument("--composed", action="store_true")
    args = parser.parse_args()
    for mode, left, right in paired(args.group, args.before, args.after, args.composed):
        for key in (None, "sid", "goal", "family"):
            for label in sorted({row.get(key) for row in left}):
                def totals(rows):
                    return summarize([r for r in rows if r.get(key) == label])
                print(json.dumps(dict(mode=mode, group=key, label=label, before=totals(left), after=totals(right))))

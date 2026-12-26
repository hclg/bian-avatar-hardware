"""Pair immutable inputs, recompute counts, export only aggregate and synthetic diagnostic data."""
import argparse
import csv
import json
from pathlib import Path
from statistics import median

import detection_cases as held
import short_cases as seen
from acoustic_eval import report, distribution
from addressee_detector import compact, NAME

TAGS = ("old-dry", "old-noise", "old-stress", "short-dry",
        "fresh-dry", "fresh-colored", "fresh-echo", "fresh-series")


def labels(tag):
    bank = held if tag.startswith("fresh-") else seen
    if tag == "fresh-series":
        return [(sid, 0, "ignore", "series", False) for sid in held.VOICES]
    phrases = [p for dialog in bank.DIALOGS for p in dialog]
    return [(sid, i, p.goal, p.family, p.goal != "ignore" and bool(NAME.match(compact(p.text))))
            for sid in bank.VOICES for i,p in enumerate(phrases, 1)
            if not tag.startswith("old-") or i in seen.DERIVED]


def check(tag, data, timed, fingerprints):
    truth = labels(tag)
    group, mode = tag.split("-")
    if (data["mode"] != mode or data["fresh"] != (group == "fresh")
            or data["full"] != (group == "short") or data["timed"] is not timed
            or [data["raw"], data["inputs"]] != fingerprints[tag] or len(data["rows"]) != len(truth)
            or (mode in ("colored","stress") and not data.get("load_cpu_s",0) > 0)):
        raise ValueError("changed source, missing records or configuration")
    for row, expected in zip(data["rows"], truth):
        brake = expected[2] == "brake"
        if (tuple(row[k] for k in ("sid","index","goal","family","named")) != expected
                or row["expected_stop"] != brake or row["quiet"] != (expected[2] in ("ignore","silence"))
                or row["stops"] not in (0,1) or row["miss"] != (brake and not row["stops"])
                or row["false_stop"] != (not brake and row["stops"] == 1)
                or row["uplink"] != (row["decoded"] == row["frames"] > 0)
                or (row["keyword"] != "off") != timed):
            raise ValueError("changed labels or inconsistent observation")


def count(tag, data, key, label, rows):
    counts = report(rows)
    counts.pop("paths")
    counts["detector_ms"] = distribution(r["detector_ms"] for r in rows if data["timed"])
    result = dict(group=tag, version="timed" if data["timed"] else "base", by=key, item=label)
    for field, value in counts.items():
        if isinstance(value, dict):
            result.update({field+"_"+suffix:value.get(suffix) for suffix in ("n","p50","p95","max")})
        else:
            result[field] = value
    for col in ("named","named_hit","name_view","name_false","ack","reads","frames",
                "received","sample_count","clipped"):
        result[col] = sum(int(r[col]) for r in rows)
    for col in ("mix_db","noise_db","decoded_db"):
        points = [r[col] for r in rows if r[col] is not None]
        for func in (min,median,max):
            result[col+"_"+func.__name__] = round(func(points),2) if points else None
    result.update(unconfirmed=sum(r["stops"] != r["ack"] for r in rows),
                  live_stop=sum(r["path"] == "keyword" for r in rows),
                  keyword_miss=sum(r["expected_stop"] and r["keyword"] != "stop" for r in rows)
                      if data["timed"] else None,
                  keyword_false=sum(not r["expected_stop"] and r["keyword"] == "stop" for r in rows)
                      if data["timed"] else None)
    for k in ("ready_s","cpu_s","load_cpu_s","wall_s","peak_mib"):
        result[k] = data.get(k) if key == "all" else None
    result["audit_cpu_s"] = round(sum(r["audit_s"] for r in rows),2)
    return result


def trace(tag, data, r):
    d = dict(group=tag, version="timed" if data["timed"] else "base")
    for key in ("sid","index","goal","family","frames","received","decoded","gain","rms",
                "clipped","noise_db","mix_db","decoded_db","voiced_ms","weak_ms","segment",
                "split_turn","exact","raw_address_ok","ok","effective","named","named_hit",
                "name_view","name_false","miss","false_stop","false_reply","effects","stops",
                "ack","reads","path","keyword","detector_ms","asr_ms","first_ms","stop_ms","complete_ms"):
        d[key] = r.get(key)
    d["live"] = "|".join(r["live"])
    d["time_ms"] = "|".join(" ".join(map(str,v)) for v in r["spans"])
    for k in ("primary","open","ctc_offline","reason","qualified"):
        d[k] = r["trace"].get(k)
    return d


def read(paths):
    return [json.loads(line) for path in paths for line in path.read_text("utf8").splitlines()
            if line.strip() and line.strip() != "speech quality check failed"]


def compare(before, after):
    fingerprints = json.loads(Path(__file__).with_name("detection_inputs.json").read_text("utf8"))
    summary, detail = [], []
    for tag, a,b in zip(TAGS,before,after,strict=True):
        check(tag,a,False,fingerprints)
        check(tag,b,True,fingerprints)
        for u,v in zip(a["rows"], b["rows"]):
            if any(u[k]!=v[k] for k in ("rms","frames","mix_db","decoded_db","clipped")):
                raise ValueError("different signal")
        for data in a,b:
            rows = data["rows"]
            summary.append(count(tag,data,"all","all",rows))
            for key in ("sid","goal","family"):
                for value in sorted({r[key] for r in rows}):
                    summary.append(count(tag,data,key,value,[r for r in rows if r[key]==value]))
            detail.extend(trace(tag,data,r) for r in rows)
    return summary, detail


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    for side in ("before","after"):
        parser.add_argument("--"+side, nargs="+", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    sets = compare(read(args.before), read(args.after))
    args.output.mkdir(exist_ok=False)
    for name, rows in zip(("summary","trace"),sets):
        with (args.output/("detection-"+name+".csv")).open("w",encoding="utf8",newline="") as f:
            writer = csv.DictWriter(f,fieldnames=list(rows[0]),lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows)
    print("paired inputs checked, see strict scores and failures in CSV")

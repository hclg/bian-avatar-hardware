"""Pair multi-process runs. Closed fields only. Never turn quality failures into a pass."""
import argparse
import csv
import json
import math
from pathlib import Path

import clock_eval
import clock_compare as compare
from bian_phase import TRIGGERS, distribution
from flow_compare import read

# Frozen 6decff6 waveform and encoder references for voice 76: brake / quiet.
WAVES = {
    1: (254,"e1a8cdb1e69d946bcbf9026487e29909ade0253672ef98dd8aa7788524f8018e",
        "7e46f84d9749d6db54a615dc48a407deec659828d231b21ee1f1e51b4ea19799"),
    2: (368,"99e9c4287eec559c2c786e8a54f5cd08e4e20da7e3ed5579281a799d64dd26b3",
        "83cf1a25840c6469c29f99661462ed8a7be108e01253805d6956589d535afdc0"),
}
METRICS = {"wall_s","gateway_cpu_s","sample_peak_mib","max_threads","native_threads","affinity_count",
           "cpu_budget","pauses","paused_s","longest_pause_ms","cycles","strict_exit"}


def positive(value):
    return type(value) in (int,float) and math.isfinite(value) and 0<=value<10**10


def resources(root):
    values = json.loads((root/"usage.json").read_text())
    if (set(values)!=METRICS or not all(map(positive,values.values()))
            or values["native_threads"]!=1 or values["cpu_budget"]!=1
            or values["strict_exit"] not in (0,1) or values["affinity_count"] not in (0,1)
            or type(values["cycles"]) is not int or not 1<=values["cycles"]<=10
            or not 0<values["wall_s"] or not 0<values["sample_peak_mib"]):
        raise ValueError("incomplete supervision")
    return values


def validate(record,i,scenario,isolated):
    group = 2 if scenario=="quiet" else 1
    if (record["layout"]!="split" or record["isolated_stop"] is not isolated
            or record["barge_primary"] is not True or record["scenario"]!=scenario
            or record["session"]!=i or record["frames"]!=record["received"]
            or record["received"]!=record["decoded"]
            or (record["frames"],record["pcm"],record["opus"])!=WAVES[group]):
        raise ValueError("unexpected replay or incomplete audio")
    load = record.get("load")
    if scenario!="focus":
        if not load or type(load["passes"]) is not int or load["passes"]<=0 or not positive(load["cpu_s"]):
            raise ValueError("no ordinary inference pressure")
    elif load is not None:
        raise ValueError("control must be unloaded")
    rows = record["rows"]
    for j,(row,fixture) in enumerate(zip(rows,compare.phase.flow_cases.FLOWS[group],strict=True)):
        compare.phase.labels(row,fixture,76,group,j)
        requests = [f for stage,f,_,_ in row["stages"] if stage=="stop_request"]
        completions = [f for stage,f,_,_ in row["stages"] if stage in ("ack_ok","ack_unknown")]
        causes = [f for stage,f,_,_ in row["stages"] if stage in TRIGGERS]
        if (row["effects"] or len(requests)>1 or requests!=completions or requests!=causes
                or scenario=="late" and row["ack"]):
            raise ValueError("unexpected action, unmatched control or late success")
    if (record["acks"]!=sum(row["ack"] for row in rows)
            or sum(r["listening_frames"]+r["barge_frames"] for r in rows)!=record["frames"]
            or sum(r["stops"] for r in rows)!=sum(r["by_source"] for r in rows)):
        raise ValueError("inconsistent counts")
    # Performs independent seq / frame / device matching and local RTT conversion.
    list(compare.trace(scenario,i,record))
    compare.stream(scenario,i,record)


def intervals(rows,start,end,require=None):
    """Do not subtract different phrases, frames or process clocks."""
    for row in rows:
        grouped = {}
        for key,first,_,stamp in row["stages"]:
            if key in (start,end,require):
                d = grouped.setdefault(first,{})
                if key in d or not positive(stamp):
                    raise ValueError("ambiguous stage")
                d[key] = stamp
        for d in grouped.values():
            if require and require not in d:
                continue
            if end not in d and not require:
                continue  # cancelled before dequeue
            if end not in d or start not in d or d[start]>d[end]:
                raise ValueError("unmatched stage")
            yield round(d[end]-d[start],2)


def summarize(mode,category,records):
    rows = [r for record in records for r in record["rows"]]
    result = compare.phase.summarize(mode,rows,records)
    result["group"] = category
    result["passes"] = sum(r.get("load",{}).get("passes",0) for r in records)
    result["load_cpu_s"] = round(sum(r.get("load",{}).get("cpu_s",0) for r in records),3)
    result["monitor_depth"] = max(r["gateway"]["queue"] for r in records)
    leases = [w for r in records for w in compare.waits(
        "separate-" if mode=="isolated" else "shared-",r["session"],r)]
    result["retired"] = sum(s=="natural_retired" for row in rows for s,*_ in row["stages"])
    result["incomplete_wait"] = sum(w["lock_ms"] is None for w in leases)
    primary = [s for r in records for s in r["gateway"]["locks"] if s[1]=="primary"]
    samples = {key:[w[key] for w in leases if w[key] is not None]
               for key in ("lock_ms","wait_us","overlap_us","thread_us","hold_us")}
    samples.update(queue_ms=intervals(rows,"queued","finish"),
                   primary_wait_us=(s[6] for s in primary),primary_hold_us=(s[8] for s in primary),
                   primary_cpu_us=(s[9] for s in primary),
                   primary_to_stop_ms=intervals(rows,"normal_done","stop_request","via_primary"))
    for key,values in samples.items():
        stats = distribution(values)
        for part in ("n","p50","p95","worst"):
            result[key+"_"+part] = stats.get(part)
    for value in result.values():
        if value not in (mode,category,"all",None) and not positive(value):
            raise ValueError("unexpected summary value")
    return result


def compare_runs(shared,isolated):
    total = []
    cohort = None
    for mode,root in (("shared",shared),("isolated",isolated)):
        metrics = resources(root)
        sweeps = metrics["cycles"]
        if cohort is not None and sweeps!=cohort:
            raise ValueError("unmatched run length")
        cohort = sweeps
        batches = {}
        data = read(root/"flows.jsonl")
        for i,(r,scenario) in enumerate(zip(data,clock_eval.endurance(sweeps),strict=True),1):
            validate(r,i,scenario,mode=="isolated")
            name = "start" if i==1 else "recovery" if i==len(data) else scenario
            batches.setdefault(name,[]).append(r)
        for name,records in batches.items():
            out = summarize(mode,name,records)
            out.update({"run_"+k:metrics[k] for k in sorted(METRICS)})
            total.append(out)
    return total


if __name__=="__main__":
    parser = argparse.ArgumentParser()
    for name in ("shared","isolated","output"):
        parser.add_argument(name,type=Path)
    args = parser.parse_args()
    rows = compare_runs(args.shared,args.isolated)
    with args.output.open("x",newline="",encoding="utf8") as f:
        writer = csv.DictWriter(f,fieldnames=rows[0],lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    print("Matched evidence only. Check strict_exit, missed and unconfirmed separately.")

"""Cross-check complete, ordered audio controls. Preserve both clocks, including misses."""
import argparse
import csv
from pathlib import Path

from acoustic_eval import distribution
from addressee_detector import NAME, compact
from flow_compare import digest, flows, read, totals
import flow_cases
import phase_cases


def labels(row,item,sid,number,index):
    named = item.goal!="ignore" and bool(NAME.match(compact(item.text)))
    if (row["sid"]!=sid or row["flow"]!=number or row["index"]!=index
            or row["family"]!=item.family or row["goal"]!=item.goal or row["named"]!=named
            or row["quiet"]!=(item.goal in ("ignore","silence"))
            or row["expected_stop"]!=(item.goal=="brake")
            or row["miss"]!=(row["expected_stop"] and not row["stops"])
            or row["false_stop"]!=(not row["expected_stop"] and bool(row["stops"]))
            or row["source_miss"]!=(row["expected_stop"] and not row["by_source"])
            or row["source_false"]!=(not row["expected_stop"] and bool(row["by_source"]))
            or row["by_source"]!=sum(stage=="stop_request" for stage,*_ in row["stages"])
            or row["ack"]!=sum(stage=="ack_ok" for stage,*_ in row["stages"])
            or bool(row["by_source"])!=("request_ms" in row) or bool(row["ack"])!=("ack_ms" in row)
            or row["ack"]>row["by_source"] or row["ack"] and row["ack_ms"]<row["request_ms"]):
        raise ValueError("changed label, missing stage or inconsistent result")


def inspect(records,bank,scenario,enabled,reference):
    truth = [(sid,i,items) for sid in bank.VOICES for i,items in enumerate(bank.FLOWS)
             if (scenario in ("full","held") or i==1) and (scenario!="stall" or sid==128)]
    result = []
    for record,(sid,number,items) in zip(records,truth,strict=True):
        if (record["barge_primary"] is not enabled or record["scenario"]!=scenario
                or (record["pcm"],record["opus"])!=reference[sid,number]
                or not record["frames"]==record["received"]==record["decoded"]):
            raise ValueError("mismatched audio, configuration or incomplete stream")
        rows = record["rows"]
        for i,(row,item) in enumerate(zip(rows,items,strict=True)):
            labels(row,item,sid,number,i)
        if (sum(r["by_source"] for r in rows)!=sum(r["stops"] for r in rows)
                or sum(r["ack"] for r in rows)!=record["acks"]
                or sum(r["barge_frames"]+r["listening_frames"] for r in rows)!=record["received"]
                or sum(r["playback_frames"] for r in rows)!=record["during_tts"]):
            raise ValueError("inconsistent WS counts")
        result.extend(rows)
    return result


def summarize(name,rows,records):
    out = totals(name,"continuous",rows)
    for k in ("source_miss","source_false","by_source","ack"):
        out[k] = sum(int(r[k]) for r in rows) if name!="legacy" else None
    out["crossed"] = sum(r.get("arrival_index",r["index"])!=r["index"] for r in rows) if name!="legacy" else None
    out["unconfirmed"] = sum(r["stops"] for r in rows)-sum(d["acks"] for d in records)
    for key in ("first_ms","stop_ms"):
        out[key+"_max"] = max((r[key] for r in rows if key in r),default=None)
    for key in ("request_ms","ack_ms","receipt_ms"):
        values = distribution(r[key] for r in rows if key in r)
        for k in ("n","p50","p95","max"):
            out[key+"_"+k] = values.get(k)
    out.update(frames=sum(d["frames"] for d in records),playback=sum(d["during_tts"] for d in records),
               max_skew_ms=max(d["skew_ms"] for d in records),
               cpu_s=round(sum(d["cpu_s"] for d in records),2),
               wall_s=round(sum(d["wall_s"] for d in records),2),
               peak_mib=max(d.get("peak_mib",0) for d in records) or None)
    return out


def observation(version,r):
    result = dict(version=version)
    result.update({k:r.get(k) for k in (
        "sid","flow","index","goal","named","named_hit","exact","raw_address_ok","ok","effective",
        "effects","miss","false_stop","false_reply","listening_frames","barge_frames","playback_frames",
        "send_late_ms","wire_ms","decode_ms","path","stops","stop_ms","source_miss","source_false",
        "by_source","arrival_index","request_ms","ack","ack_ms","receipt_ms")})
    marks = {}
    for stage,first,packet,t in r.get("stages",[]):
        marks.setdefault(stage,t)
    result["first_frame"] = next((v[1] for v in r.get("stages",[]) if v[0] in ("onset","overlap")),None)
    result["request_frame"] = next((v[2] for v in r.get("stages",[]) if v[0]=="stop_request"),None)
    result["echo"] = next((k for k in marks if k.startswith("echo_")),None)
    for k in ("onset","overlap","edge","queued","finish","guard_submit","guard_start",
              "natural_wait","natural_enter","natural_done","normal_start","normal_done",
              "play_view","view_stop","view_reject","guard_reject","cancel_playback",
              "cut_sent","stop_send","stop_sent","ack_ok","ack_unknown"):
        result[k] = marks.get(k)
    return result


def compare(args):
    legacy = read(args.legacy)
    baseline = flows(args.legacy)
    summary = legacy.pop()
    legacy[0]["peak_mib"] = summary["peak_mib"]
    digest("flow",legacy,("pcm","opus"))
    held = read(args.held)
    digest("phase",held,("pcm","opus"))
    reference = {(r["rows"][0]["sid"],r["rows"][0]["flow"]):(r["pcm"],r["opus"]) for r in legacy+held}
    runs = [("legacy",baseline,legacy)]
    groups = [(args.controls,False,("brakes","off","stall","shift")),
              (args.held,False,("held",)),(args.candidate,True,("full","held"))]
    if args.repeat:
        groups.append((args.repeat,True,("brakes",)))
    for path,enabled,scenarios in groups:
        dataset = read(path)
        if {r["scenario"] for r in dataset}!=set(scenarios):
            raise ValueError("missing or extra control")
        for scenario in scenarios:
            samples = [r for r in dataset if r["scenario"]==scenario]
            bank = phase_cases if scenario=="held" else flow_cases
            rows = inspect(samples,bank,scenario,enabled,reference)
            for row in rows:
                if row["ack"]:
                    row["receipt_ms"] = round(row["ack_ms"]-row["request_ms"],2)
            runs.append((("new-" if enabled else "base-")+scenario,rows,samples))
    summary = [summarize(name,rows,records) for name,rows,records in runs]
    trace = [observation(name,row) for name,rows,_ in runs for row in rows]
    for dest,rows in ((args.summary,summary),(args.trace,trace)):
        with dest.open("x",newline="",encoding="utf8") as file:
            writer = csv.DictWriter(file,fieldnames=list(rows[0]),lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows)


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--repeat",type=Path,help="additional independent replay of the original stop streams")
    for flag in ("legacy","controls","held","candidate","summary","trace"):
        parser.add_argument("--"+flag,type=Path,required=True)
    compare(parser.parse_args())

"""Pair frozen PHASES runs, keeping both counters and separate monotonic domains."""
import argparse
import csv
import math
from pathlib import Path

import phase_compare as phase
from bian_phase import STAGES, distribution, hub_report, summary

# Full and held are distinct cohorts. Every other control uses exactly the same
# 76 stop flow. Never pool repeated audio with the independent denominators.
SETS = {
    "original": ("shared","full held"),
    "prior": ("split","full held"),
    "shared": ("shared","full held focus slow off shift"),
    "split": ("split","full held focus slow congest late off shift"),
    "busy": ("split","busy focus"),
    "isolated": ("split","busy focus full held"),
}


def checked(values,n):
    if len(values)!=n or any(type(x) not in (float,int) or not math.isfinite(x) for x in values):
        raise ValueError("missing or invalid offset")
    return values


def match(record):
    """Associate writes by local frame and ordered seq, never by nearest timestamp."""
    g = record["gateway"]
    n = record["frames"]
    checked(record["device_skew"],n)
    checked(g["rx_offset"],n)
    writes = [(frame,first) for row in record["rows"]
              for key,first,frame,_ in row["stages"] if key=="stop_send"]
    # Stamps on different rows are relative to different utterances. Order by
    # the actual rx counter instead. Ambiguous writes in one packet fail closed.
    writes.sort()
    if len({frame for frame,_ in writes})!=len(writes):
        raise ValueError("ambiguous request order")
    pairs = {}
    for i,((frame,first),(seq,sent)) in enumerate(zip(writes,g["control"],strict=True),1):
        if frame!=sent or seq!=i or first in pairs or not 0<first<=frame<=n:
            raise ValueError("unmatched request")
        pairs[first] = [seq,frame,None,None]
    if record["layout"]=="split":
        checked(record["source"]["skew"],n)
        hub_report(record["hub"])
        for pair,(seq,frame,ms) in zip(pairs.values(),record["device"]["events"],strict=True):
            if seq!=pair[0] or not 0<=frame<=n or ms<0:
                raise ValueError("wrong device control")
            pair[2:] = [frame,ms]
    return pairs


def trace(version,session,record):
    rows = record["rows"]
    g = record.get("gateway",{})
    pairs = match(record) if g else {}
    if g and len(pairs)!=sum(r["by_source"] for r in rows):
        raise ValueError("incomplete stop path")
    cpu = dict(g.get("compute",[]))
    if any(k not in STAGES for row in rows for k,*_ in row["stages"]):
        raise ValueError("unknown timing stage")
    for r in rows:
        if r["ack"]:
            r["receipt_ms"] = round(r["ack_ms"]-r["request_ms"],2)
        data = phase.observation(version,r)
        first = data["first_frame"]
        sid = next((f for k,f,_,_ in r["stages"] if k=="stop_send"),None)
        seq,sent,latest,ack = pairs.get(sid,[None]*4)
        if sid and g and sid!=first:
            raise ValueError("source does not match first voiced frame")
        if data["path"] not in (None,"stream","natural","primary","barge_primary","spectral",
                                "open_zh","named_brake","keyword","ctc_offline","weak","residual"):
            raise ValueError("unrecognized stop path")
        if r["status"] not in ("no_segment","ignored","replied","failed","verified","accepted",
                               "cancelled","denied","unavailable"):
            raise ValueError("unknown result")
        data.update(session=session,seq=seq,send_frame=sent,device_ack_frame=latest,device_reply_ms=ack,
                    status=r["status"],reads=r["reads"],reply_packets=r["packets"],events=r["events"],
                    unknown=any(k=="ack_unknown" for k,*_ in r["stages"]),
                    natural_cpu_us=cpu.get(first),natural_result=next(
                        (key for key,*_ in r["stages"] if key in
                         ("natural_stop","natural_reject","natural_silence","natural_error")),None))
        for label,begin,end in (("lock_ms","natural_wait","natural_enter"),
                                ("natural_ms","natural_enter","natural_done"),
                                ("queue_ms","queued","finish")):
            a,b = data.get(begin),data.get(end)
            data[label] = round(b-a,2) if a is not None and b is not None else None
        yield data


def stream(version,session,record):
    g = record.get("gateway",{})
    device = record.get("device",{})
    hub = record.get("hub",{})
    source = record.get("source",{})
    row = record["rows"][0]
    out = dict(version=version,session=session,sid=row["sid"],flow=row["flow"],
               frames=record["frames"],decoded=record["decoded"],ready_ms=record.get("ready_ms"),
               gateway_cpu_s=record["cpu_s"],peak_mib=record.get("peak_mib"),
               release_bound_ms=record.get("bracket_ms"),device_queue=device.get("queue"),
               monitor_queue=g.get("queue"),hub_pending=hub.get("max_pending"),
               device_skew_max=record["skew_ms"])
    for label,metric in (
            ("producer_late",distribution(source.get("skew",[]))),
            ("device_late",distribution(record.get("device_skew",[]))),
            ("rx_offset",distribution(g.get("rx_offset",[]))),
            ("producer_loop",source.get("loop")),("device_loop",device.get("loop")),
            ("gateway_loop",g.get("loop")),("hub_loop",hub.get("loop")),
            ("hub_dispatch",hub.get("dispatch")),("hub_control",hub.get("control"))):
        if metric and label not in ("producer_late","device_late","rx_offset"):
            summary(metric)
        for part in ("n","p50","p95","worst"):
            out[label+"_"+part] = (metric or {}).get(part)
    return out


def compare(args):
    totals,details,streams = [],[],[]
    reference = {}
    for version,(layout,names) in SETS.items():
        data = phase.read(getattr(args,version))
        index = 0
        for scenario in names.split():
            full = scenario in ("full","held")
            bank = phase.phase_cases if scenario=="held" else phase.flow_cases
            expected = [(s,i,items) for s in bank.VOICES for i,items in enumerate(bank.FLOWS)
                        if full or (s,i)==(76,1)]
            records = data[index:index+len(expected)]
            if full:
                phase.digest("phase" if scenario=="held" else "flow",records,("pcm","opus"))
            key = version+"-"+scenario
            rows = []
            for record,(s,i,items) in zip(records,expected,strict=True):
                index += 1
                if (record["scenario"]!=scenario or record["barge_primary"] is not True
                        or not record["received"]==record["decoded"]==record["frames"]
                        or record.get("isolated_stop",False) is not (version=="isolated")
                        or version!="original" and (record["layout"]!=layout or record["session"]!=index)):
                    raise ValueError("wrong cohort, configuration or frame loss")
                pair = (record["pcm"],record["opus"])
                if reference.setdefault((s,i),pair)!=pair:
                    raise ValueError("unmatched audio")
                for j,(r,item) in enumerate(zip(record["rows"],items,strict=True)):
                    phase.labels(r,item,s,i,j)
                if (record["acks"]!=sum(r["ack"] for r in record["rows"])
                        or sum(r["by_source"]-r["stops"] for r in record["rows"])
                        or sum(r["barge_frames"]+r["listening_frames"] for r in record["rows"])!=record["frames"]):
                    raise ValueError("inconsistent receipt or frame counts")
                streams.append(stream(key,index,record))
                details.extend(trace(key,index,record))
                rows.extend(record["rows"])
            result = phase.summarize(key,rows,records)
            result.update(missing_reply=sum(not r["packets"] for r in rows if r["goal"] in ("greeting","status")),
                          wrong_reply=sum(bool(r["packets"]) and not r["ok"] for r in rows
                                          if r["goal"] in ("greeting","status")))
            totals.append(result)
        if index!=len(data):
            raise ValueError("unexpected streams")
    args.output.mkdir(exist_ok=False)
    for name,rows in (("summary",totals),("streams",streams),("turns",details)):
        with (args.output/("clock-"+name+".csv")).open("x",newline="",encoding="utf8") as f:
            writer = csv.DictWriter(f,fieldnames=list(rows[0]),lineterminator="\n")
            writer.writeheader()
            for row in rows:
                for column,value in row.items():
                    if column not in ("version","goal","path","echo","natural_result","group","sid","status"):
                        if value is not None and (type(value) not in (float,int,bool)
                                                  or not math.isfinite(value)):
                            raise ValueError("non-numeric timing field")
                writer.writerow(row)
    print("Matched cohorts and clocks only. No speech or physical safety pass.")


if __name__=="__main__":
    parser = argparse.ArgumentParser()
    for flag in (*SETS,"output"):
        parser.add_argument("--"+flag,type=Path,required=True)
    compare(parser.parse_args())

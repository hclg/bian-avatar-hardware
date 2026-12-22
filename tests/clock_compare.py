"""Pair frozen PHASES runs, keeping both counters and separate monotonic domains."""
import argparse
import csv
import math
from pathlib import Path

import phase_compare as phase
from bian_phase import STAGES, TRIGGERS, decoder_summary, distribution, hub_report, summary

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


EXPERIMENT = {
    "before": ("split","full held busy congest slow"),
    "after": ("split","full held busy congest slow"),
    "separate": ("split","busy focus"),
    "baseline": ("split","busy focus"),
    "current": ("split","busy focus"),
}


def ownership(report,separate):
    """Completed passes only. Frame numbers are scoped to a single connection."""
    decoder_summary(report)
    leases = {}
    for kind,stage,first,prior,other,depth,wait,overlap,wall,cpu,inspect,offset in report["locks"]:
        if stage!="natural":
            continue
        if (first in leases or first<=0 or kind!=("isolated" if separate else "shared")
                or (separate and prior not in ("free","natural"))):
            raise ValueError("ambiguous owner or incorrect session")
        # Same-connection owner only. Depending on the scheduling of a snapshot
        # its completed sample may not yet have been appended. Leave that blank.
        held = [r for r in report["locks"] if other and r[0]==kind and r[1]==prior and r[2]==other
                and abs((r[11]+r[6]+r[8])-(offset+inspect+overlap))<=3]
        if len(held)>1:
            raise ValueError("ambiguous holder timing")
        leases[first] = dict(owner_wall_us=held[0][8] if held else None,
                             owner_cpu_us=held[0][9] if held else None,prior=prior,prior_frame=other,depth=depth,wait_us=wait,
                             overlap_us=overlap,hold_us=wall,thread_us=cpu,inspect_us=inspect,
                             begin_us=offset)
    return leases


def waits(version,session,record):
    """One row per decoder invocation, including multiple segments within one utterance."""
    old = version.startswith(("before-","baseline-"))
    owners = {} if old else ownership(record["gateway"],version.startswith("separate-"))
    visited = set()
    for row in record["rows"]:
        marks = {}
        for stage,first,_,stamp in row["stages"]:
            if stage not in ("natural_wait","natural_enter","natural_done"):
                continue
            turn = marks.setdefault(first,{})
            if stage in turn or first in visited or not 0<first<=record["frames"]:
                raise ValueError("ambiguous decoder segment")
            turn[stage] = stamp
        for first,t in marks.items():
            visited.add(first)
            sample = owners.pop(first,{})
            begin = t.get("natural_wait")
            end = t.get("natural_enter")
            if (begin is None or (end is not None and end<begin)
                    or (sample and end is None)
                    or (not old and "natural_done" in t and end is not None and not sample)):
                raise ValueError("inconsistent decoder events")
            entry = dict(version=version,session=session,sid=row["sid"],flow=row["flow"],
                         index=row["index"],frame=first,begin_ms=begin,enter_ms=end,
                         lock_ms=round(end-begin,2) if end is not None else None)
            for metric in ("prior","prior_frame","depth","wait_us","overlap_us","hold_us",
                           "thread_us","inspect_us","begin_us","owner_wall_us","owner_cpu_us"):
                entry[metric] = sample.get(metric)
            yield entry
    if owners:
        raise ValueError("unmatched decoder frame")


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
        if data["path"] is not None and "via_"+data["path"] not in TRIGGERS:
            raise ValueError("unrecognized stop path")
        if r["status"] not in ("no_segment","ignored","replied","failed","verified","accepted",
                               "cancelled","denied","unavailable"):
            raise ValueError("unknown result")
        data.update(session=session,seq=seq,send_frame=sent,device_ack_frame=latest,device_reply_ms=ack,
                    status=r["status"],reads=r["reads"],reply_packets=r["packets"],events=r["events"],
                    unknown=any(k=="ack_unknown" for k,*_ in r["stages"]),
                    natural_cpu_us=cpu.get(first),natural_result=next(
                        (key for key,*_ in r["stages"] if key in
                         ("natural_stop","natural_reject","natural_silence","natural_error","natural_retired")),None))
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


def compare(args,sets=SETS):
    locks = sets is EXPERIMENT
    totals,details,streams,passes = [],[],[],[]
    reference = {}
    for version,(layout,names) in sets.items():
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
            offset = len(passes)
            for record,(s,i,items) in zip(records,expected,strict=True):
                index += 1
                if (record["scenario"]!=scenario or record["barge_primary"] is not True
                        or not record["received"]==record["decoded"]==record["frames"]
                        or record.get("isolated_stop",False) is not (version in ("isolated","separate"))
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
                if locks:
                    passes.extend(waits(key,index,record))
                for detail,row in zip(trace(key,index,record),record["rows"],strict=True):
                    if locks:
                        sources = [(k,f) for k,f,_,_ in row["stages"] if k in TRIGGERS]
                        if len(sources)>1 or sources and (sources[0][1]!=detail["first_frame"]
                                                         or not row["by_source"]):
                            raise ValueError("ambiguous trigger")
                        detail["trigger"] = sources[0][0] if sources else None
                    details.append(detail)
                rows.extend(record["rows"])
            result = phase.summarize(key,rows,records)
            result.update(missing_reply=sum(not r["packets"] for r in rows if r["goal"] in ("greeting","status")),
                          wrong_reply=sum(bool(r["packets"]) and not r["ok"] for r in rows
                                          if r["goal"] in ("greeting","status")))
            if locks:
                for field in ("lock_ms","wait_us","overlap_us","hold_us","thread_us","inspect_us"):
                    stats = distribution(r[field] for r in passes[offset:] if r[field] is not None)
                    for part in ("n","p50","p95","worst"):
                        result[field+"_"+part] = stats.get(part)
                result["contended"] = (None if version in ("before","baseline") else
                                       sum(bool(r["overlap_us"]) for r in passes[offset:]))
            totals.append(result)
        if index!=len(data):
            raise ValueError("unexpected streams")
    args.output.mkdir(exist_ok=False)
    tables = [("summary",totals),("streams",streams),("turns",details)]
    if locks:
        tables.append(("passes",passes))
    for name,rows in tables:
        with (args.output/(("lock-" if locks else "clock-")+name+".csv")).open("x",newline="",encoding="utf8") as f:
            writer = csv.DictWriter(f,fieldnames=list(rows[0]),lineterminator="\n")
            writer.writeheader()
            for row in rows:
                for column,value in row.items():
                    if column not in ("version","goal","path","echo","natural_result","group","sid","status","prior","trigger"):
                        if value is not None and (type(value) not in (float,int,bool)
                                                  or not math.isfinite(value)):
                            raise ValueError("non-numeric timing field")
                writer.writerow(row)
    print("Matched cohorts and clocks only. No speech or physical safety pass.")


if __name__=="__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--ownership",action="store_true",help="paired shared and separate decoder controls")
    sets = EXPERIMENT if parser.parse_known_args()[0].ownership else SETS
    for flag in (*sets,"output"):
        parser.add_argument("--"+flag,type=Path,required=True)
    compare(parser.parse_args(),sets)

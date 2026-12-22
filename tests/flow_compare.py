"""Verify identical ordered inputs across decoders. Export no audio, transcript or reply."""
import argparse
import csv
import hashlib
import json
from pathlib import Path

import flow_cases as held
from detection_compare import labels
from acoustic_eval import distribution
from addressee_detector import compact, NAME

LOCK = json.loads(Path(__file__).with_name("flow_inputs.json").read_text())


def digest(group, rows, keys):
    h = hashlib.sha256()
    for row in rows:
        for k in keys:
            if len(row[k])!=64:
                raise ValueError("invalid fingerprint")
            h.update(bytes.fromhex(row[k]))
    if h.hexdigest()!=LOCK[group]:
        raise ValueError("changed waveforms or order: "+group)


def read(file):
    with file.open(encoding="utf8") as f:
        return [json.loads(l) for l in f if l.strip()]


def check(row, expected):
    if tuple(row[k] for k in ("sid","index","goal","family","named"))!=expected:
        raise ValueError("changed label or order")
    brake, quiet = expected[2]=="brake", expected[2] in ("silence","ignore")
    if (row["expected_stop"]!=brake or row["quiet"]!=quiet or row["stops"] not in (0,1)
            or row["miss"]!=(brake and not row["stops"])
            or row["false_stop"]!=(not brake and bool(row["stops"]))
            or row["named_hit"] and not row["named"]
            or row["false_reply"] and not quiet or quiet and row["packets"] and not row["false_reply"]):
        raise ValueError("inconsistent observation")


def flows(file):
    records = read(file)
    summary = records.pop()
    digest("flow",records,("pcm","opus"))
    truth = [(s,i,items) for s in held.VOICES for i,items in enumerate(held.FLOWS)]
    results = []
    for stream,(sid,i,items) in zip(records,truth,strict=True):
        rows = stream["rows"]
        if any("barge_frames" in r for r in rows) and (
                sum(r["barge_frames"]+r["listening_frames"] for r in rows)!=stream["received"]
                or sum(r["playback_frames"] for r in rows)!=stream["during_tts"]):
            raise ValueError("incomplete ingress trace")
        if (not stream["confirmed"] or stream["frames"]!=stream["decoded"]
                or stream["frames"]!=stream["received"] or stream["acks"]!=sum(r["stops"] for r in rows)):
            raise ValueError("missing frames or acknowledgments")
        for j,(row,item) in enumerate(zip(rows,items,strict=True)):
            named = item.goal!="ignore" and bool(NAME.match(compact(item.text)))
            check(row,(sid,j,item.goal,item.family,named))
            if row["flow"]!=i:
                raise ValueError("changed stream order")
            results.append(row)
    if len(results)!=summary["n"] or any(summary[k]!=sum(r[k] for r in results) for k in
            ("ok","effective","effects","miss","false_stop","false_reply","stops","exact")):
        raise ValueError("inconsistent flow counts")
    return results


def isolated(file, reference):
    header,*rows = read(file)
    if header!={"keys":83,"source_hz":8000}:
        raise ValueError("changed voice or KWS")
    bank = dict(public=[(0,i,"brake" if i==1 else "ignore","isolated",False) for i in range(1,10)],
                control=[(s,i,"brake","control",False) for s in (7,27,12) for i in range(1,11)],
                known=labels("fresh-dry"))
    truth = [(group,label) for group,items in bank.items() for label in items]
    for row,ref,(group,label) in zip(rows,reference,truth,strict=True):
        check(row,label)
        if (row["group"]!=group or ref["brake"]!=row["expected_stop"]
                or any(row[k]!=ref[k] for k in ("group","sid","index","raw","encoded"))
                or row["ref"]!=ref["quant"] or row["ref"]!=row["frame_ref"] or ref["ref"]!=ref["frame"]
                or row["verdict"]!=row["whole"] or ref["policy"]!=ref["whole"]
                or row["ack"]!=row["stops"] or row["frames"]!=row["decoded"]
                or row["frames"]!=row["received"]):
            raise ValueError("mismatched decoder, input or transport")
        row.update(fp=ref["policy"],fp_ref=ref["ref"])
    groups = {group:[r for r in rows if r["group"]==group] for group in bank}
    for group,items in groups.items():
        digest(group,items,("raw","encoded"))
    return groups


def totals(version,group,rows,sid="all"):
    out = dict(version=version,group=group,sid=sid,n=len(rows))
    for k in ("expected_stop","miss","false_stop","quiet","false_reply","named","named_hit",
              "effects","exact","raw_address_ok","ok","effective","stops"):
        out[k] = sum(int(r[k]) for r in rows)
    for goal in ("greeting","status"):
        items = [r for r in rows if r["goal"]==goal]
        out[goal] = len(items)
        out[goal+"_ok"] = sum(r["ok"] for r in items)
    for key in ("first_ms","stop_ms"):
        values = distribution(r[key] for r in rows if key in r)
        for k in ("n","p50","p95"):
            out[key+"_"+k] = values.get(k)
    return out


def compare(args):
    reference = read(args.float_log)
    scores, trace = [],[]
    runs = [("base",args.before),("candidate",args.after)]
    if args.repeat:
        runs.append(("separate",(None,args.repeat)))
    for version,(native,flow) in runs:
        data = isolated(native,reference) if native else {}
        data["flow"] = flows(flow)
        for key,rows in data.items():
            scores.append(totals(version,key,rows))
            if key!="public":
                for sid in sorted({r["sid"] for r in rows}):
                    scores.append(totals(version,key,[r for r in rows if r["sid"]==sid],sid))
            for row in rows:
                if version=="candidate" and row.get("hits")!=row.get("whole_hits"):
                    raise ValueError("chunk-dependent candidate trace")
                item = dict(version=version, group=key)
                item.update({k:row.get(k) for k in ("sid","flow","index","goal","family","events","status",
                       "address","intent","stops","effects","reads","miss","false_stop","false_reply",
                       "named","named_hit","path","listening_frames","barge_frames","playback_frames","max_late_ms",
                       "exact","raw_address_ok","ok","effective","stop_ms","first_ms","verdict","fp")})
                item["reason"] = row.get("trace",{}).get("reason")
                item["views_ms"] = "|".join(h[0]+"/"+"/".join(map(str,h[1])) if h else "_"
                                           for h in row.get("hits",()))
                # Candidate vocabulary events only. No raw source text or model transcripts.
                for k in ("before","ref","short_tail","padded","lead","fp_ref"):
                    item[k] = "|".join(row.get(k,()))
                trace.append(item)
    for dest,rows in ((args.summary,scores),(args.trace,trace)):
        with dest.open("x",encoding="utf8",newline="") as f:
            writer = csv.DictWriter(f,fieldnames=list(rows[0]),lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows)


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--repeat",type=Path,help="additional uninterrupted run, never replaces the first")
    for flag in ("before","after"):
        parser.add_argument("--"+flag,nargs=2,type=Path,required=True,metavar=("NATIVE","FLOW"))
    for flag in ("float-log","summary","trace"):
        parser.add_argument("--"+flag,type=Path,required=True)
    compare(parser.parse_args())

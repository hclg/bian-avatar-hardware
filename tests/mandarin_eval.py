"""Offline FLEURS speech audit. Aggregate counters only, no sentence or speaker output."""
from collections import Counter
import asyncio
import hashlib
import json
from pathlib import Path
import re
import struct
import tarfile
import time

from aiohttp.test_utils import TestClient, TestServer
from acoustic_cases import Phrase
import clock_eval as clock

MANIFEST = json.loads(Path(__file__).with_name("mandarin_sources.json").read_text())
NEAR = re.compile("[听挺厅廷庭婷亭]")
BRAKE = re.compile(r"^(?:请|快|立即|马上|赶紧|先)?(?:急停|停|停止|停车|停下|刹车|别动|住手)[啊呀吧]?$")


def checked(root,key):
    file = root/Path(key).name
    with file.open("rb") as source:
        if hashlib.file_digest(source,"sha256").hexdigest()!=MANIFEST["files"][key]:
            raise ValueError("wrong corpus digest")
    return file


def select(rows):
    # Only publisher-provided read sentences. No fragments, no concatenation.
    # One version of each near-sound prompt, all in-range 停 examples, and
    # four long utterances outside both groups. Selection never uses ASR output.
    clips = {}
    counts = Counter()
    ordinary = set()
    seen = set()
    for prompt,file,text,_,_,samples,_ in sorted(rows,key=lambda r:hashlib.sha256(r[1].encode()).digest()):
        if file in seen or not re.fullmatch(r"[0-9]+\.wav",file):
            raise ValueError("bad source table")
        seen.add(file)
        size = int(samples)
        counts["recordings"] += 1
        counts["name"] += int("彼岸" in text)
        counts["short_brake"] += int(bool(BRAKE.fullmatch(re.sub(r"\W","",text))))
        category = "embedded" if "停" in text else "near" if NEAR.search(text) else "continuous"
        counts[category] += 1
        if size>14400*16:
            counts[category+"_over_limit"] += 1
            continue
        if category=="continuous":
            if size<11000*16 or len(ordinary)>=4:
                continue
            ordinary.add(prompt)
        if category!="embedded" and prompt in {r[0] for r in clips.values()}:
            continue
        clips[file] = (prompt,category,text,size)
    if counts["name"] or counts["short_brake"] or not clips:
        raise ValueError("unreviewed positive or empty corpus")
    counts["selected"] = len(clips)
    counts["prompts"] = len({r[0] for r in clips.values()})
    return dict(counts),clips


def cohort(root,split):
    splits = {}
    for name in ("dev","test"):
        rows = [x.split("\t") for x in checked(root,name+".tsv").read_text("utf8").splitlines()]
        splits[name] = rows
    for index in (0,1,2):
        if {x[index] for x in splits["dev"]}.intersection(x[index] for x in splits["test"]):
            raise ValueError("overlapping prompts or files")
    return select(splits[split])


def pcm(raw,n):
    # Pinned RIFF float, no gain or rate changes, no audio tools or temporary WAVs.
    import numpy as np
    if (len(raw)!=58+4*n or raw[:4]!=b"RIFF" or raw[8:16]!=b"WAVEfmt "
            or struct.unpack_from("<IHHIIHH",raw,16)!=(18,3,1,16000,64000,4,32)
            or raw[38:42]!=b"fact" or raw[50:54]!=b"data"
            or struct.unpack_from("<I",raw,54)[0]!=4*n):
        raise ValueError("unsupported corpus audio")
    x = np.frombuffer(raw,dtype="<f4",offset=58)
    if not np.isfinite(x).all():
        raise ValueError("invalid sample")
    return np.clip(np.rint(x*32768),-32768,32767).astype("<i2").tobytes()


def audio(root,split,clips):
    archive = checked(root,"audio/"+split+".tar.gz")
    out = {}
    with tarfile.open(archive,"r|gz") as tar:
        for member in tar:
            file = Path(member.name).name
            if file not in clips:
                continue
            if (not member.isfile() or member.name!=split+"/"+file
                    or member.size>1000000 or file in out):
                raise ValueError("unexpected member")
            out[file] = pcm(tar.extractfile(member).read(),clips[file][3])
    if out.keys()!=clips.keys():
        raise ValueError("missing corpus audio")
    return out


def count(rows):
    return dict(n=len(rows),frames=sum(r["received"] for r in rows),
                decoded=sum(r["decoded"] for r in rows),
                **{k:sum(int(r["rows"][0][k]) for r in rows)
                   for k in ("exact","raw_address_ok","ok","effective","false_stop","false_reply",
                             "effects","stops","ack","reads")},
                no_turn=sum(not r["rows"][0]["events"] for r in rows),
                multiple=sum(r["rows"][0]["events"]>1 for r in rows))


async def audit(args):
    coverage,clips = cohort(args.corpus,args.split)
    if args.inventory:
        print(json.dumps(coverage,sort_keys=True))
        return
    waves = audio(args.corpus,args.split,clips)
    cfg = clock.settings(args)
    cfg["voice_timing"] = cfg["asr"]["barge_primary"] = True
    gateway = clock.audit.bian_gateway.Gateway(cfg)
    if gateway.providers.budget.limit or cfg.get("text_input") or not gateway.providers.guard:
        raise ValueError("need offline only")
    groups = {}
    failed = False
    start,cpu = time.monotonic(),time.process_time()
    async with (TestClient(TestServer(gateway.application("voice"),host="127.0.0.1")) as client,
                clock.audit.status_peer.paired(client,gateway)):
        for file,(_,kind,reference,_) in clips.items():
            phrase = Phrase(reference,"ignore",kind)
            watch = clock.Clock([0],"speech")
            record = await clock.flow.measure(client,gateway,cfg,waves[file],[0],[phrase],0,0,watch)
            item, = record["rows"]
            if record["received"]!=record["frames"] or record["decoded"]!=record["frames"]:
                raise ValueError("incomplete recording")
            groups.setdefault(kind,[]).append(record)
            failed |= not (item["exact"] and item["raw_address_ok"] and item["ok"] and item["effective"]
                           and not item["reads"] and record["confirmed"])
    print(json.dumps(dict(split=args.split,coverage=coverage,groups={k:count(v) for k,v in groups.items()},
                          wall_s=round(time.monotonic()-start,3),cpu_s=round(time.process_time()-cpu,3),
                          seconds=round(sum(map(len,waves.values()))/32000,3),
                          strict=not failed,positive_coverage=False),sort_keys=True))
    if failed:
        raise SystemExit("speech quality check failed")


if __name__=="__main__":
    parser = clock.audit.arguments()
    clock.audit.ctc_options(parser)
    parser.add_argument("--corpus",type=Path,required=True)
    parser.add_argument("--split",choices=("dev","test"),required=True)
    parser.add_argument("--inventory",action="store_true")
    try:
        asyncio.run(audit(parser.parse_args()))
    except Exception as exc:
        raise SystemExit("Incomplete evaluation ("+type(exc).__name__+"). Check both TSVs, archive, digests and local engines.") from None

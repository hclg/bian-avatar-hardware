"""Blind single-reviewer comparison of synthetic runs; no remote judge or scoring API.

Prepare in a private directory, then read only sheet.jsonl and put one code per
answer in marks.txt (same order). Do not consult the key or timings until reveal.
The reveal output contains metadata and failure categories only.
"""
import argparse
import json
from pathlib import Path
import secrets

CODES = {"pass","format","vague","wrong","unsupported","repeat","advice","operator","echo",
         "irrelevant","no-check","no-observation","assumption","generic","tone","false-access",
         "unavailable","incomplete","denied"}


def prepare(folder,runs):
    folder.mkdir(mode=0o700)
    groups={}
    rng=secrets.SystemRandom()
    for path in runs:
        with (path/"review.json").open() as f:
            reviews=json.load(f)
        for r in reviews:
            groups.setdefault(r["item"],[]).append((str(path.resolve()),r))
    with (folder/"sheet.jsonl").open("x") as sheet, (folder/"key.jsonl").open("x") as key:
        n=0
        for item,rows in groups.items():
            assert len({r["question"] for _,r in rows})==1
            rng.shuffle(rows)
            for run,row in rows:
                n+=1
                sheet.write(json.dumps(dict(n=n,**row),ensure_ascii=False)+"\n")
                key.write(json.dumps(dict(n=n,run=run,item=item))+"\n")


def reveal(folder):
    mapping=[json.loads(r) for r in (folder/"key.jsonl").read_text().splitlines()]
    marks=(folder/"marks.txt").read_text().split()
    if len(mapping)!=len(marks) or set(marks)-CODES:
        raise ValueError("one allowed grade per answer required")
    for entry,mark in zip(mapping,marks):
        path=Path(entry["run"])
        rows=[json.loads(row) for row in path.with_suffix(".jsonl").read_text().splitlines()]
        result,=[row for row in rows if row.get("item")==entry["item"] and row["scored"]]
        valid=bool(mark=="pass" and result["complete"] and result["via"]=="gateway_model")
        print(json.dumps(dict(run=path.name,grade=mark,valid=valid,**result)))


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("folder",type=Path)
    parser.add_argument("runs",type=Path,nargs="*")
    args=parser.parse_args()
    if args.runs:
        prepare(args.folder,args.runs)
    else:
        reveal(args.folder)

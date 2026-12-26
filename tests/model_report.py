"""Export redacted engine and per-turn data after manual adjudication.

Supply the model_browser output root and the result of each model_blind reveal.
A repeated blind control is scored only in its first wave. Later repeats report
agreement and never change the original grade.
"""
import argparse
import csv
import json
from pathlib import Path
import statistics


def rows(path):
    return [json.loads(line) for line in path.read_text().splitlines()]


def export(path, records):
    with path.open("x", newline="") as out:
        writer = csv.DictWriter(out, fieldnames=records[0].keys(), lineterminator="\n")
        writer.writeheader()
        writer.writerows(records)


def collect(root, reveals):
    grades = {}
    repeated = agreement = 0
    for reveal in reveals:
        for row in rows(reveal):
            key = (row["run"], row["item"])
            if key in grades:
                repeated += 1
                agreement += grades[key][1] == row["valid"]
                continue
            grades[key] = row["grade"], row["valid"]
    print("Repeated control agreement", agreement, "/", repeated)
    turns, engines = [], []
    for run in sorted({name for name, _ in grades}):
        head, *calls, tail = rows(root / (run + ".jsonl"))
        assert not tail["errors"] and len(calls) == tail["calls"]
        seed = head["sampling"]["seed"]
        arm = run.removesuffix(str(seed))
        engines.append(dict(run=run, start_ms=head["ready_ms"], peak_rss_bytes=tail["peak_rss"],
                            calls=len(calls), **head["sampling"]))
        for call in calls:
            label = valid = None
            if call["scored"]:
                label, valid = grades.pop((run, call["item"]))
                assert valid == (label == "pass" and call["complete"] and call["via"] == "gateway_model")
            turns.append(dict(arm=arm, seed=seed, item=call["item"], grade=label, valid=valid,
                              outcome=call["outcome"], via=call["via"], complete=call["complete"],
                              stop=call["finish"], past=call["history"], kept=call["kept"],
                              inputs=call["prompt_tokens"], outputs=call["completion_tokens"],
                              model_ms=call["ms"], browser_ms=call["elapsed"]))
    assert not grades
    return turns, engines


def report(turns):
    print("arm group hits scored complete input output model_median_ms ui_median_ms valid_ui_median_ms ui_max_ms")
    for arm in sorted({r["arm"] for r in turns}):
        for group in ["paired", "natural", "location", "new", "all"]:
            trials = [r for r in turns if r["arm"] == arm and
                      (group == "all" or r["item"].startswith(group + "."))]
            scored = [r for r in trials if r["valid"] is not None]
            good = [r for r in scored if r["valid"]]
            if scored:
                print(arm, group, len(good), len(scored), sum(r["complete"] for r in scored),
                      sum(r["inputs"] for r in trials), sum(r["outputs"] for r in trials),
                      statistics.median(r["model_ms"] for r in scored),
                      statistics.median(r["browser_ms"] for r in scored),
                      statistics.median(r["browser_ms"] for r in good) if good else "-",
                      max(r["browser_ms"] for r in scored))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("reveals", type=Path, nargs="+")
    args = parser.parse_args()
    turns, engines = collect(args.root, args.reveals)
    args.output.mkdir(mode=0o700)
    export(args.output / "engines.csv", engines)
    export(args.output / "turns.csv", turns)
    report(turns)

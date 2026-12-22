"""Supervise one synthetic test child. No PID, command or live endpoint arguments."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import time

import psutil

THREADS = ("OMP_NUM_THREADS","OPENBLAS_NUM_THREADS","MKL_NUM_THREADS","NUMEXPR_NUM_THREADS",
           "VECLIB_MAXIMUM_THREADS","BLIS_NUM_THREADS")


def supervise(command, cycles, folder):
    folder.mkdir(exist_ok=False)
    env = {k:v for k,v in os.environ.items() if not k.startswith("BIAN_")}
    env.update(dict.fromkeys(THREADS,"1"))
    env.pop("PYTHONPATH",None)
    start = time.monotonic()
    active = paused = worst = 0.
    stops = maximum = threads = 0
    # Budget only the test gateway. Never freeze the independent pacer, Hub or board.
    # Retain at most 20 ms of burst credit even following long idle periods.
    credit, last = .02, start
    with (folder/"flows.jsonl").open("xb") as out, (folder/"diagnostic.log").open("xb") as err:
        proc = subprocess.Popen(command,env=env,stdout=out,stderr=err,stdin=subprocess.DEVNULL)
        try:
            target = psutil.Process(proc.pid)
            pinned = 0
            if sys.platform.startswith("linux"):
                allowed = sorted(os.sched_getaffinity(proc.pid))
                os.sched_setaffinity(proc.pid,{allowed[0]})
                pinned = len(os.sched_getaffinity(proc.pid))
                if pinned!=1:
                    raise RuntimeError("cannot enforce single CPU affinity")
            while proc.poll() is None:
                if time.monotonic()-start>180+cycles*200:
                    raise TimeoutError("replay exceeded its time limit")
                try:
                    t = target.cpu_times()
                    maximum = max(maximum,target.memory_info().rss)
                    threads = max(threads,target.num_threads())
                except psutil.NoSuchProcess:
                    break
                now = time.monotonic()
                credit = min(.02,credit+(now-last)-(t.user+t.system-active))
                active = t.user+t.system
                last = now
                if not pinned and credit<-.002:
                    try:
                        target.suspend()
                    except psutil.NoSuchProcess:
                        break
                    began = time.monotonic()
                    try:
                        time.sleep(min(-credit,.04))
                    finally:
                        try:
                            target.resume()
                        except psutil.NoSuchProcess:
                            pass
                    delay = time.monotonic()-began
                    paused += delay
                    stops += 1
                    worst = max(worst,delay)
                else:
                    time.sleep(.01)
            rc = proc.wait(timeout=5)
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait()
    result = dict(cycles=cycles,wall_s=round(time.monotonic()-start,3),gateway_cpu_s=round(active,3),
                  sample_peak_mib=round(maximum/2**20,2),max_threads=threads,native_threads=1,
                  affinity_count=pinned,cpu_budget=1,pauses=stops,paused_s=round(paused,4),
                  longest_pause_ms=round(worst*1000,3),strict_exit=rc)
    if rc not in (0,1) or rc and not (folder/"diagnostic.log").read_bytes().endswith(b"clock quality check failed\n"):
        raise RuntimeError("incomplete run, do not score")
    (folder/"usage.json").write_text(json.dumps(result)+"\n",encoding="utf8")
    print(json.dumps(result))
    return rc


if __name__=="__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("folder",type=Path)
    parser.add_argument("--cycles",type=int,choices=range(1,11),default=3)
    parser.add_argument("parameters",nargs=argparse.REMAINDER)
    args = parser.parse_args()
    if sys.platform not in ("darwin","linux"):
        parser.error("requires Darwin or Linux gateway test host")
    flags = args.parameters
    if flags[:1]==["--"]:
        flags = flags[1:]
    if any(x.split("=")[0] in ("--runs","--layout","--cycles","--strict") for x in flags):
        parser.error("fixed split endurance run")
    sys.exit(supervise([sys.executable,"-B",str(Path(__file__).with_name("clock_eval.py")),
                        "--strict","--layout","split","--cycles",str(args.cycles),*flags],
                       args.cycles,args.folder))

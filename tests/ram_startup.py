"""Bounded host-only RAM peer readiness repetitions under local child contention."""
import asyncio
import json
from pathlib import Path
import subprocess
import sys
import tempfile

import ram_ready

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"server"))
from bian_phase import distribution


async def measure():
    with tempfile.TemporaryDirectory() as work:
        path = Path(work)/"manual"
        subprocess.run(["c++","-std=c++17","-I",ROOT/"rover/main/boards/bread-compact-wifi-lcd",
                        ROOT/"tests/rover_manual.cc","-o",path],check=True)
        failed = 0
        for run in ("first","warm","pressure","after"):
            load = []
            rows = []
            count = 1 if run=="first" else 20
            try:
                if run=="pressure":
                    busy = ("import time;end=time.monotonic()+6;print('ready',flush=True)\n"
                            "while time.monotonic()<end: pass")
                    for _ in range(4):
                        load.append(await asyncio.create_subprocess_exec(sys.executable,"-I","-B","-c",busy,
                                    stdin=asyncio.subprocess.DEVNULL,stdout=asyncio.subprocess.PIPE))
                    async with asyncio.timeout(2):
                        for job in load:
                            if await job.stdout.readline()!=b"ready\n":
                                raise RuntimeError("missing load")
                for _ in range(count):
                    try:
                        proc,row = await ram_ready.launch(path,"synthetic")
                    except RuntimeError as exc:
                        print(str(exc),file=sys.stderr)
                        failed += 1
                        continue
                    proc.stdin.close()
                    await proc.wait()
                    if proc.returncode or any(job.returncode is not None for job in load):
                        raise RuntimeError("invalid peer or missing pressure")
                    rows.append(row)
            finally:
                for job in load:
                    if job.returncode is None:
                        try:
                            job.kill()
                        except ProcessLookupError:
                            pass
                    await job.wait()
            stats = {key:distribution(row[key] for row in rows)
                     for key in ("spawn_ms","entry_ms","ready_ms")}
            print(json.dumps(dict(scenario=run,attempts=count,failures=count-len(rows),**stats)))
        if failed:
            raise SystemExit("RAM startup failed")


if __name__=="__main__":
    asyncio.run(measure())

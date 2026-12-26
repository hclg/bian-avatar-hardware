"""Local-only native speech worker checks. No arbitrary targets or device inputs."""
import argparse
import asyncio
import json
from pathlib import Path
import sys
import time
from unittest.mock import patch

import psutil

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"server"))
import bian_worker as worker


def fixture(mode):
    return [sys.executable,"-I","-B","-u",str(Path(__file__).with_name("worker_fault.py")),mode]


async def until(predicate,timeout=6):
    async with asyncio.timeout(timeout):
        while not predicate():
            await asyncio.sleep(.002)


def elapsed(start):
    return round((time.monotonic()-start)*1000,2)


def usage(processes):
    rss = cpu = 0
    for proc in processes:
        p = psutil.Process(proc.pid)
        rss += p.memory_info().rss
        t = p.cpu_times()
        cpu += t.user+t.system
    return round(rss/2**20,2),round(cpu,3)


MODES = ("hang","exit","wrong","late","pressure","fail","no_ready","idle_exit")


async def faults():
    """Kill only the helper just launched by this loop. No external PID input."""
    for name in MODES:
        lane = worker.Lane({},.12 if name=="late" else 2)
        if name=="no_ready":
            lane.startup = .15
        events = []
        lane.fault = lambda:events.append(time.monotonic())
        row = {"mode":name}
        stage = "startup"
        failure = active = None
        def command():
            return fixture(name if name in ("no_ready","fail") or lane.starts==1 else "ok")
        with patch.object(worker,"command",command):
            start = time.monotonic()
            lane.start()
            try:
                async with asyncio.timeout(10):
                    await lane.started.wait()
                    if name in ("fail","no_ready"):
                        stage = "disabled"
                        assert lane.state=="disabled" and lane.failures==lane.starts==lane.reaped==3
                        row["disabled_ms"] = elapsed(start)
                    else:
                        stage = "initial_usage"
                        original = lane.proc
                        assert original and lane.state=="ready"
                        start = time.monotonic()
                        row["child_mib"] = usage([original])[0]
                        if name=="idle_exit":
                            original.stdin.write(b"exit\n")
                            await original.stdin.drain()
                        if name=="pressure":
                            stage = "pressure_usage"
                            active = asyncio.create_task(lane.infer([bytes(32000)]))
                            await until(lambda:usage([original])[0]>25)
                            row["child_mib"] = usage([original])[0]
                            stage = "pressure_refusals"
                            batch = await asyncio.gather(*(lane.infer([bytes(960)]) for _ in range(64)),
                                                         return_exceptions=True)
                            assert all(isinstance(v,worker.SpeechUnavailable) for v in batch)
                            stage = "pressure_result"
                            await active
                            assert lane.requests==1 and lane.refused==64
                        else:
                            if name!="idle_exit":
                                stage = "fault_request"
                                try:
                                    await lane.infer([bytes(32000)])
                                    raise AssertionError("failed worker delivered result")
                                except worker.SpeechUnavailable:
                                    pass
                            stage = "recovery"
                            await until(lambda:lane.starts==2 and lane.state=="ready")
                            assert original.returncode is not None and lane.reaped==1
                            row["ready_again_ms"] = elapsed(start)
                            assert lane.requests==int(name!="idle_exit")
                        stage = "fresh_result"
                        assert await lane.infer([bytes(1920)]) and lane.state=="ready"
                        assert lane.requests==(1 if name=="idle_exit" else 2)
            except Exception as exc:
                failure = dict(mode=name, stage=stage, error=type(exc).__name__, before=lane.report())
                raise
            finally:
                if active and not active.done():
                    active.cancel()
                await lane.close()
                if active:
                    await asyncio.gather(active,return_exceptions=True)
                if failure or lane.proc is not None or lane.reaped!=lane.starts:
                    report = failure or dict(mode=name,stage="reclaim")
                    print(json.dumps(dict(report,cleanup=lane.report())),file=sys.stderr,flush=True)
        if events:
            row["detected_ms"] = round((events[0]-start)*1000,2)
        assert lane.proc is None and lane.reaped==lane.starts
        print(json.dumps(dict(row,**lane.report())),flush=True)


if __name__=="__main__":
    if not __debug__:
        raise SystemExit("assertions required")
    parser = argparse.ArgumentParser()
    parser.add_argument("--faults",action="store_true",required=True)
    parser.parse_args()
    try:
        asyncio.run(faults())
    except Exception:
        raise SystemExit(1) from None

"""Disposable controls for the original in-process acoustic_v2 path only."""
import asyncio
import json
import os
from pathlib import Path
import subprocess
import sys
import threading
from types import SimpleNamespace


async def control(crash):
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"server"))
    from bian_acoustic import Monitor
    from bian_gateway import Gateway
    entered,release,other = (threading.Event() for _ in range(3))
    def blocked(_):
        entered.set()
        if crash:
            print("entered",flush=True)
            os._exit(73)  # Only this deliberately disposable interpreter.
        release.wait(3)
        return False
    def ready(_):
        other.set()
    providers = SimpleNamespace(recognizer=SimpleNamespace(manual_pause=False,competitors={}),
                                guard=SimpleNamespace(detect=ready))
    g = Gateway.__new__(Gateway)
    g.providers,g.stop_workers,g.stop_slots = providers,None,asyncio.BoundedSemaphore(2)
    g.active = SimpleNamespace(g=g,capture_id=0,scans=set(),trace=None)
    m = Monitor(g.active)
    m.partial,m.natural = blocked,ready
    try:
        m.feed(bytes(1920))
        m.finish(bytes(1920))
        assert await asyncio.to_thread(entered.wait,1)
        before = await asyncio.to_thread(other.wait,.25)
        release.set()
        await asyncio.wait_for(m.job,1)
        print(json.dumps(dict(entered_before_release=before,ran_after_release=other.is_set())))
    finally:
        release.set()
        await g.close_stop_workers(None)


if __name__=="__main__":
    if sys.argv[1:] in (["stall"],["exit"]):
        asyncio.run(control(sys.argv[1]=="exit"))
    else:
        def run(mode):
            return subprocess.run([sys.executable,"-I","-B",__file__,mode],timeout=8,
                                  capture_output=True,text=True,stdin=subprocess.DEVNULL)
        stall,exit_case = run("stall"),run("exit")
        if (stall.returncode or json.loads(stall.stdout)!=dict(entered_before_release=False,
                ran_after_release=True) or exit_case.returncode!=73 or exit_case.stdout.strip()!="entered"):
            raise SystemExit("incomplete in-process control")
        print("blocked_before_release=true exited_with_decoder=true reaped=2")

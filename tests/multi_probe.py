"""Substitute workers only. No native engine, device, user inputs or external processes."""
import argparse
import asyncio
import json
import sys
import time
from unittest.mock import patch

from worker_probe import worker,fixture,until,elapsed
from bian_multi import Decoder

KINDS = ("asr","wake","names","stream","keyword","spectral","residual","natural",
         "ctc_offline","ctc_stream","open_zh")
MODES = ("hang","exit","wrong","late","abort","memory","fail")


async def call(lane):
    pcm = bytes(1920)
    if lane.streaming:
        queue = asyncio.Queue(2)
        queue.put_nowait(pcm)
        queue.put_nowait(None)
        return await lane.infer(queue)
    return await lane.infer([pcm],option="listen" if lane.kind=="natural" else None)


async def exercise(kind,mode,healthy):
    lane = Decoder(kind,{},.14 if mode=="late" else 1 if mode=="memory" else .34)
    lane.backoff = .03
    if mode=="memory":
        lane.rss_mib = 48
    def command():
        spec = "hang" if mode=="abort" else mode
        return fixture(spec if lane.starts==1 or mode=="fail" else "ok")
    events = []
    lane.fault = lambda:events.append(elapsed(start))
    info = dict(lane=kind,mode=mode)
    stage = "startup"
    target = None
    with patch.object(worker,"command",command):
        start = time.monotonic()
        lane.start()
        try:
            await asyncio.wait_for(lane.started.wait(),5)
            if mode=="fail":
                assert lane.state=="disabled" and lane.starts==lane.failures==3
                info.update(disabled_ms=elapsed(start))
                assert await call(healthy)=="stop"
            else:
                assert lane.available
                stage = "admission"
                first = lane.proc
                start = time.monotonic()
                target = asyncio.create_task(call(lane))
                await asyncio.sleep(0)
                assert lane.state=="busy"
                stage = "competition"
                if mode in ("abort","hang"):
                    await until(lambda:lane.result is not None and lane.offer.done())
                    batch = await asyncio.gather(*(call(lane) for _ in range(16)),return_exceptions=True)
                    assert all(isinstance(e,worker.SpeechUnavailable) for e in batch)
                    assert lane.refused==16 and lane.requests==1
                    assert await call(healthy)=="stop" and not target.done()
                    if mode=="abort":
                        target.cancel()
                else:
                    assert await call(healthy)=="stop"
                stage = "fault"
                info["healthy_ms"] = elapsed(start)
                try:
                    await target
                    raise AssertionError("stale result delivered")
                except asyncio.CancelledError:
                    assert mode=="abort"
                except worker.SpeechUnavailable:
                    assert mode!="abort"
                stage = "recovery"
                await until(lambda:lane.state=="ready" and lane.starts==2)
                info.update(recovered_ms=elapsed(start))
                assert first.returncode is not None and lane.requests==1 and lane.reaped==1
                assert lane.error==dict(exit="exit",memory="memory",hang="timeout",
                         wrong="protocol",abort="cancel",late="timeout")[mode]
                stage = "fresh"
                fresh = await call(lane)
                assert lane.requests==2 and fresh!="stop" and lane.state=="ready"
                assert lane.discarded==int(mode=="abort")
        except Exception:
            # Fixed fixture enums and counters only. Keep the first failed
            # assertion visible in a packaged run, never retry or extend a limit.
            if kind in KINDS and mode in MODES:
                print(json.dumps(dict(lane=kind,mode=mode,stage=stage,elapsed_ms=elapsed(start),
                                      target=lane.report(),peer=healthy.report())),file=sys.stderr,flush=True)
            raise
        finally:
            if target and not target.done():
                target.cancel()
            await lane.close()
            if target:
                await asyncio.gather(target,return_exceptions=True)
    assert lane.proc is None and lane.starts==lane.reaped
    return dict(**info,detected_ms=events[0],**lane.report())


async def probe():
    from bian_phase import distribution
    for mode in MODES:
        rows = []
        healthy = Decoder("natural",{},1)
        with patch.object(worker,"command",return_value=fixture("stop")):
            healthy.start()
            try:
                await asyncio.wait_for(healthy.started.wait(),3)
                for kind in KINDS:
                    rows.append(await exercise(kind,mode,healthy))
                assert healthy.requests==len(KINDS) and healthy.starts==1
            finally:
                await healthy.close()
        assert healthy.reaped==1 and healthy.proc is None
        info = dict(mode=mode,n=len(rows),peers=healthy.requests,
                    peak_mib=max(row["peak_mib"] for row in rows))
        for key in ("starts","reaped","requests","rejected","discarded"):
            info[key] = sum(row[key] for row in rows)
        for key in ("detected_ms","recovered_ms","disabled_ms","healthy_ms"):
            info[key] = distribution(row[key] for row in rows if key in row)
        print(json.dumps(info),flush=True)


if __name__=="__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--faults",required=True,action="store_true")
    parser.parse_args()
    if not __debug__:
        raise SystemExit("assertions required")
    asyncio.run(probe())

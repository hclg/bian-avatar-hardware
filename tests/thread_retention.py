"""Show why cancelling a task is insufficient for a stalled native call.
Runs exclusively in a disposable test subprocess, never in a live gateway.
"""
import asyncio
import json
from pathlib import Path
import subprocess
import sys
import threading


async def simulate():
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"server"))
    from bian_speech import PendingSpeech
    from bian_decoder import Gate
    from bian_spot import Buffered

    entered = threading.Event()
    class Model:
        lock = Gate()
        def stream(self):
            return Buffered(self)
        def decode(self,*args):
            entered.set()
            threading.Event().wait()  # A substitute, not a fault in a real model.

    model = Model()
    recognition = PendingSpeech(model)
    recognition.feed(bytes(32000))
    job = asyncio.create_task(recognition.finish())
    if not await asyncio.to_thread(entered.wait,4):
        raise RuntimeError("did not reach decode")
    recognition.cancel()
    await asyncio.gather(job,return_exceptions=True)
    with model.lock.hold("natural",urgent=True,blocking=False) as ready:
        print(json.dumps(dict(cancelled=job.cancelled(),decoder_available=ready)),flush=True)


def probe():
    with subprocess.Popen([sys.executable,"-I","-B",__file__,"child"],stdin=subprocess.DEVNULL,
                          stdout=subprocess.PIPE,stderr=subprocess.DEVNULL) as child:
        try:
            child.communicate(timeout=6)
            raise RuntimeError("control did not retain native call")
        except subprocess.TimeoutExpired:
            child.kill()
            data,_ = child.communicate(timeout=2)
    if json.loads(data)!=dict(cancelled=True,decoder_available=False):
        raise RuntimeError("control did not reach cancellation")
    print("cancelled=true decoder_available=false exit_blocked=true child_reaped=true")


if __name__=="__main__":
    if sys.argv[1:]==["child"]:
        asyncio.run(simulate())
    else:
        probe()

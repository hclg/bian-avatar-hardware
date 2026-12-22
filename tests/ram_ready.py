"""Local C++ fixture only. The protocol ACK clock is not started here."""
import asyncio
import time


async def handshake(proc,session,spawned,*,budget=2):
    start = time.monotonic()
    times = {"spawn_ms":round(1000*(start-spawned),3)}
    stage = "write"
    try:
        # One deadline, including drain and both markers. Never echo what we read.
        async with asyncio.timeout(budget):
            proc.stdin.write((session+"\n").encode())
            await proc.stdin.drain()
            for stage,marker in (("entry",b"entry\n"),("ready",b"ready\n")):
                if await proc.stdout.readline()!=marker:
                    raise ValueError("unexpected marker")
                times[stage+"_ms"] = round(1000*(time.monotonic()-start),3)
    except (OSError,ValueError,TimeoutError) as exc:
        elapsed = round(1000*(time.monotonic()-start),3)
        raise RuntimeError(f"RAM peer setup failed at {stage} ({type(exc).__name__}, "
                           f"elapsed_ms={elapsed}, observed={times})") from None
    return times


async def launch(binary,session):
    spawned = time.monotonic()
    proc = await asyncio.create_subprocess_exec(binary,"peer","ready","timed",
        stdin=asyncio.subprocess.PIPE,stdout=asyncio.subprocess.PIPE)
    try:
        return proc, await handshake(proc,session,spawned)
    except BaseException:
        if proc.returncode is None:
            try:
                proc.kill()
            except ProcessLookupError:
                pass
        await proc.wait()
        raise

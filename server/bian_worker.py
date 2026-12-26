"""Opt-in, supervised local speech. One pipe and one in-flight utterance per lane."""
import asyncio
import json
import os
from pathlib import Path
import signal
import sys
import time


class SpeechUnavailable(RuntimeError):
    pass


def payload(line, number):
    if not line or len(line)>8192:
        raise ValueError("invalid result size")
    data = json.loads(line)
    if (type(data) is not list or not data or type(data[0]) is not int or data[0]!=number):
        raise ValueError("wrong speech sequence")
    return data


def answer(line, number, guard):
    data = payload(line,number)
    if guard:
        if len(data)!=2 or data[1] not in (None,"stop","silence"):
            raise ValueError("invalid acoustic cue")
        return data[1]
    if (len(data)!=5 or type(data[1]) is not str or len(data[1])>500
            or type(data[2]) is not bool or type(data[3]) is not bool
            or data[4] not in ("","你好","在吗","你在吗","系统状态","机器人状态","硬件状态")):
        raise ValueError("invalid recognition")
    return data[1:]


def command():
    return [sys.executable,"-I","-B","-u",str(Path(__file__).resolve())]


def environment():
    env = {k:v for k,v in os.environ.items() if k in ("SYSTEMROOT","SystemRoot","WINDIR")}
    for key in ("OMP_NUM_THREADS","OPENBLAS_NUM_THREADS","MKL_NUM_THREADS",
                "VECLIB_MAXIMUM_THREADS","BLIS_NUM_THREADS","NUMEXPR_NUM_THREADS"):
        env[key] = "1"
    return env


class Lane:
    """All state owned by the gateway loop. Never queue behind a native call."""
    startup = 15.
    stable = 60.
    backoff = .25
    drain = .10
    rss_mib = 0  # Optional multi-decoder profile only.

    def __init__(self,settings,timeout,*,guard=False):
        self.settings = settings
        self.streaming = settings.get("engine")=="vosk" and not guard
        self.guard = guard
        # Only the POSIX guard launches a transient synthesis helper at enrollment.
        self.own_session = guard and os.name=="posix"
        self.timeout = min(timeout,2.)
        self.fault = lambda: None
        self.state = "off"
        self.error = "none"
        self.proc = self.task = self.offer = self.result = None
        self.starts = self.failures = self.reaped = self.refused = self.discarded = 0
        self.requests = self.peak = 0
        self.watch = self.excess = None
        self.started = asyncio.Event()
        self.closing = False

    def report(self):
        return dict(state=self.state,last_error=self.error,starts=self.starts,failures=self.failures,
                    reaped=self.reaped,peak_mib=self.peak,rejected=self.refused,discarded=self.discarded,requests=self.requests)

    def start(self):
        if self.task is None:
            self.task = asyncio.create_task(self._supervise())

    async def close(self):
        self.closing = True
        if self.task:
            self.task.cancel()
            await asyncio.gather(self.task,return_exceptions=True)
        self.state = "closed"

    @property
    def available(self):
        return self.state in ("ready","busy")

    def decode_reply(self,line,number,*,early=False):
        if early:
            raise ValueError("unexpected early result")
        return answer(line,number,self.guard)

    async def infer(self,frames,*,option=None):
        if (self.closing or self.state!="ready" or self.proc.returncode is not None):
            self.refused += 1
            raise SpeechUnavailable()
        live = self.streaming and isinstance(frames,asyncio.Queue)
        if not live and (not 1<=len(frames)<=1500 or any(not f or len(f)%2 for f in frames)
                         or sum(map(len,frames))>480000):
            raise ValueError("invalid segment")
        self.requests += 1
        self.state = "busy"
        self.result = asyncio.get_running_loop().create_future()
        deadline = time.monotonic()+self.timeout+(15 if live else 0)
        self.offer.set_result((self.requests,frames,deadline,option))
        # Cancellation marks this exact future. A later capture never shares it.
        result = await self.result
        if self.closing or time.monotonic()>=deadline:
            self.discarded += 1
            raise SpeechUnavailable()
        return result

    async def _stream(self,number,frames):
        """Acknowledge consumption, never partial text. Limit one unacknowledged frame."""
        p = self.proc
        p.stdin.write(json.dumps([number,[]]).encode()+b"\n")
        size = count = 0
        while True:
            frame = await frames.get()
            if isinstance(frame,tuple) or frame==b"":
                frame = None
            cancel = self.result.cancelled()
            if frame is not None and not cancel:
                size += len(frame)
                count += 1
                if not frame or len(frame)%2 or size>480000 or count>1500:
                    raise ValueError("invalid stream")
            async with asyncio.timeout(self.timeout):
                end = cancel or frame is None
                marker = -1 if cancel else 0 if end else len(frame)
                p.stdin.write(marker.to_bytes(4,"big",signed=True))
                if not end:
                    p.stdin.write(frame)
                await p.stdin.drain()
                line = await p.stdout.readline()
                if not line:
                    raise EOFError
                if end or line.startswith(b"["):
                    return self.decode_reply(line,number,early=not end)
                if line!=f"{number} {count}\n".encode():
                    raise ValueError("out of order frame")

    async def _exchange(self,number,frames,option):
        if isinstance(frames,asyncio.Queue):
            return await self._stream(number,frames)
        p = self.proc
        header = [number,list(map(len,frames))]
        if option is not None:
            header.append(option)
        p.stdin.write(json.dumps(header).encode()+b"\n")
        p.stdin.writelines(frames)
        await p.stdin.drain()
        line = await p.stdout.readline()
        if not line:
            raise EOFError
        return self.decode_reply(line,number)

    async def _one(self,number,frames,deadline,option,exited):
        future = self.result
        if future.cancelled():
            self.discarded += 1
            return
        rpc = asyncio.create_task(self._exchange(number,frames,option))
        try:
            async with asyncio.timeout(deadline-time.monotonic()):
                # A live decoder can die *between* packets, with no read pending
                # on its pipe. Wake immediately even if the source has gone quiet.
                await asyncio.wait((rpc,future,exited),return_when=asyncio.FIRST_COMPLETED)
                if exited.done():
                    raise EOFError
                if future.cancelled():
                    self.discarded += 1
                    self.state = "draining"
                    if isinstance(frames,asyncio.Queue) and frames.empty():
                        frames.put_nowait(None)  # wake idle frame reader to send abort
                    # An already-running call may finish normally. Discard its
                    # exact response or replace the entire pipe, never resend.
                    async with asyncio.timeout(self.drain):
                        await rpc
                    return
                value = rpc.result()
                if time.monotonic()>=deadline:
                    raise TimeoutError
                future.set_result(value)
        finally:
            if not rpc.done():
                rpc.cancel()
                await asyncio.gather(rpc,return_exceptions=True)
            elif not rpc.cancelled():
                rpc.exception()

    async def _serve(self):
        self.state = "loading"
        self.starts += 1
        async with asyncio.timeout(self.startup):
            self.proc = p = await asyncio.create_subprocess_exec(
                *command(),stdin=asyncio.subprocess.PIPE,stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.DEVNULL,limit=16384,env=environment(),
                start_new_session=self.own_session)
            if self.rss_mib:
                self._sample(p)
            p.stdin.write(json.dumps([self.guard,self.settings]).encode()+b"\n")
            await p.stdin.drain()
            if await p.stdout.readline()!=b"ready\n":
                raise ValueError("worker initialization failed")
        exited = asyncio.create_task(p.wait())
        try:
            while True:
                self.offer = asyncio.get_running_loop().create_future()
                self.state = "ready"
                self.started.set()
                await asyncio.wait((self.offer,exited),return_when=asyncio.FIRST_COMPLETED)
                if exited.done():
                    raise EOFError
                await self._one(*self.offer.result(),exited)
                self.result = self.offer = None
        finally:
            exited.cancel()
            await asyncio.gather(exited,return_exceptions=True)

    def _sample(self,p):
        # Only direct children created by this supervisor. The OS may schedule
        # peaks between samples. Keep this independent of the native executor.
        import psutil
        if p is not self.proc or p.returncode is not None:
            return
        try:
            rss = psutil.Process(p.pid).memory_info().rss
        except psutil.NoSuchProcess:
            return
        except psutil.Error:
            self.excess = "accounting"
            self._kill(p)
            return
        self.peak = max(self.peak,(rss+1048575)//1048576)
        if rss>self.rss_mib*1048576:
            self.excess = "memory"
            self._kill(p)
            return
        self.watch = asyncio.get_running_loop().call_later(.20,self._sample,p)

    def _kill(self,p):
        if p.returncode is None:
            try:
                # No external PID input. Kill the enrollment helper only in
                # this live guard's private session, never the gateway group.
                if self.own_session and os.getpgid(p.pid)==p.pid:
                    os.killpg(p.pid,signal.SIGKILL)
                else:
                    p.kill()
            except ProcessLookupError:
                pass

    async def _reap(self):
        if self.watch:
            self.watch.cancel()
            self.watch = None
        p = self.proc
        if p is None:
            return True
        self._kill(p)
        p.stdin.close()
        try:
            async with asyncio.timeout(1):
                # Malformed oversized output can leave the reader transport paused.
                # Drain only after kill; do not retain child output.
                while await p.stdout.read(16384):
                    pass
                await p.wait()
        except TimeoutError:
            self.error = "reap"
            return False  # Never spawn a replacement while a child is unaccounted for.
        self.proc = None
        self.reaped += 1
        return True

    def _fail(self):
        if self.result is not None and not self.result.done():
            self.result.set_exception(SpeechUnavailable())
        self.result = self.offer = None

    async def _supervise(self):
        consecutive = 0
        try:
            while not self.closing:
                self.excess = None
                began = time.monotonic()
                try:
                    await self._serve()
                except Exception as exc:
                    self.error = self.excess or ("startup" if self.state=="loading" else
                                  "cancel" if self.state=="draining" else
                                  "timeout" if isinstance(exc,TimeoutError) else
                                  "exit" if isinstance(exc,(EOFError,OSError)) else "protocol")
                    self.failures += 1
                    self.state = "backoff"
                    self._fail()
                    self.fault()
                if not await self._reap():
                    break
                if time.monotonic()-began >= self.stable:
                    consecutive = 0
                consecutive += 1
                if consecutive>=3:
                    break
                await asyncio.sleep(self.backoff*consecutive)
        finally:
            self._fail()
            if self.proc is not None and self.error!="reap":
                await self._reap()
            self.state = "disabled"
            self.started.set()


def lanes(asr,tts,timeout,*,bank=None):
    """Closed configuration. No fallback, shell, recognizer plug-in or network URL."""
    from bian_spot import PARA,KWS,checked
    cfg = dict(asr)
    cfg.pop("process_isolation")
    guard = None
    if cfg.get("engine")=="paraformer-small" and cfg.get("acoustic_v2") is True:
        from bian_multi import Multi
        primary = Multi(cfg,tts,timeout,bank=bank)
        return primary,primary.peers["spectral"]
    if cfg.get("engine")=="paraformer-small":
        if set(cfg)-{"engine","model","wake_model","stop_guard"}:
            raise ValueError("process_isolation requires the baseline Paraformer profile")
        checked(cfg["model"],PARA)
        if "wake_model" in cfg:
            checked(cfg["wake_model"],KWS)
        if cfg.get("stop_guard"):
            guard = Lane({key:tts[key] for key in ("engine","binary","data")},timeout,guard=True)
    elif (cfg.get("engine")!="vosk" or set(cfg)!={"engine","library","model"}
          or not Path(cfg["library"]).is_absolute() or not Path(cfg["library"]).is_file()
          or not Path(cfg["model"]).is_absolute() or not (Path(cfg["model"])/"am/final.mdl").is_file()):
        raise ValueError("expected local Vosk or read-only Paraformer")
    return Lane(cfg,timeout),guard


def live_result(src,model,number):
    stream = model.stream()
    count = total = 0
    while True:
        header = src.read(4)
        if len(header)!=4:
            raise EOFError
        length = int.from_bytes(header,"big",signed=True)
        if length==-1:
            return [number,"",False,False,""]
        if not length:
            return [number,stream.finish(),False,False,""]
        total += length
        count += 1
        if length<0 or length%2 or total>480000 or count>1500:
            raise ValueError("bad stream")
        data = src.read(length)
        if len(data)!=length:
            raise EOFError
        stream.feed(data)
        print(number,count,flush=True)


def child():
    # -I excludes the current directory, PYTHONPATH and user site packages.
    sys.path.insert(0,str(Path(__file__).resolve().parent))
    from bian_speech import Vosk
    from bian_spot import Paraformer,Guard
    src = sys.stdin.buffer
    guard,cfg = json.loads(src.readline(16384))
    if "lane" in cfg:
        from bian_multi import serve
        return serve(src,cfg)
    model = Guard(cfg) if guard else (Paraformer(cfg) if cfg["engine"]=="paraformer-small" else Vosk(cfg))
    print("ready",flush=True)
    while header:=src.readline(16384):
        number,sizes = json.loads(header)
        if sizes==[] and not guard and cfg["engine"]=="vosk":
            print(json.dumps(live_result(src,model,number)),flush=True)
            continue
        if (len(sizes)>1500 or any(type(n) is not int or n<=0 or n%2 for n in sizes)
                or not 0<sum(sizes)<=480000):
            raise ValueError("frame size")
        audio = src.read(sum(sizes))
        if len(audio)!=sum(sizes):
            return
        if guard:
            result = [number,model.detect(audio)]
        else:
            stream = model.stream()
            pos = 0
            for size in sizes:
                stream.feed(audio[pos:pos+size])
                pos += size
            result = [number,stream.finish(),getattr(stream,"greeting",False),
                      getattr(stream,"brake",False),getattr(stream,"readback","")]
            del stream
        print(json.dumps(result),flush=True)
        del result,audio


if __name__=="__main__":
    child()

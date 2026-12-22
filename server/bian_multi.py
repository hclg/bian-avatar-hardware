"""Supervised, local-only acoustic_v2 decoders. No voice grants or device API here."""
import json

from addressee_detector import CONTROL, NEGATIVE, QUOTED, direct_stop, spoken_cue
from bian_worker import Lane, SpeechUnavailable, payload, answer
from bian_spot import CTC_FILES, OPEN_ZH, PARA, KWS, Paraformer, checked, transducer


class Decoder(Lane):
    # Per-child RSS watchdog. Model files and number of children are fixed separately.
    rss_mib = 384

    def __init__(self,kind,config,timeout):
        super().__init__(dict(lane=kind,config=config),timeout,guard=kind in ("spectral","residual"))
        self.kind = kind
        if kind=="open_zh":
            self.rss_mib = 768  # Large transducer weights and temporary native copies during load.
        self.streaming = kind in ("stream","keyword")

    def decode_reply(self,line,number,*,early=False):
        if self.kind=="asr":
            result = answer(line,number,False)
            if early or result[1]:
                raise ValueError("unexpected wake")
            return result
        data = payload(line,number)
        if len(data)!=2:
            raise ValueError("invalid evidence")
        value = data[1]
        if early:
            if self.kind=="stream" and value in ("stop","pause"):
                return value
            raise ValueError("premature cue")
        if self.kind in ("names","wake"):
            if type(value) is bool:
                return value
        elif self.kind=="open_zh":
            # A complete alternate is never input to ASR, wake, chat, or tools.
            if (type(value) is list and len(value)==2 and value[0] in ("stop",None)
                    and type(value[1]) is str and len(value[1])<=500 and not all(value)):
                return value
        elif (value in (None,"stop")
              or self.kind in ("spectral","residual","natural") and value=="silence"
              or self.kind=="natural" and value=="barge_primary"):
            return value
        raise ValueError("unsupported cue")


class Multi(Decoder):
    """One native process per decision. No decoder loads into the WS process."""
    def __init__(self,cfg,tts,timeout,*,bank=None):
        model,wake = Paraformer.validate(cfg)
        super().__init__("asr",dict(model=str(model),named_brake=cfg.get("named_brake",False),
                                     composed=cfg.get("composed_cues",False)),timeout)
        self.composed = cfg.get("composed_cues",False)
        self.barge_primary = cfg.get("barge_primary",False)
        self.manual_pause = cfg.get("manual_pause",False)
        self.peers = {}
        def add(kind,**settings):
            self.peers[kind] = Decoder(kind,settings,timeout)
            return self.peers[kind]
        speech = {k:tts[k] for k in ("engine","binary","data")}
        if bank:
            speech["bank"] = bank
        for key in ("spectral","residual"):
            add(key,**speech)
        add("natural",model=str(model),composed=self.composed)
        add("stream",wake=str(wake))
        add("wake",model=str(model),wake=str(wake))
        self.names = add("names",wake=str(wake)) if cfg.get("named_queries") else None
        self.keywords = add("keyword",wake=str(wake)) if cfg.get("timed_stops") else None
        for key,sha in CTC_FILES.items():
            if key in cfg:
                checked(cfg[key],{"model.int8.onnx":sha,"tokens.txt":
                                    "6fed8c6c248516f38e7faa19404b57413e8ce259f1cbc1fa4aebc86eac32fdfd"})
                add(key,path=cfg[key])
        if "open_zh" in cfg:
            checked(cfg["open_zh"],OPEN_ZH)
            add("open_zh",path=cfg["open_zh"],composed=self.composed)

    async def infer(self,frames):
        text,_,brake,readback = await super().infer(frames)
        # Never wait for wake evidence after a complete brake decision.
        greeting = False
        if (not brake and not direct_stop(text) and not (self.composed and spoken_cue(text)=="stop")
                and sum(map(len,frames))<=96000
                and not any(rule.search(text) for rule in (CONTROL,NEGATIVE,QUOTED))):
            greeting = await self.peers["wake"].infer(frames)
        return text,greeting,brake,"" if greeting else readback

    def generation(self):
        # Every check must belong to one unbroken set of decoders. A quick
        # crash/restart in the middle of a turn cannot retroactively verify it.
        if self.available and all(w.available for w in self.peers.values()):
            return (self.starts,*(w.starts for w in self.peers.values()))
        return None


def build(kind,cfg):
    """Construct only the selected native engine inside a disposable interpreter."""
    from bian_spot import Guard, ChineseCTC, OpenChinese, NameGate, LocalDecoder
    if kind in ("spectral","residual"):
        if "bank" in cfg:
            from bian_spot import guard_bank
            return guard_bank(cfg,**cfg["bank"])
        return Guard(cfg,enhanced=True,residual=kind=="residual")
    if kind in CTC_FILES:
        return ChineseCTC(kind,cfg["path"])
    if kind=="open_zh":
        return OpenChinese(cfg["path"])
    if kind in ("wake","asr"):
        profile = dict(engine="paraformer-small",model=cfg["model"])
        if kind=="wake":
            profile["wake_model"] = cfg["wake"]
        model = Paraformer(profile)
        if kind=="asr":
            # Retain Buffered's immediate direct-stop branch without loading
            # another transducer or computing a wake in the primary process.
            model.online = True
            model.composed = cfg["composed"]
            model.named_brake = cfg["named_brake"]
        return model
    from bian_spot import native_runtime
    so = native_runtime()
    if kind=="natural":
        return LocalDecoder(so,checked(cfg["model"],PARA))
    root = checked(cfg["wake"],KWS)
    if kind=="names":
        return NameGate(so,root)
    if kind=="stream":
        return so.OnlineRecognizer.from_transducer(**transducer(root))
    if kind=="keyword":
        from bian_keyword import Keywords
        return Keywords(so,transducer(root))
    raise ValueError("unknown decoder")


def segment(kind,cfg,model,pcm,option):
    from bian_spot import normalized
    from bian_acoustic import cue,raw_views,lift
    from addressee_detector import command
    if kind=="asr":
        stream = model.stream()
        stream.feed(pcm)
        return [stream.finish(),False,stream.brake,stream.readback]
    if kind=="wake":
        return [model.greeting(normalized(pcm),model.stream())]
    if kind=="names":
        return [model.match(pcm)]
    if kind in ("spectral","residual"):
        return [model.detect(pcm,kind=="residual")]
    if kind in CTC_FILES:
        return [model.detect(pcm)]
    if kind=="open_zh":
        result = model.decode(pcm)
        if model.confident(result) and model.covers(result,pcm):
            value = result["text"]
            if cue(value,cfg["composed"])=="stop" and len(command(value))>1:
                return [["stop",""]]
            return [[None,value]]
        return [[None,""]]
    if kind=="natural":
        if isinstance(option,list) and len(option)==2 and option[0]=="weak":
            x = lift(pcm,option[1])
            hit = x is not None and direct_stop(model.decode(x,1.,0)) and direct_stop(model.decode(x))
            return ["stop" if hit else None]
        if option not in ("listen","play","pause"):
            raise ValueError("unknown view")
        result = raw_views(model.decode,normalized(pcm),cfg["composed"],option=="play",
                           lambda:False,lambda stage:None)
        return [result]
    raise ValueError("unknown input")


def streaming(src,kind,model,number):
    from bian_acoustic import StreamPass
    from bian_keyword import Search
    if kind=="stream":
        view = StreamPass()
        view.stream = model.create_stream()
    else:
        search = Search(model)
    size = count = 0
    while True:
        header = src.read(4)
        if len(header)!=4:
            raise EOFError
        length = int.from_bytes(header,"big",signed=True)
        if length==-1:
            return None
        if not length:
            if kind=="keyword" and search.push(b"")=="stop":
                return "stop"
            return None
        count += 1
        size += length
        if length<0 or length%2 or size>96000 or count>301:
            raise ValueError("invalid detector input")
        frame = src.read(length)
        if len(frame)!=length:
            raise EOFError
        if kind=="stream":
            if view.step(model,frame):
                return "stop"
            if view.decided:
                return "pause"
        else:
            # Keep consuming until the real end. No early keyword decisions.
            if search.push(frame):
                search.rejected = True
        print(number,count,flush=True)


def serve(src,settings):
    kind,cfg = settings["lane"],settings["config"]
    model = build(kind,cfg)
    print("ready",flush=True)
    while header:=src.readline(16384):
        number,sizes,*options = json.loads(header)
        if kind in ("keyword","stream"):
            if sizes or options:
                raise ValueError("expected framed stream")
            result = [streaming(src,kind,model,number)]
        else:
            if (len(sizes)>1500 or any(type(n) is not int or n<=0 or n%2 for n in sizes)
                    or not 0<sum(sizes)<=(480000 if kind=="asr" else 96000)):
                raise ValueError("invalid segment")
            audio = src.read(sum(sizes))
            if len(audio)!=sum(sizes):
                return
            result = segment(kind,cfg,model,audio,options[0] if options else None)
            del audio
        print(json.dumps([number,*result]),flush=True)
        del result

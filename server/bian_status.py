"""Current paired voice device, read-only. Never forward private board fields."""
import asyncio
import json
import re
import time

from addressee_detector import NAME, CONTROL, NEGATIVE, QUOTED, SIDE, compact, contact as greeting

TOOL = "self.get_device_status"
MAX_AGE = 2.0


def question(text):
    body = NAME.sub("", compact(text))
    body = re.sub(r"^(?:请问|请告诉我|请查询|帮我查一下)?(?:现在|当前)?", "", body)
    body = body.rstrip("?？")
    if re.fullmatch(r"(?:机器人|系统|硬件|设备)状态(?:怎么样|如何)?", body):
        return "overview"
    if re.fullmatch(r"(?:电池电量|电量|电池|音量)(?:是|有|还有|还剩|剩余|为)?(?:多少|几|多大)?", body):
        return "volume" if body.startswith("音量") else "battery"
    return ""


def detail(text):
    """A closed clarification vocabulary, not evidence of who is speaking."""
    body = NAME.sub("", compact(text)).rstrip("?？")
    if re.fullmatch(r"(?:请问|请查询)?(?:当前|现在)?状态(?:如何|怎么样)?", body):
        return "clarify"
    match = re.fullmatch(r"(?:那|那么)?(音量|电池电量|电量)呢", body)
    return question(match[1]) if match else ""


def candidate(text):
    """Classify a complete low-risk suffix. An unrecognized prefix alone means nothing."""
    raw = compact(text)
    if (NAME.match(raw) or any(p.search(raw) for p in (QUOTED, SIDE, CONTROL, NEGATIVE))
            or re.search(r"说|喊|旁白|电视|老师|问候|此岸|花|路|小区|地名|同学|朋友|转告|比安|彼安", raw)):
        return ""
    # Prefer the longest body. Never elide an arbitrary middle, address or quote.
    for cut in range(min(len(raw), 8)):
        prefix, body = raw[:cut], raw[cut:]
        if NAME.match(body):
            continue
        kind = "greeting" if greeting(body) else question(body)
        if not kind:
            continue
        units = re.sub("[a-zA-Z]{1,5}", "英", prefix)
        if not re.fullmatch("[一-鿿]{2,4}", units) or "问" in prefix:
            return ""
        return kind
    return ""


async def resolve_name(gate, text, audio):
    kind = candidate(text)
    if not kind:
        return ""
    try:
        async with asyncio.timeout(.6):
            from bian_worker import Lane
            if isinstance(gate,Lane):
                return kind if await gate.infer([audio]) else ""
            return kind if await asyncio.to_thread(gate.match, audio) else ""
    except (TimeoutError, RuntimeError, ValueError, KeyError, TypeError):
        return ""


def _unique(pairs):
    out = {}
    for key, value in pairs:
        if key in out:
            raise ValueError("conflicting fields")
        out[key] = value
    return out


def _fresh(data, voice, now):
    if not isinstance(data, dict):
        raise ValueError("invalid status section")
    for key, expected in (("device_id", voice.g.device), ("client_id", voice.g.client),
                          ("session_id", voice.session)):
        if key in data and data[key] != expected:
            raise ValueError("wrong peer")
    if any(data.get(k, True) is not True for k in ("available", "supported", "valid")):
        raise ValueError("unavailable reading")
    # The S3 synchronous tool reads on demand. Never use cached replies.
    for key in ("sampled_at", "observed_at", "timestamp"):
        if key in data and (type(data[key]) not in (int, float) or not 0 <= now-data[key] <= MAX_AGE):
            raise ValueError("stale reading")
    if (data.get("online", True) is not True or data.get("stale", False) is not False
            or data.get("cached", False) is not False):
        raise ValueError("no live reading")


def readings(result, voice, *, freshness=None):
    if not isinstance(result, dict) or result.get("isError", False) is not False:
        raise ValueError("device error")
    content = result["content"]
    if (not isinstance(content, list) or len(content) != 1 or content[0].get("type") != "text"
            or not isinstance(content[0]["text"], str) or len(content[0]["text"]) > 8192):
        raise ValueError("invalid status shape")
    data = json.loads(content[0]["text"], object_pairs_hook=_unique)
    if "structuredContent" in result:
        # Python equality treats True as 1. Require identical JSON types as well as values.
        structured = json.dumps(result["structuredContent"], sort_keys=True, allow_nan=False)
        if structured != json.dumps(data, sort_keys=True, allow_nan=False):
            raise ValueError("ambiguous status")
    now = time.time()
    _fresh(data, voice, now)
    values = {}
    for group, key in (("battery", "level"), ("audio_speaker", "volume")):
        if group not in data:
            continue
        _fresh(data[group], voice, now)
        value = data[group][key]
        if type(value) is not int or not 0 <= value <= 100:
            raise ValueError("invalid level")
        # The tool reports normalized 0..100 levels. Never interpret a voltage,
        # dB, charging flag, or an explicitly unsupported placeholder as one.
        section = data[group]
        for flag in (group+"_supported", group+"_available", "has_"+group):
            if data.get(flag, True) is not True:
                raise ValueError("unsupported sensor")
        for name in ("unit", key+"_unit"):
            if name in section and section[name] not in ("%", "percent", "％"):
                raise ValueError("unexpected sensor unit")
        for name in ("percent", "percentage"):
            if name in section and (type(section[name]) is not int or section[name] != value):
                raise ValueError("conflicting percentage")
        values[key] = value
    battery = data.get("battery", {})
    if (any(type(battery.get(k, False)) is not bool for k in ("charging", "discharging"))
            or battery.get("charging") and battery.get("discharging")):
        raise ValueError("conflicting battery state")
    if freshness:
        # Publish only the remaining lifetime, never the private response or identity.
        stamps = [section[key] for section in (data, battery, data.get("audio_speaker", {}))
                  for key in ("sampled_at", "observed_at", "timestamp") if key in section]
        freshness(MAX_AGE - (now - min(stamps, default=now)))
    return values


def render(kind, state):
    if kind not in ("overview", "battery", "volume"):
        raise ValueError("unknown status")
    parts = []
    if kind != "battery":
        if "volume" not in state:
            return "设备没有提供音量。", "unavailable"
        parts.append(f"音量{state['volume']}")
    if kind != "volume":
        if "level" not in state:
            return "设备没有提供电量。", "unavailable"
        parts.append(f"电量百分之{state['level']}")
    return "，".join(parts)+"。", "verified"


async def pairing(voice):
    data = await voice.sync_hub()
    epoch = data.get("epoch")
    if (data.get("paired") is True and data.get("ok") is True
            and isinstance(epoch, str) and epoch):
        return epoch
    return None


async def query(voice, kind, turn, *, accept=None, freshness=None):
    return await _query(voice, kind, turn, None, accept, freshness)


async def probe(voice, kind, epoch, turn):
    if kind not in ("paired", "battery", "volume", "levels") or not isinstance(epoch, str) or not epoch:
        return None
    return await _query(voice, kind, turn, epoch)


async def _query(voice, kind, turn, required_epoch, accept=None, freshness=None):
    """Read over the authenticated WS and check the same pairing before and after."""
    gateway = voice.g
    bridge = gateway.link.socket
    unavailable = None if required_epoch else ("没有核实到当前设备的状态。", "unavailable")
    start = time.monotonic()

    def current():
        return (gateway.active is voice and voice.valid() and not voice.ws.closed
                and not voice.block_shared and bridge is not None
                and not bridge.closed and gateway.link.socket is bridge
                and time.monotonic()-start < MAX_AGE)

    async def paired():
        epoch = await pairing(voice)
        if accept and not accept(epoch):
            return None
        return epoch

    if not current():
        return unavailable
    key = turn.attempt("tool", "local")
    count = 0
    try:
        async with asyncio.timeout(MAX_AGE):
            if voice.discovery:
                await asyncio.shield(voice.discovery)
            if kind != "paired" and TOOL not in voice.tools:
                return unavailable
            epoch = await paired()
            if not epoch or not current() or required_epoch and epoch != required_epoch:
                return unavailable
            if kind == "paired" and required_epoch:
                return {}
            count = 1
            result = await voice.rpc("tools/call", name=TOOL, arguments={})
            # Reject future samples on arrival, and stale ones after the second pairing check.
            readings(result, voice)
            if not current() or await paired() != epoch or not current():
                return unavailable
            state = readings(result, voice, freshness=freshness)
            if required_epoch:
                # Conditions need positive evidence of sampling time, beyond an RPC round trip.
                doc = json.loads(result["content"][0]["text"], object_pairs_hook=_unique)
                # One synchronous RPC, not two readings stitched across time or devices.
                values, stamps = {}, set()
                for sensor, section, key_name in (("battery","battery","level"),
                                                  ("volume","audio_speaker","volume")):
                    if kind not in ("levels", sensor):
                        continue
                    observed = {d[k] for d in (doc, doc[section])
                                for k in ("sampled_at", "observed_at", "timestamp") if k in d}
                    if not observed:
                        return None
                    stamps.update(observed)
                    values[sensor] = state[key_name]
                if len(stamps) != 1:
                    return None
                return dict(value=values if kind == "levels" else values[kind],
                            age=time.time()-min(stamps))
            return render(kind, state)
    except (TimeoutError, ValueError, KeyError, IndexError, TypeError, AttributeError,
            RecursionError, OverflowError, OSError, RuntimeError):
        return unavailable
    finally:
        turn.record(key, "local", calls=count)


def secondary_read(primary, alternative, *, explicit, follow):
    """An alternative may replace a missing read-only body, never a speaker or grant."""
    if not alternative or not primary:
        return ""
    for value in (primary, alternative):
        raw = compact(value)
        if (any(p.search(raw) for p in (QUOTED, SIDE, NEGATIVE, CONTROL))
                or re.search(r"说|喊|老师|电视|此岸|花|小区|提到|同事|别人|转告|地名|朋友", raw)):
            return ""
    if question(primary) or greeting(primary):
        return ""
    direct = NAME.match(compact(primary))
    other = NAME.match(compact(alternative))
    if bool(direct) != bool(other):
        return ""
    if direct:
        if direct[0] != other[0]:
            return ""
    elif not (explicit or follow):
        return ""
    return "greeting" if greeting(alternative) else question(alternative)

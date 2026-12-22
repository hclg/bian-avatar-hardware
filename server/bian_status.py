"""Current paired voice device, read-only. Never forward private board fields."""
import asyncio
import json
import re
import time

from addressee_detector import NAME, compact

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


def _unique(pairs):
    out = {}
    for key, value in pairs:
        if key in out:
            raise ValueError("conflicting fields")
        out[key] = value
    return out


def readings(result, voice):
    if not isinstance(result, dict) or result.get("isError", False) is not False:
        raise ValueError("device error")
    content = result["content"]
    if (not isinstance(content, list) or len(content) != 1 or content[0].get("type") != "text"
            or not isinstance(content[0]["text"], str) or len(content[0]["text"]) > 8192):
        raise ValueError("invalid status shape")
    data = json.loads(content[0]["text"], object_pairs_hook=_unique)
    if not isinstance(data, dict) or result.get("structuredContent", data) != data:
        raise ValueError("ambiguous status")
    for key, expected in (("device_id", voice.g.device), ("client_id", voice.g.client),
                          ("session_id", voice.session)):
        if key in data and data[key] != expected:
            raise ValueError("wrong peer")
    # The S3 synchronous tool reads on demand. Never use cached replies.
    now = time.time()
    for key in ("sampled_at", "observed_at", "timestamp"):
        if key in data and (type(data[key]) not in (int, float) or not 0 <= now-data[key] <= MAX_AGE):
            raise ValueError("stale reading")
    if (data.get("online", True) is not True or data.get("stale", False) is not False
            or data.get("cached", False) is not False):
        raise ValueError("no live reading")
    values = {}
    for group, key in (("battery", "level"), ("audio_speaker", "volume")):
        if group not in data:
            continue
        value = data[group][key]
        if type(value) is not int or not 0 <= value <= 100:
            raise ValueError("invalid level")
        values[key] = value
    battery = data.get("battery", {})
    if (any(type(battery.get(k, False)) is not bool for k in ("charging", "discharging"))
            or battery.get("charging") and battery.get("discharging")):
        raise ValueError("conflicting battery state")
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


async def query(voice, kind, turn):
    """Read over the authenticated WS and check the same pairing before and after."""
    gateway = voice.g
    bridge = gateway.link.socket
    unavailable = "没有核实到当前设备的状态。", "unavailable"
    start = time.monotonic()

    def current():
        return (gateway.active is voice and voice.valid() and not voice.ws.closed
                and not voice.block_shared and bridge is not None
                and not bridge.closed and gateway.link.socket is bridge
                and time.monotonic()-start < MAX_AGE)

    async def paired():
        data = await voice.sync_hub()
        epoch = data.get("epoch")
        if (data.get("paired") is not True or data.get("ok") is not True
                or not isinstance(epoch, str) or not epoch):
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
            if TOOL not in voice.tools:
                return unavailable
            epoch = await paired()
            if not epoch or not current():
                return unavailable
            count = 1
            result = await voice.rpc("tools/call", name=TOOL, arguments={})
            state = readings(result, voice)
            if not current() or await paired() != epoch or not current():
                return unavailable
            return render(kind, state)
    except (TimeoutError, ValueError, KeyError, IndexError, TypeError, AttributeError,
            RecursionError, OverflowError, OSError, RuntimeError):
        return unavailable
    finally:
        turn.record(key, "local", calls=count)

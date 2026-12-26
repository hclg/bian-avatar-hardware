"""Local approved offline evaluation set. Never fetch audio, transcribe to disk or open a mic."""
import hashlib
import io
import json
from pathlib import Path
import re
import unicodedata
import wave

GROUPS = {"short_stop":"brake","named_greeting":"greeting","near":"ignore",
          "aside":"ignore","continuous":"ignore"}


def digest(data):
    return hashlib.sha256(data).hexdigest()


def verified(path,expected,limit=1048576):
    if (not re.fullmatch("[0-9a-f]{64}",expected) or path.is_symlink() or not path.is_file()
            or not 0<path.stat().st_size<=limit):
        raise ValueError("missing or invalid local material")
    data = path.read_bytes()
    if digest(data)!=expected:
        raise ValueError("wrong digest")
    return data


def pcm(folder,entry):
    fingerprint = entry["sha256"]
    if not re.fullmatch("[0-9a-f]{64}",fingerprint):
        raise ValueError("bad recording digest")
    data = verified(folder/(fingerprint+".wav"),fingerprint)
    with wave.open(io.BytesIO(data)) as src:
        n = src.getnframes()
        if ((src.getnchannels(),src.getsampwidth(),src.getframerate(),src.getcomptype())!=(1,2,16000,"NONE")
                or not 0<n<=230400 or entry["group"]=="continuous" and n<160000):
            raise ValueError("unsupported recording")
        samples = src.readframes(n)
        if len(samples)!=2*n:
            raise ValueError("truncated recording")
        return samples


def inventory(path,expected,split):
    if split not in ("dev","test") or not path.is_absolute():
        raise ValueError("need absolute manifest and split")
    data = json.loads(verified(path,expected))
    if (set(data)!={"approved","purpose","rights_sha256","items"} or data["approved"] is not True
            or data["purpose"]!="offline-evaluation" or not 2<=len(data["items"])<=1000):
        raise ValueError("missing permission or invalid inventory")
    # The digest freezes a local permission record. A human must check rights and labels.
    verified(path.parent/"rights.txt",data["rights_sha256"])
    groups = {"dev":set(),"test":set()}
    speakers = {}
    phrases = {}
    seen = set()
    total = 0
    selected = []
    for entry in data["items"]:
        if set(entry)!={"group","speaker","split","sha256","reference"}:
            raise ValueError("invalid sample")
        name,side,subject = entry["group"],entry["split"],entry["speaker"]
        text = entry["reference"]
        normalized = re.sub(r"\W","",unicodedata.normalize("NFKC",text)).casefold()
        if (name not in GROUPS or side not in groups or not normalized or len(text)>500
                or not re.fullmatch("[0-9a-f]{32}",subject)
                or speakers.setdefault(subject,side)!=side
                or phrases.setdefault(normalized,side)!=side):
            raise ValueError("bad split, label or overlapping speaker/prompt")
        samples = pcm(path.parent,entry)
        key = digest(samples)
        if key in seen or not any(samples):
            raise ValueError("duplicate or empty recording")
        seen.add(key)
        groups[side].add(name)
        if side==split:
            selected.append(entry)
            total += len(samples)
    if not all(groups.values()):
        raise ValueError("empty split")
    return selected,dict(seconds=round(total/32000,3),groups=sorted(groups[split]),
                         complete=all(g==set(GROUPS) for g in groups.values()))

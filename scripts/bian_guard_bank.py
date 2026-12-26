"""Build a local synthetic feature bank from trusted offline eSpeak. Never open a microphone."""
import argparse
import hashlib
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"server"))
from bian_spot import Guard,guard_bank,guard_inputs,pack_guard


def prepare(binary,data,output):
    if not output.is_absolute() or output.exists() or output.is_symlink():
        raise ValueError("use a new absolute output file")
    tts = dict(binary=str(binary),data=str(data),engine="espeak-ng")
    inputs = guard_inputs(tts)
    model = Guard(tts,enhanced=True)
    blob = pack_guard(model,inputs)
    digest = hashlib.sha256(blob).hexdigest()
    with output.open("xb") as stream:
        stream.write(blob)
    rebuilt = guard_bank(tts,output,digest)
    if pack_guard(rebuilt,inputs)!=blob:
        raise ValueError("feature round trip failed")
    return digest


if __name__=="__main__":
    parser = argparse.ArgumentParser()
    for name in ("binary","data","output"):
        parser.add_argument("--"+name,type=Path,required=True)
    args = parser.parse_args()
    print(prepare(args.binary,args.data,args.output))

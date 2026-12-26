"""Pipe substitute only. Never loaded by the gateway or selected via configuration."""
import json
import os
import sys
import time


def multi(src,kind,mode):
    for line in src:
        n,sizes,*options = json.loads(line)
        if not sizes:
            count = 0
            while True:
                header = src.read(4)
                if len(header)!=4:
                    return
                size = int.from_bytes(header,"big",signed=True)
                if size<=0:
                    break
                if len(src.read(size))!=size:
                    return
                count += 1
                if mode=="early":
                    print(json.dumps([n,"stop"]),flush=True)
                    break
                print(n,count,flush=True)
            if mode=="early":
                continue
        elif len(src.read(sum(sizes)))!=sum(sizes):
            return
        if mode=="exit":
            sys.exit(23)
        if mode=="hang":
            time.sleep(60)
        if mode=="late":
            time.sleep(.27)
        if mode=="memory":
            reserved = bytearray(56*1024*1024)
            time.sleep(5)
        if mode=="wrong":
            n += 1
        cue = "stop" if mode in ("stop","late") else None
        if kind=="asr":
            result = [n,"急停" if cue else "彼岸你好",False,False,""]
        elif kind in ("wake","names"):
            result = [n,False]
        elif kind=="open_zh":
            result = [n,[cue,""]]
        else:
            result = [n,cue]
        print(json.dumps(result),flush=True)


def main():
    mode = sys.argv[1]
    src = sys.stdin.buffer
    guard,config = json.loads(src.readline())
    if mode.startswith("test-"):
        mode = json.loads(mode[5:]).get(config["lane"],"ok")
    if "BIAN_ROVER_TOKEN" in os.environ or "PYTHONPATH" in os.environ:
        sys.exit(20)
    if mode=="fail":
        sys.exit(21)
    if mode=="enroll":
        # Stand in for eSpeak inside the guard. Self-expires even on the broken path.
        import subprocess
        with subprocess.Popen([sys.executable,"-I","-B","-c","import time; time.sleep(2)"],
                              stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,
                              stderr=subprocess.DEVNULL) as child:
            child.wait()
        sys.exit(24)
    if mode=="no_ready":
        time.sleep(60)
    print("ready",flush=True)
    if mode=="idle_exit":
        # Let the probe sample this exact child before arming the idle exit.
        if src.readline()!=b"exit\n":
            sys.exit(25)
        time.sleep(.06)
        sys.exit(22)
    if "lane" in config:
        return multi(src,config["lane"],mode)
    while line:=src.readline():
        n,lengths = json.loads(line)
        if not lengths:
            count = 0
            while True:
                header = src.read(4)
                if not header:
                    return
                length = int.from_bytes(header,"big",signed=True)
                if length<=0:
                    print(json.dumps([n,"done" if not length else "discard",False,False,""]),flush=True)
                    break
                if len(src.read(length))!=length:
                    return
                count += 1
                if mode=="hang":
                    time.sleep(60)
                print(n,count+int(mode=="wrong"),flush=True)
            continue
        if len(src.read(sum(lengths)))!=sum(lengths):
            return
        if mode=="exit":
            sys.exit(23)
        if mode=="hang":
            time.sleep(60)
        if mode=="late":
            time.sleep(.18)
        if mode=="delay":
            time.sleep(.05)
        if mode=="wrong":
            n += 1
        if mode=="oversize":
            print("x"*48000,flush=True)
            continue
        if mode=="pressure":
            buffer = bytearray(24*1024*1024)
            time.sleep(.4)
        result = [n,"stop"] if guard else [n,"急停" if mode=="delay" else "彼岸你好",False,False,""]
        print(json.dumps(result),flush=True)


if __name__=="__main__":
    main()

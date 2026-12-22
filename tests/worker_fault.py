"""Pipe substitute only. Never loaded by the gateway or selected via configuration."""
import json
import os
import sys
import time


def main():
    mode = sys.argv[1]
    src = sys.stdin.buffer
    guard,_ = json.loads(src.readline())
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
        time.sleep(.06)
        sys.exit(22)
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

#!/bin/sh
set -eu
exec /usr/bin/python3 -IB -c '
import socket, sys
with socket.socket(socket.AF_UNIX) as s:
    s.settimeout(9)
    s.connect("/run/bian-melo/voice.sock")
    s.sendall(sys.stdin.buffer.read(2049))
    s.shutdown(socket.SHUT_WR)
    wav = s.makefile("rb").read(4000001)
    if not wav.startswith(b"RIFF") or len(wav)>4000000:
        sys.exit(1)
    sys.stdout.buffer.write(wav)
'

#!/usr/bin/env python3
"""
Bian Rover V1.5 — Silent Background Supervisor Daemon (Windows)
Keeps WSL `xiaozhi-server` (app.py) and Windows `tcp_forwarder.py` alive in the background
with zero visible console windows, automatic crash recovery, and clean stop via PID/stop flag.
"""

import os
import subprocess
import sys
import time
from pathlib import Path

BASE_DIR = Path(r"C:\Users\HCLG\Projects\xiaozhi-server")
TMP_DIR = BASE_DIR / "tmp"
TMP_DIR.mkdir(parents=True, exist_ok=True)
PID_FILE = TMP_DIR / "bian_daemon.pid"
STOP_FILE = TMP_DIR / "bian_daemon.stop"
LOG_FILE = TMP_DIR / "bian_daemon.log"
VENV_PYTHON = BASE_DIR / ".venv" / "Scripts" / "python.exe"
CREATE_NO_WINDOW = 0x08000000


def log(msg: str) -> None:
    ts = time.strftime("%Y-%m-%d %H:%M:%S")
    line = f"[{ts}] {msg}\n"
    try:
        with open(LOG_FILE, "a", encoding="utf-8") as f:
            f.write(line)
    except Exception:
        pass


def stop_existing_wsl_server() -> None:
    try:
        subprocess.run(
            ["wsl", "-d", "Ubuntu", "bash", "-c", "killall python3 2>/dev/null || true"],
            creationflags=CREATE_NO_WINDOW,
            timeout=10,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    except Exception:
        pass


def start_wsl_server() -> subprocess.Popen:
    out_log = open(TMP_DIR / "xiaozhi_server.log", "a", encoding="utf-8")
    return subprocess.Popen(
        [
            "wsl",
            "-d",
            "Ubuntu",
            "bash",
            "-c",
            "cd /mnt/c/Users/HCLG/Projects/xiaozhi-server && exec python3 app.py",
        ],
        creationflags=CREATE_NO_WINDOW,
        stdout=out_log,
        stderr=subprocess.STDOUT,
    )


def start_forwarder() -> subprocess.Popen:
    out_log = open(TMP_DIR / "tcp_forwarder.log", "a", encoding="utf-8")
    return subprocess.Popen(
        [str(VENV_PYTHON), "-u", str(BASE_DIR / "tcp_forwarder.py")],
        cwd=str(BASE_DIR),
        creationflags=CREATE_NO_WINDOW,
        stdout=out_log,
        stderr=subprocess.STDOUT,
    )


def start_pc_agent() -> subprocess.Popen:
    out_log = open(TMP_DIR / "pc_agent.log", "a", encoding="utf-8")
    return subprocess.Popen(
        [str(VENV_PYTHON), "-u", str(BASE_DIR / "pc_control_agent.py")],
        cwd=str(BASE_DIR),
        creationflags=CREATE_NO_WINDOW,
        stdout=out_log,
        stderr=subprocess.STDOUT,
    )


def start_cloud_tunnel() -> subprocess.Popen:
    out_log = open(TMP_DIR / "cloud_tunnel.log", "a", encoding="utf-8")
    return subprocess.Popen(
        [
            "ssh",
            "-N",
            "-o", "ServerAliveInterval=30",
            "-o", "ServerAliveCountMax=3",
            "-o", "ExitOnForwardFailure=yes",
            "-o", "ConnectTimeout=10",
            "-R", "18010:127.0.0.1:8010",
            "gcp-tokyo",
        ],
        creationflags=CREATE_NO_WINDOW,
        stdout=out_log,
        stderr=subprocess.STDOUT,
    )


def main() -> None:
    if STOP_FILE.exists():
        STOP_FILE.unlink(missing_ok=True)
    PID_FILE.write_text(str(os.getpid()), encoding="utf-8")
    log(f"Bian Rover Supervisor started (PID={os.getpid()})")

    stop_existing_wsl_server()
    time.sleep(0.5)

    # Start tcp_forwarder FIRST so it claims 0.0.0.0:8000/8003 before WSL wslrelay grabs 127.0.0.1!
    fwd_proc = start_forwarder()
    pc_proc = start_pc_agent()
    tun_proc = start_cloud_tunnel()
    time.sleep(1.0)
    wsl_proc = start_wsl_server()
    log(f"Spawned tcp_forwarder(PID={fwd_proc.pid}), pc_agent(PID={pc_proc.pid}), tunnel(PID={tun_proc.pid}), wsl_server(PID={wsl_proc.pid})")

    try:
        while not STOP_FILE.exists():
            if wsl_proc.poll() is not None:
                log(f"WSL xiaozhi-server exited (code={wsl_proc.returncode}), restarting in 3s...")
                time.sleep(3)
                if STOP_FILE.exists():
                    break
                wsl_proc = start_wsl_server()
                log(f"Restarted wsl_server(PID={wsl_proc.pid})")
            if fwd_proc.poll() is not None:
                log(f"tcp_forwarder exited (code={fwd_proc.returncode}), restarting in 2s...")
                time.sleep(2)
                if STOP_FILE.exists():
                    break
                fwd_proc = start_forwarder()
                log(f"Restarted tcp_forwarder(PID={fwd_proc.pid})")
            if pc_proc.poll() is not None:
                log(f"pc_control_agent exited (code={pc_proc.returncode}), restarting in 2s...")
                time.sleep(2)
                if STOP_FILE.exists():
                    break
                pc_proc = start_pc_agent()
                log(f"Restarted pc_agent(PID={pc_proc.pid})")
            if tun_proc.poll() is not None:
                log(f"cloud_tunnel exited (code={tun_proc.returncode}), reconnecting in 8s...")
                time.sleep(8)
                if STOP_FILE.exists():
                    break
                tun_proc = start_cloud_tunnel()
                log(f"Restarted cloud_tunnel(PID={tun_proc.pid})")
            time.sleep(2)
    finally:
        log("Stop requested, shutting down child processes...")
        for p in (fwd_proc, pc_proc, tun_proc, wsl_proc):
            try:
                p.terminate()
            except Exception:
                pass
        stop_existing_wsl_server()
        PID_FILE.unlink(missing_ok=True)
        STOP_FILE.unlink(missing_ok=True)
        log("Supervisor stopped cleanly.")


if __name__ == "__main__":
    main()

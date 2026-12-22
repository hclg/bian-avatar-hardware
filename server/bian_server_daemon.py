#!/usr/bin/env python3
"""
Bian Rover V1.5 — Silent Background Supervisor Daemon (Windows)
Keeps WSL `xiaozhi-server` (app.py) and Windows `tcp_forwarder.py` alive in the background
with zero visible console windows, automatic crash recovery, and clean stop via PID/stop flag.
"""

if __name__ == "__main__":
    import os
    if os.environ.get("BIAN_LEGACY_OPT_IN") != "1":
        raise SystemExit("Legacy entry disabled. Use server/bian_runtime.py and docs/OPERATIONS.md")


import os
import subprocess
import json
import urllib.request
import psutil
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
    # Only the Python app whose exact working directory belongs to Bian.
    script = """
import os, signal, time
from pathlib import Path
root = Path('/mnt/c/Users/HCLG/Projects/xiaozhi-server')
def matches(proc):
    try:
        return (proc.joinpath('cwd').resolve() == root and
                proc.joinpath('cmdline').read_bytes().split(bytes(1))[:2] == [b'python3', b'app.py'])
    except OSError:
        return False
for proc in Path('/proc').glob('[0-9]*'):
    if matches(proc):
        os.kill(int(proc.name), signal.SIGTERM)
        for _ in range(50):
            if not matches(proc):
                break
            time.sleep(.1)
"""
    subprocess.run(["wsl", "-d", "Ubuntu", "--", "python3", "-c", script],
                   creationflags=CREATE_NO_WINDOW, timeout=15, check=True,
                   stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL)


_HTTP = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def hub_ready():
    try:
        with _HTTP.open("http://127.0.0.1:8010/health", timeout=1.5) as response:
            data = json.load(response)
            return data.get("ok") is True and data.get("agent") == "Bian-Hub-V4"
    except (OSError, ValueError, AttributeError):
        return False


def retire_unready_hub(proc):
    # The venv executable on Windows can be a launcher with one Python child.
    # Only touch our own exact Hub script, never whatever owns the TCP port.
    if proc.poll() is not None:
        return
    try:
        root = psutil.Process(proc.pid)
        script = str(BASE_DIR / "pc_control_agent.py")
        if root.ppid() != os.getpid() or script not in root.cmdline():
            return
        for child in root.children():
            if child.name().lower() == "python.exe" and script in child.cmdline():
                child.terminate()
        try:
            proc.wait(timeout=2)
        except subprocess.TimeoutExpired:
            proc.terminate()
    except (psutil.Error, OSError) as err:
        log(f"Hub recovery deferred: {type(err).__name__}")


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
        stdin=subprocess.DEVNULL,
        stdout=out_log,
        stderr=subprocess.STDOUT,
    )


def start_forwarder() -> subprocess.Popen:
    out_log = open(TMP_DIR / "tcp_forwarder.log", "a", encoding="utf-8")
    return subprocess.Popen(
        [str(VENV_PYTHON), "-u", str(BASE_DIR / "tcp_forwarder.py")],
        cwd=str(BASE_DIR),
        creationflags=CREATE_NO_WINDOW,
        stdin=subprocess.DEVNULL,
        stdout=out_log,
        stderr=subprocess.STDOUT,
    )


def start_pc_agent() -> subprocess.Popen:
    out_log = open(TMP_DIR / "pc_agent.log", "a", encoding="utf-8")
    return subprocess.Popen(
        [str(VENV_PYTHON), "-u", str(BASE_DIR / "pc_control_agent.py")],
        cwd=str(BASE_DIR),
        creationflags=CREATE_NO_WINDOW,
        stdin=subprocess.DEVNULL,
        stdout=out_log,
        stderr=subprocess.STDOUT,
    )


def start_cloud_tunnel() -> subprocess.Popen:
    out_log = open(TMP_DIR / "cloud_tunnel.log", "a", encoding="utf-8")
    return subprocess.Popen(
        [
            "ssh",
            "-o", "BatchMode=yes",
            "-N",
            "-o", "ServerAliveInterval=30",
            "-o", "ServerAliveCountMax=3",
            "-o", "ExitOnForwardFailure=yes",
            "-o", "ConnectTimeout=10",
            "-R", "18010:127.0.0.1:8010",
            "gcp-tokyo",
        ],
        creationflags=CREATE_NO_WINDOW,
        stdin=subprocess.DEVNULL,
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

    retry_at = 0
    backoff = 8
    launched = time.monotonic()
    last_healthy = launched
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
            if hub_ready():
                last_healthy = time.monotonic()
            elif pc_proc.poll() is None and time.monotonic() - last_healthy > 45:
                log("Hub health failed for 45 seconds. Restarting our Hub only.")
                retire_unready_hub(pc_proc)
                last_healthy = time.monotonic()
            if pc_proc.poll() is not None:
                log(f"pc_control_agent exited (code={pc_proc.returncode}), restarting in 2s...")
                time.sleep(2)
                if STOP_FILE.exists():
                    break
                pc_proc = start_pc_agent()
                last_healthy = time.monotonic()
                log(f"Restarted pc_agent(PID={pc_proc.pid})")
            now = time.monotonic()
            if tun_proc.poll() is not None:
                if not retry_at:
                    retry_at = now + backoff
                    log(f"Tunnel offline. Retrying in {backoff}s")
                    backoff = min(backoff * 2, 300)
                elif now >= retry_at:
                    tun_proc = start_cloud_tunnel()
                    launched = now
                    retry_at = 0
            elif now - launched > 120:
                backoff = 8
            time.sleep(2)
    finally:
        log("Stop requested, shutting down child processes...")
        for p in (fwd_proc, pc_proc, tun_proc, wsl_proc):
            try:
                p.terminate()
            except Exception:
                pass
        try:
            stop_existing_wsl_server()
        except (OSError, subprocess.SubprocessError) as error:
            log(f"WSL stop incomplete: {error.__class__.__name__}")
        PID_FILE.unlink(missing_ok=True)
        STOP_FILE.unlink(missing_ok=True)
        log("Supervisor stopped cleanly.")


if __name__ == "__main__":
    main()

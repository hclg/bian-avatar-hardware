"""Fixed, offline POSIX host matrix. Only local fixtures and ephemeral loopback peers."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time
import unittest

import psutil

ROOT = Path(__file__).resolve().parents[1]
MODES = ("hang", "exit", "wrong", "late", "abort", "memory", "fail")


def ms(start):
    return round(1000 * (time.monotonic() - start), 2)


def released(port):
    with socket.socket() as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            sock.bind(("127.0.0.1", port))
            sock.listen(1)
            return True
        except OSError:
            return False


def link(inject):
    """Exercise the packaged processes with the same deadlines as the delivery test."""
    sys.path.insert(0, str(ROOT / "tests"))
    from test_bian_process import SplitRuntime

    class Injected(Exception):
        pass

    class Timed(SplitRuntime):
        step = "prepare"
        began = time.monotonic()
        ports = ()
        durations = {}
        owned = []

        def stage(self, name):
            self.durations[self.step] = ms(self.began)
            self.step, self.began = name, time.monotonic()
            if inject and name == "exchange":
                raise Injected()

        async def start(self, *args):
            child = await super().start(*args)
            self.owned.append(child)
            return child

    case = Timed("test_packaged_roundtrip_and_unpair")

    class Result(unittest.TestResult):
        first = None
        injected = False

        def issue(self, test, error):
            if self.first is None:
                self.first = case.step
                self.injected = error[0] is Injected
                case.stage("reap")
            self.errors.append((test, self.first))

        addFailure = addError = issue

    result = Result()
    case.run(result)
    case.stage("done")
    freed = sum(released(port) for port in case.ports)
    reaped = sum(p.returncode is not None for p in case.owned)
    clean = freed == 3 and reaped == 2 and not any(Path(os.environ["TMPDIR"]).iterdir())
    expected = result.injected and result.first == "exchange" and len(result.errors) == 1
    ok = clean and (expected if inject else result.wasSuccessful() and not result.skipped)
    print(json.dumps(dict(ok=ok, first=result.first, ms=case.durations, ports_free=freed,
                          reaped=reaped, errors=len(result.errors), clean=clean)))
    return int(not ok)


def environment(folder):
    return dict(PATH=os.environ["PATH"], HOME=str(folder), USERPROFILE=str(folder),
                TMPDIR=str(folder), TEMP=str(folder), TMP=str(folder),
                OPENBLAS_NUM_THREADS="1", OMP_NUM_THREADS="1", VECLIB_MAXIMUM_THREADS="1")


def prepare(folder, options, row):
    kit = [sys.executable, "-I", "-B", "-c",
           "import sys,runpy;sys.path.insert(0,'scripts');"
           "runpy.run_path(sys.argv.pop(1),run_name='__main__')", "scripts/bian_kit.py"]
    for role in ("gateway", "hub"):
        gateway = role == "gateway"
        media = folder / (role + "-media")
        extra = ["--speech-wheels", options.speech_wheels] if gateway else ["--nuget", options.feed]
        times = row[role] = {}

        def run(action, *args):
            row["stage"] = role + "_" + action
            start = time.monotonic()
            try:
                subprocess.run([*kit, action, media, *args], cwd=ROOT, check=True, timeout=90,
                               env=environment(folder), stdout=subprocess.DEVNULL,
                               stderr=subprocess.DEVNULL)
            finally:
                times[action + "_ms"] = ms(start)

        run("prepare", "--offline", "--role", role, "--target", "host", "--wheels", options.wheels, *extra)
        times["digest"] = hashlib.sha256((media / "manifest.json").read_bytes()).hexdigest()
        run("verify", "--digest", times["digest"])
        run("install", folder / role, "--digest", times["digest"], *(["--with-speech"] if gateway else []))
    row["stage"] = "installed"


def probe_summary(rows, failure, code, inject):
    totals = {k: sum(r[k] for r in rows) for k in
              ("n", "peers", "starts", "reaped", "peer_starts", "peer_reaped", "rejected")}
    if failure:
        totals["first"] = failure
    if inject:
        after = (failure or {}).get("peer_cleanup", {})
        ok = (code == 1 and not rows and failure and failure["stage"] == "peer_startup"
              and failure["peer"]["state"] == "disabled" and "target" not in failure
              and after.get("starts") == after.get("reaped") == 3 and after.get("state") == "closed")
    else:
        ok = (code == 0 and not failure and tuple(r["mode"] for r in rows) == MODES
              and totals["starts"] == 165 and totals["rejected"] == 352
              and all(r["n"] == r["peers"] == 11 and r["starts"] == r["reaped"]
                      and r["peer_starts"] == r["peer_reaped"] == 1 for r in rows))
    totals["ok"] = bool(ok)
    totals["max_peer_ready_ms"] = max((r["peer_ready_ms"] for r in rows), default=None)
    return totals


def limited(command):
    # No global changes, no external PID, no change to any probe deadline.
    import resource
    limits = {}
    for key, kind, cap in (("files", resource.RLIMIT_NOFILE, 48), ("cpu_s", resource.RLIMIT_CPU, 15)):
        soft, hard = resource.getrlimit(kind)
        resource.setrlimit(kind, (cap if soft == resource.RLIM_INFINITY else min(soft, cap), hard))
        limits[key] = resource.getrlimit(kind)[0]
    print(json.dumps(limits), flush=True)
    if command not in (["-B", "tests/multi_probe.py", "--faults"], ["-I", "-B", __file__, "--link"]):
        raise SystemExit("unknown matrix child")
    os.execv(sys.executable, [sys.executable, *command])

def observe(cmd, cwd, env, timeout, row):
    with tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err:
        start = time.monotonic()
        proc = subprocess.Popen(cmd, cwd=cwd, env=env, stdout=out, stderr=err)
        row["spawn_ms"] = ms(start)
        children = set()
        root = psutil.Process(proc.pid)
        peak = 0
        try:
            while proc.poll() is None:
                if time.monotonic() - start >= timeout:
                    row["timeout"] = True
                    break
                try:
                    live = root.children(recursive=True)
                    children.update(live)
                    peak = max(peak, sum(p.memory_info().rss for p in [root, *live]))
                except psutil.NoSuchProcess:
                    pass
                time.sleep(.025)
        finally:
            if proc.poll() is None:
                try:
                    children.update(root.children(recursive=True))
                except psutil.NoSuchProcess:
                    pass
                proc.kill()
            proc.wait(timeout=3)
            leaked = [p for p in children if p.is_running()]
            row.update(code=proc.returncode, elapsed_ms=ms(start), peak_mib=round(peak / 2**20, 1),
                       observed=len(children), leaked=len(leaked))
            for p in leaked:  # psutil checks creation time. Only descendants of this run.
                try:
                    p.kill()
                except psutil.NoSuchProcess:
                    pass
            if leaked:
                row["remaining"] = len(psutil.wait_procs(leaked, timeout=3)[1])
        out.seek(0)
        err.seek(0)
        return [json.loads(line) for line in out], [json.loads(line) for line in err if line.startswith(b"{")]


def attempt(root, group, label, kind, opus):
    inject = group == "injected"
    restricted = group == "restricted"
    gateway = root / "gateway"
    work = root / (group + "-" + kind)
    row = dict(pair=label, group=group, kind=kind, ok=False)
    try:
        work.mkdir()
        env = environment(work)
        if kind == "link":
            env.update(BIAN_TEST_GATEWAY_PACKAGE=str(gateway), BIAN_TEST_HUB_PACKAGE=str(root / "hub"),
                       BIAN_TEST_OPUS=str(opus))
            cmd = [sys.executable, "-I", "-B", __file__, "--link"]
        else:
            cmd = [gateway / ".venv/bin/python", "-B", "tests/multi_probe.py", "--faults"]
        if inject:
            cmd.append("--inject-peer-startup" if kind == "probe" else "--drop")
        if restricted:
            cmd[1:1] = ["-I", "-B", __file__, "--limited"]
        lines, errors = observe(cmd, gateway if kind == "probe" else work, env,
                                90 if kind == "probe" else 30, row)
        if restricted:
            row["limits"] = lines.pop(0)
        if kind == "probe":
            row.update(probe_summary(lines, errors[0] if errors else None, row["code"], inject))
            row["ok"] &= len(errors) == int(inject)
        else:
            data, = lines
            row.update(data)
            row["ok"] &= row["code"] == 0
        row["ok"] &= not row["leaked"] and not row.get("timeout")
    except Exception as error:
        row.update(ok=False, error=type(error).__name__)
    finally:
        try:
            work.rmdir()  # detect leftover state before enclosing cleanup
            row["empty"] = True
        except OSError:
            row.update(empty=False, ok=False)
    return row


def matrix(options, base, report):
    pairs = {}
    for label in ("A", "B"):
        root = base / label
        root.mkdir()
        row = report["builds"][label] = {}
        try:
            prepare(root, options, row)
            pairs[label] = root
        except Exception as error:
            row["error"] = type(error).__name__
    for group in ("cold", "injected", "normal", "restricted"):
        # One first run per installation, then one deliberately broken run.
        # Both remaining phases are fixed in advance, including after a failure.
        with ThreadPoolExecutor(max_workers=1 if group == "cold" else 4) as pool:
            jobs = [pool.submit(attempt, root, group, label, kind, options.opus)
                    for label, root in pairs.items() for kind in ("probe", "link")]
            report["runs"].extend(job.result() for job in jobs)
    return (len(report["runs"]) == 16 and all(r["ok"] for r in report["runs"])
            and all(report["builds"]["A"][r]["digest"] == report["builds"]["B"][r]["digest"]
                    for r in ("gateway", "hub")))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("wheels", "speech-wheels", "feed", "opus"):
        parser.add_argument("--" + name, type=lambda value: Path(value).resolve(strict=True), required=True)
    options = parser.parse_args()
    if os.name != "posix" or not __debug__ or sys.version_info[:2] != (3, 12):
        parser.error("requires POSIX, Python 3.12 and enabled assertions")
    report = dict(builds={}, runs=[], ok=False)
    try:
        with tempfile.TemporaryDirectory() as temp:
            passed = matrix(options, Path(temp), report)
        report["removed"] = not Path(temp).exists()
        report["ok"] = passed and report["removed"]
    finally:
        print(json.dumps(report, sort_keys=True))
    return int(not report["ok"])


if __name__ == "__main__":
    if sys.argv[1:2] == ["--limited"]:
        limited(sys.argv[2:])
    if sys.argv[1:2] == ["--link"]:
        sys.exit(link(sys.argv[2:] == ["--drop"]))
    sys.exit(main())

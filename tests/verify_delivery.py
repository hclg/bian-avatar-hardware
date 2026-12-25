"""Offline host regression on a clean checkout. No installed credentials or live services."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]


def exercise(args, temp):
    home = temp / "home"
    home.mkdir()
    env = {key: os.environ[key] for key in ("SYSTEMROOT", "WINDIR", "PATH", "DOTNET_ROOT")
           if key in os.environ}
    env.update(HOME=str(home), USERPROFILE=str(home), TMPDIR=str(temp), TMP=str(temp),
               TEMP=str(temp), DOTNET_CLI_HOME=str(home), DOTNET_CLI_TELEMETRY_OPTOUT="1",
               DOTNET_NOLOGO="1", NUGET_PACKAGES=str(temp / "packages"),
               BIAN_TEST_OPUS=str(args.opus.resolve(strict=True)),
               HTTP_PROXY="http://127.0.0.1:9", HTTPS_PROXY="http://127.0.0.1:9",
               NO_PROXY="localhost,127.0.0.1,::1")

    def run(*command, expected=0):
        result = subprocess.run([sys.executable, "-I", "-B", *command], env=env, cwd=ROOT)
        if result.returncode != expected:
            raise RuntimeError(f"unexpected exit {result.returncode} for {command[0]}")

    def gateway_files(folder):
        for name in ("docs/BOUNDED.md", "rover/UPSTREAM.md", "tests/proxy_offline.py",
                     "tests/companion_offline.py", "tests/companion_browser.py", "docs/CLOUD.md",
                     "runtime/companion/pair.png", "runtime/companion/star.png", "docs/PARITY.md",
                     "runtime/companion/index.html", "runtime/companion/app.js", "runtime/companion/app.css",
                     "runtime/ops/Caddyfile.owner", "server/bian_owner.py", "runtime/ops/Caddyfile", "server/bian_identity.py"):
            if (folder/name).read_bytes() != (ROOT/name).read_bytes():
                raise ValueError("incomplete gateway media")

    def suite(pattern):
        run("-W", "error", "-m", "unittest", "discover", "-s", "tests", "-p", pattern)

    def standalone(name):
        run("-c", "import sys,runpy;sys.path.insert(0,'tests');"
            "runpy.run_path(sys.argv.pop(1),run_name='__main__')", "tests/" + name)

    # -I removes script paths. Re-add only the repository script directory.
    runner = ("-c", "import sys,runpy;sys.path.insert(0,'scripts');"
              "runpy.run_path(sys.argv.pop(1),run_name='__main__')")
    kit = (*runner, "scripts/bian_kit.py")
    run(*runner, "scripts/check_bian_runtime.py")
    suite("test_bian*.py")
    standalone("test_bian_address.py")
    standalone("desktop_stop.py")
    standalone("desktop_manual.py")
    run(*runner, "scripts/bian_build.py", "desktop", "--source", args.feed.resolve(),
        "--output", temp / "wpf")
    desktop = (temp / "wpf/Bian_Desktop_V4.exe").read_bytes()
    if desktop[:2] != b"MZ":
        raise ValueError("missing desktop output")
    for asset in ("pair.png","star.png"):
        if desktop.count((ROOT/"runtime/companion"/asset).read_bytes()) != 1:
            raise ValueError("expected one embedded copy of "+asset)
    if args.targets:
        for role,target,options in (
                ("gateway","linux",("--speech-wheels",args.targets/"speech")),
                ("hub","windows",("--nuget",args.feed.resolve()))):
            media = temp/target
            run(*kit, "prepare", media, "--offline", "--role", role, "--target", target,
                "--wheels", args.targets/target, *options)
            digest = hashlib.sha256((media/"manifest.json").read_bytes()).hexdigest()
            run(*kit,"verify",media,"--digest",digest)
            if role == "gateway":
                gateway_files(media)
            print("PASS: offline CPython 3.12 dependency resolution and package integrity", target, role)
        # The lock includes both operating systems. A renamed Windows
        # extension retains its whitelisted digest but must fail on Linux.
        wrong = temp/"wrong"
        wrong.mkdir()
        for wheel in (args.targets/"windows").glob("*.whl"):
            shutil.copyfile(wheel,wrong/wheel.name.replace("win_amd64","manylinux_2_28_x86_64"))
        run(*kit,"prepare",temp/"spoof","--offline","--role","gateway","--target","linux",
            "--wheels",wrong,expected=1)
        if (temp/"spoof/manifest.json").exists():
            raise ValueError("relabeled binary accepted")
    for target in (("host", "linux") if args.targets else ("host",)):
        preview = temp/("preview-" + target)
        wheels = args.wheels if target == "host" else args.targets/"linux"
        run(*kit, "prepare", preview, "--offline", "--role", "gateway", "--target", target,
            "--preview-only", "--wheels", wheels.resolve())
        pin = hashlib.sha256((preview/"manifest.json").read_bytes()).hexdigest()
        run(*kit, "verify", preview, "--digest", pin)
        if (not (preview/"runtime/preview-only").is_file() or any((preview/name).exists()
                for name in ("runtime/ops", "runtime/companion", "bian-app", "data", "assets"))):
            raise ValueError("preview contains an active configuration or UI")
        if target == "host":
            dest = temp/"preview-checked"
            run(*kit, "install", preview, dest, "--digest", pin)
            python = dest/".venv"/("Scripts/python.exe" if os.name=="nt" else "bin/python")
            disabled = subprocess.run([python, "-B", "server/bian_runtime.py", "unused.toml"],
                                      cwd=dest, env=env, capture_output=True, timeout=5)
            if disabled.returncode != 2 or b"preview media cannot start" not in disabled.stderr:
                raise ValueError("preview started a persistent service")
            command = [python, "-I", "-B", "tests/preview_gateway.py", "--digest", pin,
                       "--opus", args.opus.resolve()]
            proof = subprocess.run(command, cwd=dest, env=env, capture_output=True, timeout=18, check=True)
            if json.loads(proof.stdout) != dict(manifest=pin, profile="preview-only", ready=True,
                    owner_revoked=True, offline=True, persistent_service=False, ui=False,
                    motion=False, device=False, bridge=False):
                raise ValueError("unexpected private preview state")
            (dest/"server/bian_owner.py").write_bytes(b"")
            bad = subprocess.run(command, cwd=dest, env=env, capture_output=True, timeout=5)
            if bad.returncode == 0 or b"installed file" not in bad.stderr:
                raise ValueError("preview accepted a damaged installation")
        print("PASS: offline private backend preview", target, pin)
    for role in ("gateway", "hub"):
        media = temp / role
        install = temp / (role + "-installed")
        extra = ("--nuget", args.feed.resolve()) if role == "hub" else ()
        with_speech = role == "gateway" and args.speech_wheels
        if with_speech:
            extra = ("--speech-wheels", args.speech_wheels.resolve())
        run(*kit, "prepare", media, "--offline", "--role", role, "--target", "host", "--wheels",
            args.wheels.resolve(), *extra)
        digest = hashlib.sha256((media / "manifest.json").read_bytes()).hexdigest()
        run(*kit, "verify", media, "--digest", digest)
        module = media / "server/bian_identity.py"
        saved = module.read_bytes()
        module.unlink()
        run(*kit, "install", media, install, "--digest", digest, expected=1)
        if install.exists():
            raise ValueError("missing module was staged")
        module.write_bytes(saved)
        speech = ("--with-speech",)
        if with_speech:
            names = media / "runtime/names.txt"
            source = names.read_bytes()
            names.unlink()
            run(*kit, "install", media, install, "--digest", digest, *speech, expected=1)
            if install.exists():
                raise ValueError("missing name gate was staged")
            names.write_bytes(source)
            wheel = next((media / "speech-wheels").glob("*.whl"))
            saved = wheel.read_bytes()
            wheel.write_bytes(saved[:-1])
            run(*kit, "install", media, install, "--digest", digest, *speech, expected=1)
            if install.exists():
                raise ValueError("damaged speech media was staged")
            wheel.write_bytes(saved)
        else:
            run(*kit, "install", media, install, "--digest", digest, *speech, expected=1)
        run(*kit, "install", media, install, "--digest", digest, *(speech if with_speech else ()))
        python = install / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
        subprocess.run([python, "-I", "tests/inference_offline.py", "--help"],
                       cwd=install, env=env, check=True)
        subprocess.run([python, "-I", "tests/condition_eval.py"],
                       cwd=install, env=env, stdout=subprocess.DEVNULL, check=True)
        subprocess.run([python, "-I", "tests/condition_eval.py", "--numbers"],
                       cwd=install, env=env, stdout=subprocess.DEVNULL, check=True)
        stock = subprocess.run([python,"-I","tests/defaults_offline.py",role,
                                *(("--opus",args.opus.resolve()) if role=="gateway" else ())],
                               cwd=install,env=env,text=True,capture_output=True,check=True)
        if json.loads(stock.stdout)!=dict(role=role,offline=True,stock=True,loopback=True,
                                          paired=False,voice=False,motion=False):
            raise ValueError("stock example unavailable")
        print("PASS: offline stock configuration",role)
        probe = subprocess.run([python,"-I","tests/clock_selftest.py"],cwd=install,env=env,
                               text=True,capture_output=True,check=True)
        summary = json.loads(probe.stdout)
        if (summary["attempts"]!=2 or summary["simulated_receipts"]!=1
                or summary["unknown"]!=1 or summary["physical_stop_verified"]):
            raise ValueError("inconsistent kit diagnostics")
        if role=="gateway":
            gateway_files(install)
            if args.caddy:
                subprocess.run([python, "-I", "-B", "tests/proxy_offline.py",
                                "--caddy", args.caddy.resolve(strict=True), "--opus", args.opus.resolve()],
                               cwd=install, env=env, check=True, timeout=35)
                print("PASS: packaged Caddy HTTPS discovery, WSS, credentials and private paths")
            else:
                print("PENDING: provide --caddy for the isolated reverse proxy checks")
            missing = subprocess.run([python, "-B", "tests/recovery_eval.py", "--inventory"],
                                     cwd=install, env=env, text=True, capture_output=True,
                                     check=True, timeout=8)
            if json.loads(missing.stdout) != dict(status="not_evaluated", complete=False, groups=[], seconds=0):
                raise ValueError("missing human evaluation was marked complete")
            print("PENDING: human voice evaluation not run (no materials)")
            dialogue = subprocess.run([python, "-I", "-B", "tests/dialogue_offline.py",
                                       "--opus", args.opus.resolve()], cwd=install, env=env,
                                      text=True, capture_output=True, check=True, timeout=45)
            groups = json.loads(dialogue.stdout)
            if (set(groups) != {"control","replay"} or
                    any(row["task_passed"] != row["tasks"] or row["metered"] != 3
                        or row["launches"] != 1 or row["reads"] != 3 for row in groups.values())):
                raise ValueError("incomplete packaged dialogue controls")
            print("PASS: text-only paired dialogue controls and repeated delivery")
            audit = subprocess.run([python, "-I", "-B", "tests/dialogue_offline.py", "--reconcile",
                                    "--opus", args.opus.resolve()], cwd=install, env=env,
                                   text=True, capture_output=True, check=True, timeout=45)
            costs = json.loads(audit.stdout)
            for group in ("control", "replay"):
                row = costs[group]
                if (row["failures"] or row["received"] != dict(gateway=1, hub=2, planner=1)
                        or row["budget"]["matched"] != 3 or row["recorded_cost"] is not None
                        or row["by_stage"]["tool.mirror"]["not_sent"] != 1):
                    raise ValueError("incomplete two-ledger comparison")
            print("PASS: two-role credit and request reconciliation under replay")
            conditions = subprocess.run([python, "-I", "-B", "tests/compound_offline.py",
                                         "--opus", args.opus.resolve()], cwd=install, env=env,
                                        text=True, capture_output=True, check=True, timeout=30)
            data = json.loads(conditions.stdout)
            if (data["attempts"] or data["actions"] or data["passed"] != 14
                    or data["samples"] != 13 or data["reads"] != 5 or len(data["refused"]) != 12):
                raise ValueError("incomplete compound condition checks")
            print("PASS: offline paired AND/OR, cancellations and ambiguous inputs")
            natural = subprocess.run([python, "-I", "-B", "tests/routing_offline.py",
                                      "--opus", args.opus.resolve()], cwd=install, env=env,
                                     text=True, capture_output=True, check=True, timeout=30)
            data = json.loads(natural.stdout)
            if (data["calls"] or data["actions"] or data["passed"] != 30
                    or data["samples"] != 13 or data["reads"] != 8):
                raise ValueError("incomplete private text routes")
            print("PASS: ordinary paired checks over gateway and Windows stream without inference")
            memory = subprocess.run([python, "-I", "-B", "tests/memory_offline.py",
                                     "--opus", args.opus.resolve()], cwd=install, env=env,
                                    text=True, capture_output=True, check=True, timeout=45)
            matrix = json.loads(memory.stdout)
            rows = matrix["groups"]
            if (matrix["sdk"] != {"status": "not_run"} or len(rows) != 11
                    or rows["absent"]["attempts"] or rows["off"]["attempts"]
                    or sum(row["attempts"] for row in rows.values()) != 31
                    or sum(row["received"] for row in rows.values()) != 30
                    or any(row["checks"] != row["passed"] or row["unexpected_resends"]
                           or row["model_attempts"] or row["attempts"] != row["unpriced"]
                           or row["cloud_credits"] or row["service_cost"] is not None
                           or row["recorded_cost"] != (None if row["attempts"] else 0)
                           for row in rows.values())):
                raise ValueError("incomplete isolated memory checks")
            print("PASS: SQLite profiles and 11 optional mirror controls without SDK or external endpoints")
            snapshot = dict(timing=dict(columns=["us","stage","first_voiced_frame","frame"],dropped=0,
                                         events=[[1,"onset",1,1],[2,"stop_request",1,3]]))
            process = subprocess.run([python,"-I","server/bian_phase.py"],cwd=install,env=env,
                                     text=True,input=json.dumps(snapshot),capture_output=True,check=True)
            value = json.loads(process.stdout)
            if value["unconfirmed"]!=1 or value["physical_stop_verified"]:
                raise ValueError("unknown receipt was misreported")
        if with_speech:
            subprocess.run([python, "-I", "-c", "import numpy,sherpa_onnx"], env=env, check=True)
            subprocess.run([python, "-B", "-c",
                            "from uplink_cases import HELD, SPEAKERS; assert len(HELD)*len(SPEAKERS)==84;"
                            "from name_cases import VOICES, DIALOGS;"
                            "assert len(VOICES)*sum(map(len,DIALOGS))==90;"
                            "from short_cases import VOICES, DIALOGS, DERIVED;"
                            "assert len(VOICES)*sum(map(len,DIALOGS))==72 and len(DERIVED)==8;"
                            "from acoustic_pair import freeze_labels;freeze_labels();"
                            "import multi_eval,turn_audit;turn_audit.fresh()"],
                           cwd=install / "tests", env=env, check=True)
            for tool in ("acoustic_eval", "short_probe", "factor_eval", "factor_playback", "factor_compare",
                         "detection_eval", "detection_compare", "noise_probe", "native_probe",
                         "decoder_reference", "onset_probe", "flow_eval", "flow_compare",
                         "phase_eval", "phase_compare", "phase_codec", "clock_eval", "clock_compare",
                         "limited_replay", "endurance_report", "mandarin_eval", "worker_probe", "recovery_eval",
                         "multi_eval", "multi_probe"):
                subprocess.run([python, "-B", "tests/"+tool+".py", "--help"],
                               cwd=install, env=env, check=True)
            fault = subprocess.run([python,"-B","tests/worker_probe.py","--faults"],cwd=install,
                                   env=env,text=True,stdout=subprocess.PIPE,timeout=35,check=True)
            rows = [json.loads(line) for line in fault.stdout.splitlines()]
            if len(rows)!=8 or any(row["starts"]!=row["reaped"] for row in rows):
                raise ValueError("incomplete packaged worker recovery")
            subprocess.run([python,"-I","scripts/bian_guard_bank.py","--help"],cwd=install,
                           env=env,stdout=subprocess.DEVNULL,check=True)
            multi = subprocess.run([python,"-B","tests/multi_probe.py","--faults"],cwd=install,
                                   env=env,text=True,stdout=subprocess.PIPE,timeout=90,check=True)
            rows = [json.loads(line) for line in multi.stdout.splitlines()]
            # Share exactly the matrix's completeness and reclamation checks.
            sys.path.insert(0, str(ROOT / "tests"))
            try:
                from kit_matrix import probe_summary
            finally:
                sys.path.pop(0)
            if not probe_summary(rows, None, multi.returncode, False)["ok"]:
                raise ValueError("incomplete packaged multi-decoder recovery")
            print("PASS: isolated gateway process failure checks and 77 multi-decoder scenarios")
        env["BIAN_TEST_" + role.upper() + "_PACKAGE"] = str(install)
    run("-W", "error", "-m", "unittest", "discover", "-s", "tests", "-p",
        "test_bian_accounting.py", "-k", "test_cli_offline_export_with_independent_days_and_missing_file")
    print("PASS: each host kit exports its own counters and reconciles both roles")
    if args.caddy:
        gateway = Path(env["BIAN_TEST_GATEWAY_PACKAGE"])
        python = gateway/".venv"/("Scripts/python.exe" if os.name=="nt" else "bin/python")
        subprocess.run([python, "-I", "-B", "tests/companion_offline.py",
                        "--hub", env["BIAN_TEST_HUB_PACKAGE"], "--caddy", args.caddy.resolve(),
                        "--opus", args.opus.resolve()], env=env, cwd=gateway, timeout=65, check=True)
    suite("test_bian_process.py")
    print("PASS: isolated host kits, missing-module recovery, Windows cross-publish, desktop and WS simulations")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    for name in ("wheels", "feed", "opus"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--caddy", type=Path, help="verified test binary, requires OpenSSL with -addext")
    parser.add_argument("--speech-wheels", type=Path)
    parser.add_argument("--targets",type=Path,help="offline linux, windows and speech wheel directories")
    options = parser.parse_args()
    if options.targets:
        options.targets = options.targets.resolve(strict=True)
    if sys.version_info[:2] != (3,12) or not shutil.which("dotnet"):
        parser.error("need Python 3.12 with locked runtime packages and a pinned dotnet SDK")
    with tempfile.TemporaryDirectory() as folder:
        exercise(options, Path(folder))

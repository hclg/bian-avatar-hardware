"""Offline bundle creator. Never harvest a working directory or execute imported installers."""

import argparse
from contextlib import contextmanager
import hashlib
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import venv
import zipfile
from email.parser import BytesParser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NUGET = {
    "microsoft.netcore.app.host.win-x64.8.0.34.nupkg": "8ce8729f8acad25ec331e810a31fd54761cc76d9c073bcd65bc2cbe4eb4e9eee",
    "microsoft.windowsdesktop.app.ref.8.0.34.nupkg": "5989566e437b7f1b1d9bb3c3ff4118a6b7306de6e58edff6d342afa9bfe032c0",
}
MODULES = "apps gateway hub link owner remote dialogue facts media meter providers runtime session limits speech identity agent manual plan assets spot acoustic status condition keyword phase decoder worker multi".split()
TARGETS = {"windows": "win_amd64", "linux": "manylinux_2_28_x86_64", "host": None}


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def check_nuget(folder):
    if {p.name for p in folder.iterdir()} != set(NUGET):
        raise ValueError("unexpected or missing NuGet package")
    for name, expected in NUGET.items():
        p = folder / name
        if p.is_symlink() or digest(p) != expected:
            raise ValueError("invalid NuGet package")


def index(root):
    files = {}
    for p in sorted(root.rglob("*")):
        if p.is_symlink():
            raise ValueError("links not allowed")
        if p.is_file() and p != root / "manifest.json":
            files[p.relative_to(root).as_posix()] = digest(p)
    return files


def check_inventory(files, assets):
    # The digest of the media and the approved material must describe the
    # same bytes, including when a source changes while the kit is copied.
    staged = {path: sha for path, sha in files.items() if path.startswith("assets/")}
    if staged != {"assets/" + name: entry["sha256"] for name, entry in assets.items()}:
        raise ValueError("staged asset differs from approved inventory")


def verify(folder, expected):
    path = folder / "manifest.json"
    if path.is_symlink() or digest(path) != expected:
        raise ValueError("untrusted manifest")
    record = json.loads(path.read_text("utf8"))
    if index(folder) != record["files"]:
        raise ValueError("missing, changed or unexpected file")
    check_inventory(record["files"], record.get("assets", {}))
    return record


def wheels(folder, target):
    cmd = [
        sys.executable,
        "-m",
        "pip",
        "--isolated",
        "--disable-pip-version-check",
        "download",
        "--no-cache-dir",
        "--only-binary=:all:",
        "--require-hashes",
        "-r",
        str(ROOT / "runtime/requirements.lock"),
        "--dest",
        str(folder),
    ]
    if TARGETS[target]:
        cmd += [
            "--platform",
            TARGETS[target],
            "--implementation",
            "cp",
            "--abi",
            "cp312",
            "--python-version",
            "3.12",
        ]
    subprocess.run(cmd, check=True)


def copy_approved(spec, out):
    meta = {}
    for row in json.loads(spec.read_text("utf8")):
        name = row["name"]
        if (
            not re.fullmatch("[a-z0-9][a-z0-9_.-]+", name)
            or name in meta
            or not row.get("license")
            or not row.get("version")
            or row.get("approved") is not True
            or not re.fullmatch(r"https://[a-zA-Z0-9.-]+/[a-zA-Z0-9/_.~+-]+", row["source"])
        ):
            raise ValueError("need approved file, version, public source and license")
        path = spec.parent / row["file"]
        if Path(row["file"]).is_absolute() or not path.resolve().is_relative_to(spec.parent.resolve()):
            raise ValueError("asset must be relative to inventory")
        if path.is_symlink() or not path.is_file() or digest(path) != row["sha256"]:
            raise ValueError("asset mismatch: " + name)
        dest = out / "assets" / name
        dest.parent.mkdir(exist_ok=True)
        shutil.copyfile(path, dest)
        meta[name] = {k: row[k] for k in ("version", "source", "license", "sha256")}
    return meta


def wheel_tags(archive, filename):
    # The universal hash lock includes more than one platform and ABI.
    # Verify the filename against the hashed WHEEL metadata as well.
    tag_files = [n for n in archive.namelist() if n.endswith(".dist-info/WHEEL")]
    if len(tag_files) != 1:
        raise ValueError("missing or ambiguous wheel tags")
    tags = BytesParser().parsebytes(archive.read(tag_files[0])).get_all("Tag", [])
    def expand(tag):
        parts = tag.split("-")
        if len(parts) != 3:
            raise ValueError("malformed wheel tag")
        return {(interpreter,abi,platform_tag)
                for interpreter in parts[0].split(".")
                for abi in parts[1].split(".")
                for platform_tag in parts[2].split(".")}
    declared = set().union(*(expand(tag) for tag in tags))
    filename_tags = expand("-".join(filename[:-4].rsplit("-",3)[1:]))
    if not filename_tags or not filename_tags.issubset(declared):
        raise ValueError("wheel filename differs from embedded tags")


def wheel_inventory(folder, lock, platform_tag):
    licenses = {}
    for whl in folder.iterdir():
        if (
            whl.is_symlink()
            or not whl.is_file()
            or whl.suffix != ".whl"
            or digest(whl) not in lock.read_text()
        ):
            raise ValueError("unlocked wheel")
        with zipfile.ZipFile(whl) as z:
            wheel_tags(z, whl.name)
            data = BytesParser().parsebytes(
                z.read(next(n for n in z.namelist() if n.endswith(".dist-info/METADATA")))
            )
            licenses[whl.name] = dict(
                name=data["Name"],
                version=data["Version"],
                license=data.get("License-Expression")
                or data.get("License")
                or "inspect embedded metadata",
            )
    expected = dict(re.findall(r"(?m)^([A-Za-z0-9_.-]+)==([^\s]+)",
                              lock.read_text()))
    normalize = lambda name: re.sub("[-_.]+", "-", name.lower())
    required = {normalize(k): v for k, v in expected.items()}
    found = {normalize(entry["name"]): entry["version"] for entry in licenses.values()}
    if not required or found != required or len(found) != len(licenses):
        raise ValueError("incomplete or duplicate wheelhouse")
    if platform_tag:
        for name in licenses:
            platforms = name[:-4].rsplit("-", 1)[1].split(".")
            if "any" not in platforms and platform_tag not in platforms:
                raise ValueError("wheel targets another platform")
    return licenses


def stage_speech(folder, out, target):
    if folder.is_symlink() or not folder.is_dir():
        raise ValueError("supply a directory of locked speech wheels")
    dest = out / "speech-wheels"
    lock = ROOT / "runtime/requirements-speech.lock"
    tag = "manylinux2014_x86_64" if target == "linux" else None
    # Never recurse into arbitrary assets or accept a second copy of a dependency.
    inventory = wheel_inventory(folder, lock, tag)
    dest.mkdir()
    for name in inventory:
        shutil.copyfile(folder / name, dest / name)
    wheel_inventory(dest, lock, tag)
    resolve_wheels(dest, lock, tag)
    return inventory


def resolve_wheels(dest, lock, tag):
    command = [sys.executable, "-I", "-m", "pip", "--isolated", "--disable-pip-version-check",
               "install", "--dry-run", "--ignore-installed", "--no-index", "--no-cache-dir",
               "--only-binary=:all:", "--require-hashes", "--find-links", str(dest), "-r", str(lock)]
    if tag:
        command += ["--platform", tag, "--implementation", "cp", "--abi", "cp312",
                    "--python-version", "3.12"]
    subprocess.run(command, check=True)


def stage_open_zh(folder, destination, record):
    sys.path.insert(0, str(ROOT / "server"))
    from bian_spot import OPEN_ZH
    stage_speech_model(folder, destination, record, "openzh-", OPEN_ZH)


def stage_kws(folder, destination, record):
    sys.path.insert(0, str(ROOT / "server"))
    from bian_spot import KWS
    card = "dd0ec68b5d9ee736f016fc982078bd3cdbccc69057e9910bdd45580992d13367"
    stage_speech_model(folder, destination, record, "kws-", {**KWS, "README.md": card})


def stage_speech_model(folder, destination, record, prefix, hashes):
    """Import the separate opt-in model only from verified gateway media."""
    if record.get("role") != "gateway" or record.get("target") not in {"linux", "host"}:
        raise ValueError("need gateway speech media")
    if destination.exists() or destination.is_symlink():
        raise ValueError("choose a new speech model directory")
    from bian_spot import checked
    with tempfile.TemporaryDirectory(dir=destination.parent) as tmp:
        root = Path(tmp).resolve() / "model"
        root.mkdir()
        for name, sha in hashes.items():
            key = prefix + name.lower()
            if record["assets"].get(key, {}).get("sha256") != sha:
                raise ValueError("missing or unapproved speech asset: " + key)
            shutil.copyfile(folder / "assets" / key, root / name)
        checked(root, hashes)
        root.rename(destination)


def check_assets(role, assets, full=False, inference=False):
    optional = {"llm", "inference"}
    required = optional.copy() if inference or optional.intersection(assets) else set()
    if full:
        required.update({"python", "opus", "asr", "tts", "voice"} if role == "gateway"
                        else {"python", "desktop-runtime", "dotnet-sdk"})
    missing = required - assets.keys()
    if missing:
        raise ValueError("missing approved archives: " + ", ".join(sorted(missing)))


@contextmanager
def new_version(path):
    """Never remove an existing release, or a replacement at the same path."""
    if path.is_symlink():
        raise ValueError("expected a new version directory, not a link")
    path.mkdir(parents=True, exist_ok=False)
    owner = path.stat()
    try:
        yield path
    except BaseException as error:
        try:
            if not os.path.samestat(owner, path.lstat()):
                error.add_note("version directory replaced, cleanup skipped")
            else:
                shutil.rmtree(path)
        except OSError:
            error.add_note("failed to remove incomplete version")
        raise


def build(args):
    if (getattr(args,"model_free",False) or getattr(args,"transition_ag",False)) and (
            args.role!="gateway" or args.target not in ("linux","host")
            or not args.offline or args.assets or args.speech_wheels or args.nuget or args.full or args.preview_only):
        raise ValueError("software profiles require offline host/Linux gateway wheels only")
    if getattr(args, "preview_only", False) and (
        args.role != "gateway" or args.target not in ("host","linux") or not args.offline
        or args.assets or args.nuget or args.full or args.speech_wheels
    ):
        raise ValueError("preview requires an offline host/Linux gateway without extra assets")
    if getattr(args,"offline",False) and not args.wheels:
        raise ValueError("offline preparation requires --wheels")
    if args.wheels and (not args.wheels.is_dir() or args.wheels.is_symlink()):
        raise ValueError("expected a local wheelhouse")
    with new_version(args.folder) as out:
        _build(args, out.resolve())


def _build(args, out):
    role = args.role
    assets = copy_approved(args.assets, out) if args.assets else {}
    check_assets(role, assets, args.full)
    if args.full:
        if role == "hub" and not args.nuget:
            raise ValueError("supply NuGet packages")
    files = [
        "server/addressee_detector.py",
        "scripts/bian_kit.py",
        "scripts/bian_build.py",
        "scripts/bian_init.py",
        "scripts/check_bian_runtime.py",
        "docs/LOCAL_TASKS.md", "docs/CLOCKS.md",
        "docs/MIRROR.md", "docs/mirror-summary.json",
        "docs/DIALOGUE.md", "docs/ledger-summary.json", "docs/routing-summary.json", "docs/compound-summary.json", "docs/dialogue-summary.json",
        "docs/MANUAL.md",
        "scripts/local_llm.py",
        "tests/clock_selftest.py", "tests/defaults_offline.py",
        "tests/inference_offline.py", "tests/condition_eval.py", "tests/factor_cases.py",
        "tests/acoustic_cases.py", "tests/detection_cases.py", "docs/DETECTION.md", "docs/FACTORS.md", "docs/factor-summary.csv", "docs/factor-trace.csv",
        "docs/SHORT.md", "docs/STREAM.md", "docs/stream-summary.csv", "docs/stream-trace.csv",
        "docs/short-scores.csv",
        "docs/short-faults.csv",
        "docs/NAMES.md",
        "docs/LOCAL_VOICE.md",
        "runtime/voice-local.example.toml",
        "runtime/requirements.lock",
        f"runtime/{role}.example.toml",
        "docs/BIAN_RUNTIME.md", "docs/PARITY.md", "docs/SOFTWARE.md", "docs/CLOUD.md", "docs/PREVIEW.md",
        "docs/OPERATIONS.md",
        "global.json",
    ]
    if role == "gateway":
        files.extend(["runtime/companion/" + name for name in ("index.html","app.css","app.js")])
        files.extend(["tests/companion_offline.py", "tests/companion_browser.py",
                      "docs/BOUNDED.md", "rover/UPSTREAM.md", "rover/LICENSE",
                      "rover/main/display/lvgl_display/gif/LICENSE.txt", "tests/proxy_offline.py",
                      "scripts/bian_guard_bank.py", "runtime/requirements-speech.lock", "runtime/kws.example.json", "runtime/wake.txt", "runtime/names.txt", "runtime/stop-keys.txt",
                      "runtime/voice-readonly.example.toml", "docs/SPEECH_RECHECK.md", "docs/RECOVERY.md",
                      "docs/recovery-summary.json", "docs/MULTI.md", "docs/multi-summary.json",
                      "docs/TURNS.md", "docs/turn-summary.json",
                      "docs/ACOUSTIC.md", "docs/UPLINK.md", "docs/PHASES.md",
                      "docs/phase-summary.csv", "docs/phase-trace.csv"])
        files.extend("tests/" + name for name in (
            "voice_offline.py", "speech_audio.py", "speech_cases.py", "voice_trials.py",
            "voice_probes.py", "voice_fingerprints.json", "factor_eval.py", "factor_playback.py",
            "factor_compare.py", "factor_inputs.json", "composition_cases.py",
            "detection_eval.py", "detection_compare.py", "detection_inputs.json", "noise_probe.py",
            "flow_cases.py", "flow_eval.py", "flow_compare.py", "flow_inputs.json", "native_probe.py",
            "clock_eval.py", "clock_peers.py", "clock_compare.py",
            "limited_replay.py", "endurance_report.py", "mandarin_eval.py", "mandarin_sources.json",
            "authorized_speech.py", "worker_probe.py", "worker_fault.py", "recovery_eval.py",
            "dialogue_offline.py", "compound_offline.py", "compound_cases.py",
            "routing_cases.py", "routing_offline.py", "memory_offline.py",
            "multi_probe.py", "multi_eval.py", "multi_retention.py", "turn_audit.py", "turn_cases.py",
            "phase_cases.py", "phase_eval.py", "phase_compare.py", "phase_codec.py",
            "decoder_reference.py", "onset_probe.py", "public_syllables.json",
            "acoustic_eval.py", "acoustic_source.py", "acoustic_probe.py", "acoustic_pair.py",
            "uplink_cases.py", "status_peer.py", "name_cases.py", "short_cases.py", "short_probe.py"))
    files += ["server/bian_" + m + ".py" for m in MODULES]
    files += [
        "runtime/ops/" + name
        for name in (["windows.ps1"] if role == "hub" else ["bian.service", "Caddyfile", "Caddyfile.owner", "Caddyfile.software"])
    ]
    files += ["runtime/companion/star.png", "runtime/companion/pair.png"]
    if role == "hub":
        files += [
            "bian-app/native/" + n
            for n in (
                "App.xaml",
                "App.xaml.cs",
                "MainWindow.xaml",
                "MainWindow.xaml.cs",
                "DesktopClient.cs",
                "OwnerClient.cs",
                "OwnerPanel.cs",
                "CompanionWindow.cs",
                "Bian.csproj",
                "Orbit.cs",
            )
        ]
        if args.nuget:
            check_nuget(args.nuget)
            (out / "nuget").mkdir()
            for name in NUGET:
                shutil.copyfile(args.nuget / name, out / "nuget" / name)
            check_nuget(out / "nuget")
    preview = getattr(args, "preview_only", False)
    if preview:
        # No existing site, service unit, public reverse proxy, UI, operator
        # settings or desktop payload belongs in the isolated readiness kit.
        files = ["server/bian_" + name + ".py" for name in MODULES] + [
            "server/addressee_detector.py", "runtime/requirements.lock",
            "scripts/bian_kit.py", "tests/preview_gateway.py", "docs/PREVIEW.md",
        ]
        (out / "runtime").mkdir()
        (out / "runtime/preview-only").write_text("loopback-check-v1\n",encoding="ascii")
    profile="model-free" if getattr(args,"model_free",False) else "transition-ag" if getattr(args,"transition_ag",False) else None
    if profile:
        files = ["server/bian_" + name + ".py" for name in MODULES] + [
            "server/addressee_detector.py","runtime/requirements.lock","scripts/bian_kit.py",
            "scripts/bian_init.py","runtime/ops/Caddyfile.software","runtime/model-free.example.toml",
            "docs/BOOK_BACKUP.md","docs/MODEL_FREE.md","docs/PERSONAL_REMOTE.md",
        ] + ["runtime/companion/"+name for name in ("index.html","app.js","app.css","star.png","pair.png")]
        (out/"runtime").mkdir()
        if profile=="transition-ag":
            files.remove("scripts/bian_init.py")
            files.append("runtime/transition-ag.example.toml")
        (out/"runtime"/profile).write_text("software-v1\n",encoding="ascii")
    for name in files:
        if (ROOT / name).is_symlink():
            raise ValueError("source link")
        (out / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / name, out / name)
    if args.wheels:
        inventory = wheel_inventory(args.wheels, ROOT / "runtime/requirements.lock", TARGETS[args.target])
        (out / "wheels").mkdir()
        for name in inventory:
            shutil.copyfile(args.wheels / name, out / "wheels" / name)
    else:
        wheels(out / "wheels", args.target)
    licenses = wheel_inventory(out / "wheels", ROOT / "runtime/requirements.lock", TARGETS[args.target])
    resolve_wheels(out/"wheels",ROOT/"runtime/requirements.lock",TARGETS[args.target])
    if getattr(args, "speech_wheels", None):
        if role != "gateway" or args.target not in ("linux", "host"):
            raise ValueError("speech wheels require Linux or host gateway media")
        licenses.update(stage_speech(args.speech_wheels, out, args.target))
    files = index(out)
    check_inventory(files, assets)
    manifest = out / "manifest.json"
    manifest.write_text(
        json.dumps(
            dict(
                role=role,
                target=args.target,
                assets=assets,
                python=licenses,
                nuget={
                    k: "see embedded LICENSE and notices" for k in NUGET if (out / "nuget" / k).exists()
                },
                files=files,
                **({"profile":"preview-only"} if preview else {}),
                **({"profile":profile} if profile else {}),
            ),
            ensure_ascii=False,
            sort_keys=True,
            indent=2,
        )
        + "\n",
        "utf8",
    )
    print("manifest SHA256", digest(manifest))


def install(args):
    record = verify(args.folder, args.digest)
    if record["target"] != "host" and (
        record["target"] != platform.system().lower()
        or platform.machine().lower() not in ("x86_64", "amd64")
        or sys.maxsize <= 2**32
    ):
        raise ValueError("install on the matching x86-64 target")
    extra = []
    if getattr(args, "with_speech", False):
        if (record["role"] != "gateway" or record["target"] not in ("host", "linux")
                or not any(k.startswith("speech-wheels/") for k in record["files"])):
            raise ValueError("need gateway media prepared with --speech-wheels")
        extra = ["--find-links", "speech-wheels", "-r", "runtime/requirements-speech.lock"]
    dest = args.destination.resolve()
    if dest.exists() or dest.is_relative_to(args.folder.resolve()):
        raise ValueError("choose a new external version directory")
    with new_version(args.destination):
        _install(args, dest, record, extra)


def _install(args, dest, record, extra):
    shutil.copytree(args.folder, dest, dirs_exist_ok=True)
    verify(dest, args.digest)
    venv.create(dest / ".venv", with_pip=True, symlinks=os.name != "nt")
    python = dest / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    subprocess.run(
        [
            str(python),
            "-I",
            "-m",
            "pip",
            "--isolated",
            "--disable-pip-version-check",
            "install",
            "--no-index",
            "--no-cache-dir",
            "--only-binary=:all:",
            "--find-links",
            "wheels",
            "--require-hashes",
            "-r",
            "runtime/requirements.lock",
            *extra,
        ],
        cwd=dest,
        check=True,
    )
    subprocess.run(
        [str(python), "-I", "-m", "pip", "--isolated", "--disable-pip-version-check", "check"],
        cwd=dest,
        check=True,
    )
    subprocess.run([str(python), "-B", "server/bian_runtime.py", "--help"], cwd=dest, check=True)
    (dest / "data").mkdir(mode=0o700)
    print("staged", record["role"], "only; import approved prerequisites and check config separately")


if __name__ == "__main__":
    if sys.version_info[:2] != (3, 12):
        raise SystemExit("use Python 3.12")
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(dest="cmd", required=True)
    for cmd in ("prepare", "verify", "install", "voice", "inference", "open-zh", "kws"):
        p = commands.add_parser(cmd)
        p.add_argument("folder", type=Path)
        if cmd == "prepare":
            p.add_argument("--role", required=True, choices=("gateway", "hub"))
            p.add_argument("--target", choices=TARGETS, required=True)
            for flag in ("assets", "nuget", "wheels", "speech-wheels"):
                p.add_argument("--" + flag, type=Path)
            p.add_argument("--preview-only", action="store_true", help="isolated backend check only, no UI or service")
            software=p.add_mutually_exclusive_group()
            software.add_argument("--model-free",action="store_true",help="software gateway without model media or launchers")
            software.add_argument("--transition-ag",action="store_true",help="existing loopback + page-scoped AG only")
            p.add_argument("--full", action="store_true")
            p.add_argument("--offline", action="store_true", help="require local wheelhouse, never fetch")
        else:
            p.add_argument("--digest", required=True)
        if cmd in ("install", "voice", "inference", "open-zh", "kws"):
            p.add_argument("destination", type=Path)
        if cmd == "install":
            p.add_argument("--with-speech", action="store_true")
        if cmd == "inference":
            choice=p.add_mutually_exclusive_group()
            choice.add_argument("--small", action="store_true", help="pin Qwen2.5 0.5B Q4_K_M")
            choice.add_argument("--pc-4b", action="store_true", help="pin Qwen3 4B Q4_K_M on Windows")
        if cmd == "voice":
            p.add_argument("--inference", action="store_true")
    args = parser.parse_args()
    if args.cmd == "prepare":
        build(args)
    elif args.cmd == "kws":
        stage_kws(args.folder, args.destination, verify(args.folder, args.digest))
        print("verified keyword assets only")
    elif args.cmd == "open-zh":
        stage_open_zh(args.folder, args.destination, verify(args.folder, args.digest))
        print("verified open-zh assets only")
    elif args.cmd == "inference":
        record = verify(args.folder, args.digest)
        role, target = record["role"], record["target"]
        if (role, target) not in {("hub", "windows"), ("gateway", "linux")}:
            parser.error("expected Windows Hub or Linux gateway media")
        check_assets(role, record["assets"], inference=True)
        sys.path.insert(0, str(ROOT / "server"))
        from bian_assets import stage_inference
        print("inference_digest", stage_inference(args.folder / "assets", args.destination,
                                                 target, record["assets"], small=args.small,pc4=args.pc_4b))
    elif args.cmd == "voice":
        record = verify(args.folder, args.digest)
        if record["role"] != "gateway" or record["target"] != "linux":
            parser.error("need verified Linux gateway media")
        check_assets("gateway", record["assets"], inference=args.inference)
        versions = {"asr":"0.3.45", "voice":"0.22", "tts":"1.52.0"}
        if any(record["assets"].get(k, {}).get("version") != v for k, v in versions.items()):
            parser.error("need approved Vosk, Chinese model and eSpeak NG versions")
        sys.path.insert(0, str(ROOT / "server"))
        from bian_assets import stage
        print("voice_digest", stage(args.folder / "assets", args.destination, args.inference))
    elif args.cmd == "install":
        install(args)
    else:
        print("verified", verify(args.folder, args.digest)["role"])

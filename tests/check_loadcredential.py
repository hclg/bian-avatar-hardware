"""Startup-only acceptance on a disposable host. Never point at a live unit."""
import argparse
import os
from pathlib import Path
import stat
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "server"))
from bian_providers import _relay_fd, relay_secret

# Public test fixture, never use as a credential on a real service.
SYNTHETIC = "bian-disposable-probe-only-00000001"


def check(root, native):
    if native:
        # Guard against accidentally testing a real unit. Permission decisions
        # are made by relay_secret on the actual descriptor, not by this path.
        if (sys.platform != "linux" or os.geteuid() == 0 or
                os.getenv("CREDENTIALS_DIRECTORY") != "/run/credentials/bian-credential-synthetic.service"):
            raise ValueError()
    else:
        private = root / "private"
        private.mkdir(mode=0o700)
        os.environ["CREDENTIALS_DIRECTORY"] = str(private)
        fixture = private / "BIAN_AG_KEY"
        fixture.write_text(SYNTHETIC)
        fixture.chmod(0o400)
    directory = Path(os.environ["CREDENTIALS_DIRECTORY"])
    if relay_secret() != SYNTHETIC:
        raise ValueError()
    with _relay_fd(directory, os.geteuid()) as fd:
        info = os.fstat(fd)
        if native and (info.st_uid != 0 or info.st_gid != 0 or stat.S_IMODE(info.st_mode) != 0o440):
            raise ValueError()  # A private-file fallback cannot prove the ACL path.
    config = root / "gateway.toml"
    config.write_text("""role = "gateway"
software_only = true
software_owner = true
move = false
share_context = false
owner_origin = "https://127.0.0.1"
owner_database = "owner.sqlite"
cloud_calls_per_day = 1
budget_database = "budget.sqlite"
timeout = 25
[llm]
url = "http://127.0.0.1:8080/v1"
model = "bian-local"
display_name = "Qwen2.5 0.5B"
[ag]
enabled = true
cloud = true
url = "https://127.0.0.1:8443/v1"
model = "synthetic"
credential = "BIAN_AG_KEY"
max_tokens = 256
""")
    env = dict(CREDENTIALS_DIRECTORY=str(directory), HOME=str(root), TMPDIR=str(root),
               PATH=os.defpath)
    result = subprocess.run([sys.executable, "-s", "-B", str(ROOT/"server"/"bian_runtime.py"),
                             str(config), "--check"], cwd=root, env=env, capture_output=True,
                            stdin=subprocess.DEVNULL, timeout=30)
    if (result.returncode or not result.stdout.startswith(b"configuration OK")
            or SYNTHETIC.encode() in result.stdout + result.stderr):
        raise ValueError()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--systemd", action="store_true", help="only inside the documented synthetic unit")
    mode.add_argument("--private-control", action="store_true", help="use a new private fixture, not a systemd test")
    args = parser.parse_args()
    try:
        with tempfile.TemporaryDirectory() as tmp:
            check(Path(tmp).resolve(), args.systemd)
    except (ValueError, OSError, subprocess.SubprocessError, AttributeError):
        raise SystemExit("FAIL synthetic credential startup check") from None
    print("PASS synthetic startup check", "native service-UID ACL" if args.systemd else "private-file control")

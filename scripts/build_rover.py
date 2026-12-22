"""ESP32-S3 build only. No serial ports, OTA, signing keys or flash steps."""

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
SOURCE = ROOT / "rover"
SDK = "fff9895c82d744c7237be8847347bdd1b07c6643"
SLOT = 0x3F0000


def sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def fingerprint(path):
    h = hashlib.sha256()
    for p in sorted(path.rglob("*")):
        if p.is_symlink():
            raise ValueError("symlink in kit")
        if p.is_file():
            h.update(p.relative_to(path).as_posix().encode() + b"\0")
            with p.open("rb") as stream:
                h.update(hashlib.file_digest(stream, "sha256").digest())
    return h.hexdigest()


def verify_components(directory, lock):
    import yaml

    entries = yaml.safe_load(lock.read_text())["dependencies"]
    expected = {
        name.replace("/", "__"): row["component_hash"]
        for name, row in entries.items()
        if name != "idf"
    }
    if {p.name for p in directory.iterdir()} != set(expected):
        raise ValueError("incomplete component kit or unexpected entries")
    for name, expected_hash in expected.items():
        if (directory / name / ".component_hash").read_text().strip() != expected_hash:
            raise ValueError("wrong component: " + name)
    approved = json.loads((SOURCE / "components.sha256.json").read_text())
    for name in expected:
        if fingerprint(directory / name) != approved[name]:
            raise ValueError("component content mismatch: " + name)


def verify_image(binary, public_key):
    if not 4096 < binary.stat().st_size <= SLOT or binary.read_bytes()[0] != 0xE9:
        raise ValueError("invalid image or OTA slot overflow")
    if b"PRIVATE KEY" in public_key.read_bytes():
        raise ValueError("only a public verification key may be used")
    subprocess.run(
        [
            "espsecure",
            "verify-signature",
            "--version",
            "2",
            "--keyfile",
            str(public_key),
            str(binary),
        ],
        check=True,
    )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, default=ROOT / "dist" / "rover")
    parser.add_argument(
        "--resolve",
        action="store_true",
        help="allow fetching locked registry components",
    )
    parser.add_argument(
        "--components", type=Path, default=os.getenv("BIAN_IDF_COMPONENTS")
    )
    parser.add_argument("--simulation", action="store_true", help="enable RAM-only manual simulation")
    parser.add_argument("--verify", type=Path)
    parser.add_argument("--public-key", type=Path)
    args = parser.parse_args()
    if args.verify:
        if not args.public_key:
            parser.error("missing --public-key")
        verify_image(args.verify, args.public_key)
        print("signature verified", sha(args.verify))
        return
    if not args.resolve and not args.components:
        parser.error("supply a private component kit or explicitly allow --resolve")
    idf = Path(os.environ["IDF_PATH"]).resolve()
    actual = subprocess.check_output(
        ["git", "-C", str(idf), "rev-parse", "HEAD"], text=True
    ).strip()
    if actual != SDK:
        parser.error("unexpected ESP-IDF revision")
    output = args.output.resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    if output.exists():
        parser.error("choose a fresh output folder")
    with tempfile.TemporaryDirectory(dir=output.parent) as work:
        project = Path(work) / "project"
        shutil.copytree(
            SOURCE,
            project,
            ignore=shutil.ignore_patterns(
                "build",
                "managed_components",
                "sdkconfig",
                "sdkconfig.old",
                "lang_config.h",
            ),
        )
        if args.simulation:
            with (project / "sdkconfig.defaults").open("a") as cfg:
                cfg.write("\nCONFIG_BIAN_SIM_MANUAL=y\n")
        lock = project / "dependencies.lock"
        components = project / "managed_components"
        if not args.resolve:
            verify_components(args.components, lock)
            shutil.copytree(args.components, components)
        env = dict(
            os.environ,
            IDF_TARGET="esp32s3",
            IDF_SKIP_CHECK_SUBMODULES="1",
            IDF_COMPONENT_CHECK_NEW_VERSION="0",
            IDF_COMPONENT_STRICT_CHECKSUM="1" if args.resolve else "0",
        )
        if not args.resolve:
            # The component manager still probes registry metadata with an exact lock.
            # Route any Python HTTP requests into a closed local port and never inherit proxy bypasses.
            for name in ("http_proxy", "https_proxy", "all_proxy"):
                env[name] = env[name.upper()] = "http://127.0.0.1:9"
            env["no_proxy"] = env["NO_PROXY"] = ""
        subprocess.run(
            [sys.executable, str(idf / "tools/idf.py"), "build"],
            env=env,
            cwd=project,
            check=True,
        )
        verify_components(components, lock)
        if sha(lock) != sha(SOURCE / "dependencies.lock"):
            raise ValueError("lock drift")
        conf = (project / "sdkconfig").read_text().splitlines()
        for key in [
            "BOARD_TYPE_BREAD_COMPACT_WIFI_LCD",
            "LCD_ST7789_240X280",
            "ESPTOOLPY_FLASHSIZE_16MB",
            "BOOTLOADER_APP_ROLLBACK_ENABLE",
            "SECURE_SIGNED_ON_UPDATE_NO_SECURE_BOOT",
            "FLASH_NONE_ASSETS",
        ]:
            if f"CONFIG_{key}=y" not in conf:
                raise ValueError("missing board setting " + key)
        if ("CONFIG_BIAN_SIM_MANUAL=y" in conf) != args.simulation:
            raise ValueError("unexpected manual simulation setting")
        if "CONFIG_SECURE_BOOT=y" in conf:
            raise ValueError("eFuse changes forbidden")
        build = project / "build"
        if (build / "bian.bin").stat().st_size + 4096 > SLOT:
            raise ValueError("reserve signature block within OTA partition")
        staged = Path(work) / "artifacts"
        staged.mkdir()
        for item in (
            "bian.bin",
            "bootloader/bootloader.bin",
            "partition_table/partition-table.bin",
        ):
            shutil.copy2(build / item, staged)
        sums = {p.name: sha(p) for p in staged.iterdir()}
        (staged / "unsigned.json").write_text(
            json.dumps(dict(files=sums, sdk=SDK, components=sha(lock), simulation=args.simulation), indent=2)
        )
        if args.resolve:
            shutil.move(components, staged / "managed_components")
        staged.rename(output)


if __name__ == "__main__":
    main()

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
LAYOUT = {"0x0": "bootloader/bootloader.bin", "0x8000": "partition_table/partition-table.bin",
          "0xd000": "ota_data_initial.bin", "0x20000": "bian.bin"}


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

    if directory.is_symlink() or not directory.is_dir():
        raise ValueError("missing component kit (set BIAN_IDF_COMPONENTS)")
    entries = yaml.safe_load(lock.read_text())["dependencies"]
    expected = {
        name.replace("/", "__"): row["component_hash"]
        for name, row in entries.items()
        if name != "idf"
    }
    found = {p.name for p in directory.iterdir()}
    if found != set(expected):
        raise ValueError(f"component kit missing {sorted(expected.keys() - found)}, extra {sorted(found - expected.keys())}")
    for name, expected_hash in expected.items():
        if (directory / name).is_symlink() or not (directory / name / ".component_hash").is_file():
            raise ValueError("incomplete or linked component: " + name)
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
        parser.error("supply a verified local component kit or explicitly allow --resolve")
    if not os.environ.get("IDF_PATH"):
        parser.error("missing IDF_PATH for ESP-IDF 6.1")
    idf = Path(os.environ["IDF_PATH"]).resolve()
    if not (idf / "tools/idf.py").is_file():
        parser.error("missing ESP-IDF tools/idf.py")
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
            symlinks=True,
            ignore=shutil.ignore_patterns(
                "__pycache__",
                "build",
                "managed_components",
                "sdkconfig",
                "sdkconfig.old",
                "lang_config.h",
            ),
        )
        source = fingerprint(project)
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
            "APP_REPRODUCIBLE_BUILD",
            "BOOTLOADER_APP_ROLLBACK_ENABLE",
            "SECURE_SIGNED_ON_UPDATE_NO_SECURE_BOOT",
            "FLASH_NONE_ASSETS",
        ]:
            if f"CONFIG_{key}=y" not in conf:
                raise ValueError("missing board setting " + key)
        if ("CONFIG_BIAN_SIM_MANUAL=y" in conf) != args.simulation:
            raise ValueError("unexpected manual simulation setting")
        if any(line.startswith("CONFIG_BOOTLOADER_SKIP_VALIDATE_") and line.endswith("=y")
               for line in conf):
            raise ValueError("boot validation must not be skipped")
        if "CONFIG_SECURE_BOOT=y" in conf:
            raise ValueError("eFuse changes forbidden")
        build = project / "build"
        if (build / "bian.bin").stat().st_size + 4096 > SLOT:
            raise ValueError("reserve signature block within OTA partition")
        staged = Path(work) / "artifacts"
        staged.mkdir()
        layout = json.loads((build / "flasher_args.json").read_text())["flash_files"]
        if layout != LAYOUT:
            raise ValueError("unexpected image, resource or partition offset")
        for item in LAYOUT.values():
            shutil.copy2(build / item, staged)
        sums = {p.name: sha(p) for p in staged.iterdir()}
        # Keep provenance separate from images. Never normalize or re-sign bytes for comparison.
        description = json.loads((build / "project_description.json").read_text())
        # ESP-IDF 6.1 esp_app_desc_t starts at image offset 0x20.
        app = (staged / "bian.bin").read_bytes()
        if (not description["project_version"] or app[48:80].split(b"\0")[0] != description["project_version"].encode()
                or app[80:112].split(b"\0")[0] != b"bian"
                or app[176:208].hex() != sha(build / "bian.elf")):
            raise ValueError("unexpected project, version or ELF digest in app descriptor")
        manifest = dict(
            files=sums, sdk=SDK, components=sha(lock), simulation=args.simulation,
            source=source, config=sha(project / "sdkconfig"),
            version=description["project_version"], target=description["target"],
            elf=sha(build / "bian.elf"), boot_elf=sha(build / "bootloader/bootloader.elf"),
            reproducible="CONFIG_APP_REPRODUCIBLE_BUILD=y" in conf,
        )
        (staged / "unsigned.json").write_text(json.dumps(manifest, indent=2, sort_keys=True))
        if args.resolve:
            shutil.move(components, staged / "managed_components")
        staged.rename(output)


if __name__ == "__main__":
    main()

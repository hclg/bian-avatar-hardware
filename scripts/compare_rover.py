"""Build the pinned unsigned board twice in fresh directories. No signing or board I/O."""
import argparse
from importlib.metadata import version
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

from build_rover import LAYOUT, ROOT, SDK, SOURCE, sha, verify_components

IMAGES = {Path(item).name for item in LAYOUT.values()}
FIELDS = {"sdk", "source", "components", "config", "version", "target", "simulation",
          "reproducible", "elf", "boot_elf", "files"}


def check_stock(components):
    if not components:
        raise ValueError("set BIAN_IDF_COMPONENTS or supply --components")
    missing = [key for key in ("IDF_PATH", "IDF_TOOLS_PATH", "IDF_PYTHON_ENV_PATH", "ESP_ROM_ELF_DIR")
               if not Path(os.getenv(key, "/missing")).is_dir() or not os.getenv(key)]
    if missing:
        raise ValueError("missing IDF directories: " + ", ".join(missing))
    if Path(sys.prefix).resolve() != Path(os.environ["IDF_PYTHON_ENV_PATH"]).resolve():
        raise ValueError("activate IDF_PYTHON_ENV_PATH")
    if sys.version_info[:2] != (3, 12):
        raise ValueError("requires Python 3.12")
    for spec in (SOURCE / "requirements-idf.lock").read_text().splitlines():
        name, expected = spec.split("==")
        if version(name) != expected:
            raise ValueError("expected " + spec)
    tools = Path(os.environ["IDF_TOOLS_PATH"])
    if not (Path(os.environ["ESP_ROM_ELF_DIR"]) / "esp32s3_rev0_rom.elf").is_file():
        raise ValueError("missing ESP32-S3 ROM ELF")
    constraints = tools / "espidf.constraints.v6.1.txt"
    if not constraints.is_file() or sha(constraints) != "f7932b6e5b8b35823147425ae2812dffbf4be4658c021990d79fc58490e847aa":
        raise ValueError("missing or changed ESP-IDF 6.1 constraints")
    git = ["git", "-C", os.environ["IDF_PATH"]]
    if subprocess.check_output(git + ["rev-parse", "HEAD"], text=True).strip() != SDK:
        raise ValueError("unexpected SDK")
    modules = subprocess.check_output(git + ["submodule", "status"], text=True).splitlines()
    if not modules or any(not row.startswith(" ") for row in modules):
        raise ValueError("missing or mismatched IDF submodules")
    if subprocess.check_output(git + ["status", "--porcelain"]):
        raise ValueError("modified ESP-IDF checkout")
    for name, marker in (("cmake", "4.0.3"), ("ninja", "1.11.1"),
                         ("xtensa-esp32s3-elf-gcc", "esp-15.2.0_20251204"),
                         ("esp32ulp-elf-as", "2.38_20240113")):
        if not shutil.which(name) or marker not in subprocess.check_output([name, "--version"], text=True):
            raise ValueError(f"missing or unexpected {name} ({marker})")
    verify_components(components, SOURCE / "dependencies.lock")


def isolated(folder):
    folder.mkdir(parents=True)
    env = {k: os.environ[k] for k in ("PATH", "SYSTEMROOT", "IDF_PATH", "IDF_TOOLS_PATH",
                                      "IDF_PYTHON_ENV_PATH", "ESP_ROM_ELF_DIR") if k in os.environ}
    for key in ("HOME", "TMPDIR", "XDG_CACHE_HOME", "IDF_COMPONENT_CACHE_PATH"):
        path = folder / key.lower()
        path.mkdir()
        env[key] = str(path)
    env.update(USERPROFILE=env["HOME"], TEMP=env["TMPDIR"], TMP=env["TMPDIR"], LC_ALL="C",
               ESP_IDF_VERSION="6.1", IDF_VERSION="6.1", PYTHONNOUSERSITE="1",
               PYTHONDONTWRITEBYTECODE="1", CCACHE_DISABLE="1", IDF_CCACHE_ENABLE="0")
    return env


def inspect(folder):
    manifest = json.loads((folder / "unsigned.json").read_text())
    if (not isinstance(manifest, dict) or set(manifest) != FIELDS
            or not isinstance(manifest["files"], dict) or set(manifest["files"]) != IMAGES
            or {p.name for p in folder.iterdir()} - IMAGES - {"unsigned.json"}):
        raise ValueError("incomplete unsigned artifacts")
    if manifest["sdk"] != SDK or manifest["target"] != "esp32s3" or not manifest["version"]:
        raise ValueError("unexpected image provenance")
    for name, digest in manifest["files"].items():
        path = folder / name
        if not path.is_file() or path.is_symlink() or sha(path) != digest:
            raise ValueError("missing or changed " + name)
    return manifest


def compare(left, right):
    a, b = inspect(left), inspect(right)
    changes = sorted(key for key in FIELDS - {"files"} if a[key] != b[key])
    changes.extend(sorted(name for name in IMAGES if a["files"][name] != b["files"][name]))
    if changes:
        raise ValueError("differences: " + ", ".join(changes))
    if not a["reproducible"] or a["simulation"]:
        raise ValueError("not reproducible default mode")
    return a


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--components", type=Path, default=os.getenv("BIAN_IDF_COMPONENTS"))
    parser.add_argument("--output", type=Path, help="new directory outside rover/")
    args = parser.parse_args()
    try:
        check_stock(args.components)
        revision = subprocess.check_output(["git", "-C", str(ROOT), "rev-parse", "HEAD"], text=True).strip()
        if subprocess.check_output(["git", "-C", str(ROOT), "status", "--porcelain", "--", "rover", "scripts/build_rover.py", "scripts/compare_rover.py"]):
            raise ValueError("use a clean committed rover and build scripts")
        print("Source revision", revision, flush=True)
        if not args.output:
            print("PASS: ESP-IDF offline prerequisites")
            return
        root = args.output.resolve()
        if root.is_relative_to(SOURCE):
            parser.error("output must be outside rover/")
        root.mkdir(parents=True)
        for name in ("one", "second-path"):
            folder = root / name
            env = isolated(folder)
            subprocess.run([sys.executable, str(ROOT / "scripts/build_rover.py"),
                            "--components", str(args.components.absolute()),
                            "--output", str(folder / "images")], env=env, check=True)
        result = compare(root / "one/images", root / "second-path/images")
        print("PASS: identical unsigned builds", json.dumps(result, sort_keys=True))
    except (ValueError, OSError, ImportError, subprocess.CalledProcessError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()

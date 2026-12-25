"""Offline Linux x86-64 voice stock. Never execute an imported archive."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import stat
import tempfile
import zipfile

WHEEL = "25e025093c4399d7278f543568ed8cc5460ac3a4bf48c23673ace1e25d26619f"
MODEL = "3af8b0e7e0f835ae9d414ce5df580237a3cfb08d586c9fbbb0f7ff29ad5b14ba"
GGUF = "6a1a2eb6d15622bf3c96857206351ba97e1af16c30d7a74ee38970e434e9407e"
SMALL_GGUF = "74a4da8c9fdbcd15bd1f6d01d621410d31c6fc00986f5eb687824e7b93d7a9db"
PC_GGUF = "7485fe6f11af29433bc51cab58009521f205840f5b4ae3a32fa7f92e8534fdf5"
CN = "vosk-model-small-cn-0.22"
DATA = "share/espeak-ng-data"
ASR_FILES = ("am/final.mdl", "graph/Gr.fst", "graph/HCLr.fst", "graph/disambig_tid.int",
             "graph/phones/word_boundary.int", "conf/model.conf", "conf/mfcc.conf",
             "ivector/final.ie", "ivector/final.dubm", "ivector/final.mat",
             "ivector/global_cmvn.stats", "ivector/online_cmvn.conf", "ivector/splice.conf")
TTS_FILES = ("lang/sit/cmn", "cmn_dict", "phondata", "phonindex", "phontab", "intonations")
REQUIRED = ("libopus.so", "vosk/libvosk.so", "bin/espeak-ng",
            *(CN + "/" + item for item in ASR_FILES), *(DATA + "/" + item for item in TTS_FILES))


def require_files(directory, files):
    if not directory.is_absolute():
        raise ValueError("expected an absolute voice directory")
    for name in files:
        item = directory / name
        # The pinned official CN 0.22 archive includes an empty online_cmvn.conf.
        empty_allowed = name in ("ivector/online_cmvn.conf", CN + "/ivector/online_cmvn.conf")
        if not item.is_file() or not (empty_allowed or item.stat().st_size):
            raise ValueError("missing voice asset: " + name)


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def tree(root):
    files = {}
    if root.is_symlink() or not root.is_dir():
        raise ValueError("invalid voice stock")
    for path in sorted(root.rglob("*")):
        if path.is_symlink() or not (path.is_file() or path.is_dir()):
            raise ValueError("invalid asset type")
        if path.is_file():
            files[path.relative_to(root).as_posix()] = sha(path)
    require_files(root.absolute(), REQUIRED)
    binaries = list(REQUIRED[:3])
    if "model.gguf" in files or "bin/llama-server" in files:
        if files.get("model.gguf") != GGUF or "bin/llama-server" not in files:
            raise ValueError("incomplete inference stock")
        binaries.append("bin/llama-server")
    for name in binaries:
        with (root / name).open("rb") as f:
            header = f.read(20)
        if header[:6] != b"\x7fELF\x02\x01" or header[18:] != b"\x3e\x00":
            raise ValueError("expected x86-64 ELF")
        if name.startswith("bin/") and not os.access(root / name, os.X_OK):
            raise ValueError("missing executable bit")
    return hashlib.sha256(json.dumps(files, sort_keys=True).encode()).hexdigest()


def unpack(path, root, prefixes):
    with zipfile.ZipFile(path) as archive:
        if len(archive.infolist()) > 5000 or sum(f.file_size for f in archive.infolist()) > 512_000_000:
            raise ValueError("archive too large")
        for entry in archive.infolist():
            name = entry.filename
            # ZIP writers may include parent directory entries for approved files.
            approved = any(
                (prefix.endswith("/") and name.startswith(prefix))
                or (not prefix.endswith("/") and name == prefix and not entry.is_dir())
                or (entry.is_dir() and prefix.startswith(name))
                for prefix in prefixes
            )
            if (not approved or "\\" in name or ":" in name
                    or set(name.rstrip("/").split("/")) & {"", ".", ".."}
                    or stat.S_ISLNK(entry.external_attr >> 16)):
                raise ValueError("unsafe archive entry")
            if entry.is_dir():
                continue
            target = root / name
            target.parent.mkdir(parents=True, exist_ok=True)
            with archive.open(entry) as src, target.open("xb") as dest:
                shutil.copyfileobj(src, dest)


def stage(assets, destination, inference=False):
    if destination.exists() or destination.is_symlink():
        raise ValueError("choose a new stock directory")
    for name, expected in (("asr", WHEEL), ("voice", MODEL)):
        if sha(assets / name) != expected:
            raise ValueError("unexpected Vosk archive")
    with tempfile.TemporaryDirectory(dir=destination.parent) as work:
        root = Path(work) / "voice"
        root.mkdir()
        unpack(assets / "asr", root, ("vosk/", "vosk-0.3.45.dist-info/"))
        unpack(assets / "voice", root, (CN + "/",))
        unpack(assets / "tts", root, ("bin/espeak-ng", DATA + "/", "licenses/"))
        shutil.copyfile(assets / "opus", root / "libopus.so")
        (root / "bin/espeak-ng").chmod(0o700)
        if inference:
            shutil.copyfile(assets / "llm", root / "model.gguf")
            shutil.copyfile(assets / "inference", root / "bin/llama-server")
            (root / "bin/llama-server").chmod(0o700)
        digest = tree(root)
        root.rename(destination)
        return digest


def configure(cfg):
    if "stock_process_isolation" in cfg and (
            type(cfg["stock_process_isolation"]) is not bool or "voice_stock" not in cfg):
        raise ValueError("stock_process_isolation needs a verified stock and a boolean")
    if "voice_stock" not in cfg and "voice_digest" not in cfg:
        return
    root = Path(cfg["voice_stock"])
    if (not root.is_absolute() or tree(root) != cfg["voice_digest"] or cfg["role"] != "gateway"
            or any(k in cfg for k in ("asr", "tts", "libopus", "fallback"))
            or cfg.get("llm", {}).get("cloud")):
        raise ValueError("voice stock changed or conflicting provider")
    cfg.update(require_voice=True, libopus=str(root / "libopus.so"),
               asr=dict(engine="vosk", library=str(root / "vosk/libvosk.so"), model=str(root / CN)),
               tts=dict(engine="espeak-ng", binary=str(root / "bin/espeak-ng"), data=str(root / "share")))
    if cfg.get("stock_process_isolation"):
        cfg["asr"]["process_isolation"] = True


def inference_tree(root, target, *, small=False, pc4=False):
    """Separate CPU-only pair, no voice dependency on the desktop."""
    if target not in ("windows", "linux") or root.is_symlink() or not root.is_dir():
        raise ValueError("invalid inference directory or target")
    if pc4 and (small or target!="windows"):
        raise ValueError("PC 4B requires a separate Windows desktop bundle")
    name = "llama-server.exe" if target == "windows" else "llama-server"
    binary = root / name
    files = {}
    for path in root.iterdir():
        if path.is_symlink() or not path.is_file() or path.name not in {name, "model.gguf"}:
            raise ValueError("unexpected inference file")
        files[path.name] = sha(path)
    expected = PC_GGUF if pc4 else SMALL_GGUF if small else GGUF
    if files.get("model.gguf") != expected or name not in files:
        raise ValueError("missing or incorrect Q4_K_M model or local executable")
    with binary.open("rb") as stream:
        header = stream.read(64)
        if target == "windows":
            if len(header) != 64 or header[:2] != b"MZ":
                raise ValueError("expected Windows x64 executable")
            offset = int.from_bytes(header[60:], "little")
            if not 64 <= offset <= 1048576:
                raise ValueError("invalid PE offset")
            stream.seek(offset)
            pe = stream.read(26)
            if (len(pe) != 26 or pe[:6] != b"PE\0\0\x64\x86" or pe[24:] != b"\x0b\x02"
                    or int.from_bytes(pe[22:24], "little") & 0x2002 != 2):
                raise ValueError("expected PE32+ x64 executable")
        elif (header[:6] != b"\x7fELF\x02\x01" or header[18:20] != b"\x3e\x00"
              or not os.access(binary, os.X_OK)):
            raise ValueError("expected x86-64 Linux executable")
    return hashlib.sha256(json.dumps(files, sort_keys=True).encode()).hexdigest()


def stage_inference(assets, destination, target, inventory, *, small=False, pc4=False):
    if destination.exists() or destination.is_symlink():
        raise ValueError("choose a new inference directory")
    with tempfile.TemporaryDirectory(dir=destination.parent) as work:
        root = Path(work) / "local"
        root.mkdir(mode=0o700)
        name = "llama-server.exe" if target == "windows" else "llama-server"
        for key, filename in (("llm", "model.gguf"), ("inference", name)):
            if not inventory.get(key, {}).get("sha256"):
                raise ValueError("need both approved llm and inference assets")
            out = root / filename
            shutil.copyfile(assets / key, out)
            if sha(out) != inventory[key]["sha256"]:
                raise ValueError("inference asset changed during import")
        (root / name).chmod(0o700)
        digest = inference_tree(root, target, small=small, pc4=pc4)
        root.rename(destination)
        return digest

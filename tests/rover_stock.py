"""Exercise the real component lock on a disposable copy. No IDF build or network."""

from pathlib import Path
import shutil
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from build_rover import verify_components


def exercise(source):
    lock = ROOT / "rover/dependencies.lock"
    verify_components(source, lock)
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp) / "components"
        shutil.copytree(source, folder, symlinks=True)
        item = sorted(folder.iterdir())[0]

        def refused():
            try:
                verify_components(folder, lock)
            except (ValueError, OSError):
                return
            raise AssertionError("incomplete or modified kit accepted")

        removed = item.rename(Path(tmp) / "missing")
        refused()
        removed.rename(item)
        extra = item / ".synthetic-drift"
        extra.write_bytes(b"sample")
        refused()
        extra.unlink()
        verify_components(folder, lock)
    print("PASS: component stock, missing component, tree drift and offline recovery")


if __name__ == "__main__":
    exercise(Path(sys.argv[1]))

"""Optional timing diagnostic, with a new isolated software identity only.

Run this file from the checkout to measure, including a checkout of the
preceding revision. Lock scheduling varies. Deterministic assertions for a
held exclusive lock belong in test_bian_remote.py and model_free_browser.py.
"""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import sys
import tempfile

sys.path.insert(0, str(Path.cwd() / "server"))
import bian_identity
import bian_owner
import bian_runtime


def run(root, count):
    path = root / "owner.sqlite"
    cfg = dict(role="gateway", gateway_inference="off", software_only=True,
               software_owner=True, owner_origin="https://companion.invalid",
               owner_database=str(path))
    code = root / "once"
    bian_owner.provision(cfg, output=code, software=True)
    owner = bian_identity.digest(code.read_text().strip())
    console = bian_runtime.check(cfg).software

    def concurrent_reader():
        for _ in range(count):
            with closing(sqlite3.connect(path)) as db:
                db.execute("SELECT until FROM owner").fetchall()

    with ThreadPoolExecutor(max_workers=1) as executor:
        future = executor.submit(concurrent_reader)
        denied = sum(not console.permitted(owner) for _ in range(count))
        future.result()
    print(json.dumps(dict(identity_reads=count, concurrent_reads=count, spurious_denials=denied)))


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as folder:
        run(Path(folder).resolve(), 2000)

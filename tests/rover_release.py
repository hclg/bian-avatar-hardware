"""No board access. Use an IDF Python environment and an unsigned application."""

import argparse
from pathlib import Path
import subprocess
import sys
import tempfile

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "server")]
from build_rover import verify_image
from bian_identity import enroll


def exercise(app, root):
    private = rsa.generate_private_key(public_exponent=65537, key_size=3072)
    signing, verify, image = (
        root / n for n in ("test.pem", "public.pem", "signed.bin")
    )
    signing.write_bytes(
        private.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
    )
    verify.write_bytes(
        private.public_key().public_bytes(
            serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
        )
    )
    second = root / "second.bin"
    for target in (image, second):
        subprocess.run(
            ["espsecure", "sign-data", "--version", "2", "--keyfile", str(signing),
             "--output", str(target), str(app)], check=True,
        )
        verify_image(target, verify)
        if not target.read_bytes().startswith(app.read_bytes()):
            raise AssertionError("unexpected signed payload")
    print("Two verified temporary signatures differ:", image.read_bytes() != second.read_bytes())
    # Exercise the same trial policy compiled into boot and the WS callback.
    test = root / "trial"
    subprocess.run(
        [
            "c++",
            "-std=c++17",
            "-I",
            str(ROOT / "rover/main"),
            str(ROOT / "tests/rover_trial.cc"),
            "-o",
            str(test),
        ],
        check=True,
    )
    subprocess.run([str(test)], check=True)
    changed = bytearray(image.read_bytes())
    changed[1024] ^= 1
    image.write_bytes(changed)
    try:
        verify_image(image, verify)
    except subprocess.CalledProcessError:
        pass
    else:
        raise AssertionError("changed image accepted")
    def provision(device):
        csv = root / (device + ".csv")
        output = root / (device + ".bin")
        identity = dict(
            device=device,
            client="unit",
            ota="https://test.invalid/xiaozhi/ota/",
            ws="wss://test.invalid/xiaozhi/v1/",
            backup="https://backup.invalid/xiaozhi/ota/",
            ws_backup="wss://backup.invalid/xiaozhi/v1/",
            release={"version": "3.2.1", "url": "https://test.invalid/image.bin"},
        )
        enroll(root / "test.db", "enroll", identity, csv)
        subprocess.run([sys.executable, "-m", "esp_idf_nvs_partition_gen", "generate",
                        str(csv), str(output), "0x4000"], check=True, cwd=root)
        if output.stat().st_size != 0x4000:
            raise AssertionError("wrong NVS size")
        return output.read_bytes()

    if provision("synthetic-a") == provision("synthetic-b"):
        raise AssertionError("unexpected identical per-device data")
    print("PASS: signed application, tamper rejection, simulated slots, synthetic NVS")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("application", type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as work:
        exercise(args.application.resolve(), Path(work))

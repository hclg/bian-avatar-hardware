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
    subprocess.run(
        [
            "espsecure",
            "sign-data",
            "--version",
            "2",
            "--keyfile",
            str(signing),
            "--output",
            str(image),
            str(app),
        ],
        check=True,
    )
    verify_image(image, verify)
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
    csv = root / "device.csv"
    enroll(
        root / "test.db",
        "enroll",
        dict(
            device="synthetic",
            client="unit",
            ota="https://test.invalid/xiaozhi/ota/",
            ws="wss://test.invalid/xiaozhi/v1/",
            backup="https://backup.invalid/xiaozhi/ota/",
            ws_backup="wss://backup.invalid/xiaozhi/v1/",
            release={"version": "3.2.1", "url": "https://test.invalid/image.bin"},
        ),
        csv,
    )
    subprocess.run(
        [
            sys.executable,
            "-m",
            "esp_idf_nvs_partition_gen",
            "generate",
            str(csv),
            str(root / "nvs.bin"),
            "0x4000",
        ],
        check=True,
        cwd=root,
    )
    if (root / "nvs.bin").stat().st_size != 0x4000:
        raise AssertionError("wrong NVS size")
    print("PASS: signed application, tamper rejection, simulated slots, synthetic NVS")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("application", type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as work:
        exercise(args.application.resolve(), Path(work))

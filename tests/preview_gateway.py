"""Private offline readiness probe. No host, identity, service or URL input."""
import argparse
import asyncio
from contextlib import chdir
import hashlib
import json
import os
from pathlib import Path
import secrets
import sys
import tempfile

from aiohttp.test_utils import TestClient, TestServer

ROOT = Path(__file__).resolve().parents[1]


def require(ok, stage):
    if not ok:
        raise ValueError("isolated check failed: " + stage)


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def inventory(expected):
    manifest = ROOT/"manifest.json"
    require(not manifest.is_symlink() and digest(manifest) == expected, "manifest")
    data = json.loads(manifest.read_bytes())
    require(data.get("profile") == "preview-only" and data["role"] == "gateway"
            and not data["assets"] and data["target"] in ("host", "linux"), "profile")
    for name, value in data["files"].items():
        file = ROOT/name
        require(file.resolve().is_relative_to(ROOT) and not file.is_symlink()
                and digest(file) == value, "installed file")
    require("runtime/preview-only" in data["files"] and
            all(not (ROOT/name).exists() for name in ("runtime/ops","runtime/companion","bian-app")),
            "private media")


async def exercise(opus):
    sys.path.insert(0, str(ROOT/"server"))
    from bian_runtime import check
    from bian_owner import provision
    for name in list(os.environ):
        if name.startswith("BIAN_"):
            del os.environ[name]
    device, client, token, probe = (secrets.token_hex(24) for _ in range(4))
    os.environ.update(BIAN_DEVICE_ID=device, BIAN_CLIENT_ID=client, BIAN_ROVER_TOKEN=token)
    origin = "https://preview.invalid"
    config = dict(role="gateway", move=False, bridge=False, libopus=str(opus),
                  advertise="wss://preview.invalid/xiaozhi/v1/",
                  owner_origin=origin, owner_database="owner.sqlite")
    provision(config, device, client, "grant")
    backend = check(config)
    app = backend.application(preview_token=probe)
    server = TestServer(app, host="127.0.0.1", port=0)
    async with TestClient(server) as local:
        for path in ("/app/", "/companion/", "/companion/app.js", "/xiaozhi/ota/",
                     "/xiaozhi/v1/", "/bian/hub", "/api/v4/state", "/api/rover/status"):
            async with local.get(path, allow_redirects=False) as result:
                require(result.status == 404, "unexpected route")
        for path in ("/health", "/ready"):
            async with local.get(path) as result:
                require(result.status == 401, "private health")
            async with local.get(path, headers={"Authorization":"Bearer "+probe}) as result:
                value = await result.json()
                require(result.status == 200 and value["ready"] and value["owner_enabled"]
                        and not any(value[k] for k in ("device","bridge","motion","voice_configured")),
                        "offline readiness")
        path = "/companion/api"
        headers = dict(Host="preview.invalid", Origin=origin)
        async with local.post(path, headers=headers, json=dict(op="state")) as result:
            require(result.status == 401, "owner authentication")
        headers["Authorization"] = "Bearer "+Path("grant").read_text().strip()
        async with local.post(path, headers=headers, json=dict(op="state")) as result:
            view = await result.json()
            require(not view["device"] and not view["motion"] and not view["windows"]
                    and not view["model"] and view["computer"]=="disabled", "isolation")
        event = dict(op="chat", text="你好", view=view["view"], id=secrets.token_hex(16))
        for status in (200, 409):
            async with local.post(path, headers=headers, json=event) as result:
                require(result.status == status, "delivery")
                if status == 200:
                    require((await result.json())["via"]=="gateway", "local rule")
        provision(config, device, client)
        async with local.post(path, headers=headers, json=dict(op="state")) as result:
            require(result.status == 401, "revocation")
    require(backend.active is None and not backend.link.socket, "shutdown")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--digest", required=True)
    p.add_argument("--opus", type=Path, required=True)
    args = p.parse_args()
    inventory(args.digest)
    require(args.opus.is_absolute() and args.opus.is_file(), "codec")
    with tempfile.TemporaryDirectory() as tmp, chdir(tmp):
        asyncio.run(asyncio.wait_for(exercise(args.opus), 12))
    require(not Path(tmp).exists(), "cleanup")
    print(json.dumps(dict(manifest=args.digest, profile="preview-only", ready=True,
                          owner_revoked=True, offline=True, persistent_service=False,
                          ui=False, motion=False, device=False, bridge=False)))


if __name__ == "__main__":
    main()

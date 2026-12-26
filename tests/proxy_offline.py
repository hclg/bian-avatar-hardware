"""Exercise the installed Caddyfile and a private registry gateway on loopback only."""
import argparse
import asyncio
import csv
import json
import os
from pathlib import Path
import secrets
import socket
import ssl
import subprocess
import sys
import tempfile
from contextlib import AsyncExitStack

import aiohttp

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "server"))
from bian_identity import enroll


class LoopbackResolver(aiohttp.abc.AbstractResolver):
    """Keep localhost TLS/SNI even in a network namespace with only loopback."""

    async def resolve(self, host, port=0, family=socket.AF_INET):
        if host != "localhost" or family not in (socket.AF_INET, socket.AF_UNSPEC):
            raise OSError("only the isolated localhost fixture is allowed")
        return [dict(hostname=host, host="127.0.0.1", port=port, family=socket.AF_INET,
                     proto=socket.IPPROTO_TCP, flags=socket.AI_NUMERICHOST)]

    async def close(self):
        pass


async def child(stack, cwd, env, *cmd):
    proc = await asyncio.create_subprocess_exec(
        *cmd, cwd=cwd, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    async def stop():
        if proc.returncode is None:
            proc.terminate()
            try:
                await asyncio.wait_for(proc.wait(), 3)
            except TimeoutError:
                proc.kill()
                await proc.wait()
    stack.push_async_callback(stop)
    return proc


async def check(root, args, suite=None):
    env = {k:os.environ[k] for k in ("PATH","SYSTEMROOT","WINDIR") if k in os.environ}
    env.update(HOME=str(root), USERPROFILE=str(root), TMPDIR=str(root))
    with socket.socket() as a, socket.socket() as b, socket.socket() as c:
        for s in (a,b,c):
            s.bind(("127.0.0.1",0))
        voice, ota, proxy = (s.getsockname()[1] for s in (a,b,c))
    domain = f"localhost:{proxy}"
    row = dict(device="proxy-test", client="temporary", ws=f"wss://{domain}/xiaozhi/v1/",
               ota=f"https://{domain}/xiaozhi/ota/")
    enroll(root/"registry","enroll",row,root/"test.csv")
    with (root/"test.csv").open() as f:
        token = next(item[3] for item in csv.reader(f) if item[0]=="token")
    link = secrets.token_urlsafe(32)
    (root/"gateway.toml").write_text(
        f'role="gateway"\nvoice_port={voice}\nota_port={ota}\nregistry="registry"\n'
        f'bridge=true\nadvertise="{row["ws"]}"\nlibopus={json.dumps(str(args.opus.resolve()))}\n')
    subprocess.run(["openssl","req","-x509","-newkey","rsa:2048","-nodes","-days","1",
                    "-subj","/CN=localhost","-addext","subjectAltName=DNS:localhost",
                    "-keyout","test.key","-out","test.pem"], cwd=root, env=env, check=True,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10)
    cfg = json.loads(subprocess.check_output(
        [args.caddy, "adapt", "--adapter", "caddyfile", "--config",
         ROOT/"runtime/ops"/("Caddyfile.owner" if suite else "Caddyfile")], cwd=root, timeout=10,
        env=dict(env, BIAN_DOMAIN=domain, BIAN_CERT="test.pem", BIAN_CERT_KEY="test.key",
                 BIAN_VOICE_PORT=str(voice), BIAN_OTA_PORT=str(ota))))
    servers = list(cfg["apps"]["http"]["servers"].values())
    if len(servers) != 1 or not cfg["admin"]["disabled"]:
        raise ValueError("expected one isolated listener")
    # Do not modify adapted handlers, matchers, certificates, or upstream ports.
    servers[0]["listen"] = [f"127.0.0.1:{proxy}"]
    (root/"test.json").write_text(json.dumps(cfg))
    tls = ssl.create_default_context(cafile=str(root/"test.pem"))
    async with AsyncExitStack() as stack:
        if suite:
            await suite.prepare(stack,root,env,domain,row,link,token)
        launcher = ("import sys,runpy;sys.path.insert(0,sys.argv.pop(1));"
                    "runpy.run_module('bian_runtime',run_name='__main__')")
        gw = await child(stack, root, dict(env, BIAN_DEVICE_ID=row["device"], BIAN_CLIENT_ID=row["client"],
                         BIAN_LINK_TOKEN=link), sys.executable, "-I", "-B", "-c", launcher,
                         ROOT/"server","gateway.toml")
        front = await child(stack, root, env, args.caddy,"run","--config","test.json")
        http = await stack.enter_async_context(aiohttp.ClientSession(
            connector=aiohttp.TCPConnector(family=socket.AF_INET,ssl=tls,resolver=LoopbackResolver()),
            timeout=aiohttp.ClientTimeout(total=4), trust_env=False))
        direct = f"http://127.0.0.1:{voice}"
        public = f"https://{domain}"
        async with asyncio.timeout(8):
            for base in (direct, public):
                while True:
                    if gw.returncode is not None or front.returncode is not None:
                        raise RuntimeError("temporary gateway or Caddy exited")
                    try:
                        async with http.get(base+"/health",allow_redirects=False):
                            break
                    except aiohttp.ClientConnectorError:
                        await asyncio.sleep(.04)

        if suite:
            return await suite.exercise(http,public,direct)

        async def status(base, path, hdr, method="GET"):
            if path in ("/xiaozhi/v1/", "/bian/hub"):
                try:
                    protocols = ("bian-pair-v2",) if path == "/bian/hub" else ()
                    async with http.ws_connect(base+path,headers=hdr,protocols=protocols) as ws:
                        if protocols and ws.protocol != protocols[0]:
                            raise ValueError("pairing negotiation lost")
                        if path == "/xiaozhi/v1/":
                            await ws.send_json(dict(type="hello",transport="websocket",
                                audio_params=dict(format="opus",sample_rate=16000,channels=1,frame_duration=60)))
                            if (await ws.receive_json(timeout=2))["type"]!="hello":
                                raise ValueError("no device hello")
                        return 101
                except aiohttp.WSServerHandshakeError as e:
                    return e.status
            async with http.request(method, base+path, headers=hdr, allow_redirects=False) as r:
                if r.status==200 and path=="/xiaozhi/ota/" and (await r.json())["websocket"]["url"]!=row["ws"]:
                    raise ValueError("wrong discovery URL")
                return r.status

        who = {"Device-Id":row["device"],"Client-Id":row["client"]}
        rover = dict(who, Authorization="Bearer "+token)
        bridge = {"Authorization":"Bearer "+link}
        results = {}
        for name, main, discovery in (("direct",direct,f"http://127.0.0.1:{ota}"),("proxy",public,public)):
            results[name] = [
                await status(discovery,"/xiaozhi/ota/",rover),
                await status(discovery,"/xiaozhi/ota/",rover,"POST"),
                await status(main,"/xiaozhi/v1/",rover),
                await status(main,"/bian/hub",bridge),
                await status(discovery,"/xiaozhi/ota/",who),
                await status(main,"/xiaozhi/v1/",who),
                await status(main,"/bian/hub",{}),
                await status(main,"/xiaozhi/v1/",dict(rover,Origin="https://example.invalid")),
                await status(main,"/bian/hub",rover)]
        results["private"] = [await status(public,p,bridge) for p in (
            "/health","/ready","/bian/uplink","/api/v4/state","/bian/hub/","/xiaozhi/ota/extra","/xiaozhi/v1")]
        print(json.dumps(results))
        if (results["direct"] != [200,200,101,101,403,401,401,401,401]
                or results["proxy"] != results["direct"] or set(results["private"]) != {404}):
            raise SystemExit("route or authentication mismatch")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--caddy", type=Path, required=True)
    parser.add_argument("--opus", type=Path, required=True)
    args = parser.parse_args()
    args.caddy = args.caddy.resolve(strict=True)
    with tempfile.TemporaryDirectory() as tmp:
        asyncio.run(check(Path(tmp), args))

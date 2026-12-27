"""Operator-only V5 release window on the dedicated device gateway (Linux).

Never enroll or sign on the gateway. Supply the offline-verified image digest.
"""
import argparse
import hashlib
import os
from pathlib import Path
import re
import subprocess
import tempfile
import tomllib
import urllib.request

CONFIG = Path("/etc/bian-device/gateway.toml")
PROXY = Path("/opt/1panel/www/conf.d/bian.hclogo.cn.conf")
WEB = Path("/opt/1panel/www/sites/bian.hclogo.cn/firmware")
NGINX = ["docker", "exec", "OpenResty", "openresty"]


def require(ok, message):
    if not ok:
        raise SystemExit(message)


def replace(path, data, previous):
    st = path.stat()
    require(not path.is_symlink() and path.read_bytes() == previous, "file changed")
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        f.write(data)
        os.fchown(f.fileno(), st.st_uid, st.st_gid)
        os.fchmod(f.fileno(), st.st_mode & 0o777)
        f.flush()
        os.fsync(f.fileno())
    os.replace(f.name, path)


def reload_proxy():
    subprocess.run(NGINX + ["-t"], check=True)
    subprocess.run(NGINX + ["-s", "reload"], check=True)


def restart():
    subprocess.run(["systemctl", "restart", "bian-device"], check=True)


def apply(path, previous, data, reload):
    replace(path, data, previous)
    try:
        reload()
    except BaseException:
        replace(path, previous, data)
        reload()
        raise


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=["stage", "offer", "withdraw", "unpublish"])
    parser.add_argument("version")
    parser.add_argument("sha256")
    parser.add_argument("--idle-reboot", action="store_true")
    args = parser.parse_args()
    v = args.version
    require(re.fullmatch(r"5(?:[.](?:0|[1-9][0-9]{0,4})){2}", v), "bad version")
    route = f"/bian/firmware/{v}.bin"
    url = "https://bian.hclogo.cn" + route
    location = (f"location = {route} {{\n"
                f"    alias /www/sites/bian.hclogo.cn/firmware/{v}.bin;\n"
                "    default_type application/octet-stream; gzip off;\n"
                "    add_header Cache-Control no-store always;\n"
                "    limit_except GET { deny all; }\n}\n").encode()
    block = (f'\n[offer_release]\nversion = "{v}"\nurl = "{url}"\n'
             f'reboot_idle = {str(args.idle_reboot).lower()}\n').encode()
    cfg = CONFIG.read_bytes()
    nginx = PROXY.read_bytes()
    if args.mode == "withdraw":
        require(cfg.endswith(block), "offer changed or wrong reboot mode")
        apply(CONFIG, cfg, cfg[:-len(block)], restart)
        return
    require("offer_release" not in tomllib.loads(cfg.decode()), "withdraw active offer first")
    if args.mode == "unpublish":
        require(nginx.count(location) == 1, "unexpected location")
        apply(PROXY, nginx, nginx.replace(location, b""), reload_proxy)
        return
    source = WEB / (v + ".bin")
    require(source.is_file() and not source.is_symlink() and
            4096 < source.stat().st_size <= 0x3f0000, "invalid input")
    data = source.read_bytes()
    require(hashlib.sha256(data).hexdigest() == args.sha256 and
            data[48:80].split(b"\0")[0] == v.encode() and
            data[80:112].split(b"\0")[0] == b"bian", "digest, version or project mismatch")
    if args.mode == "stage":
        anchor = b"location = /bian/discovery/ {"
        require(nginx.count(anchor) == 1 and b"/bian/firmware/" not in nginx, "inspect proxy")
        apply(PROXY, nginx, nginx.replace(anchor, location + anchor), reload_proxy)
        return
    require(nginx.count(location) == 1, "missing location")
    with urllib.request.urlopen(url, timeout=20) as response:
        require(response.url == url and response.status == 200 and
                int(response.headers["Content-Length"]) == len(data) and
                response.read(len(data)+1) == data, "public image mismatch")
    tomllib.loads((cfg+block).decode())
    apply(CONFIG, cfg, cfg+block, restart)


if __name__ == "__main__":
    main()

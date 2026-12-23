"""First run, local user only. No listener, network, hardware, model download or login endpoint."""
import argparse
import json
import os
from pathlib import Path
import secrets
import sys
import tomllib

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"server"))
import bian_owner


def create(folder, role, origin=None, *, tasks=False, personal=False, model_port=8080, model_free=False):
    if (Path(__file__).resolve().parents[1]/"runtime/model-free").exists():
        model_free = True
    if role not in ("software","pc") or not 1<=model_port<=65535 or model_free and role!="software":
        raise ValueError("invalid role or port")
    folder = folder.absolute()
    config = folder / ("gateway.toml" if role=="software" else "hub.toml")
    if role=="software":
        if not origin or tasks:
            raise ValueError("provide an HTTPS origin; tasks stay on PC")
        text = f'''role = "gateway"
software_only = true
software_owner = true
owner_origin = {json.dumps(origin)}
owner_database = {json.dumps(str(folder/"owner.sqlite"))}
'''
        bian_owner.settings(tomllib.loads(text))
    else:
        if origin or personal:
            raise ValueError("PC needs no public origin")
        text = f'''role = "hub"
profile = "{secrets.token_hex(8)}"
database = {json.dumps(str(folder/"hub.sqlite"))}
agent = {str(tasks).lower()}
apps = []
'''
    text += 'move = false\nshare_context = false\n'
    text += 'gateway_inference = "off"\n' if model_free else f'''[llm]
url = "http://127.0.0.1:{model_port}/v1"
model = "bian-local"
'''
    folder.mkdir(mode=0o700)
    with config.open("x",encoding="utf8") as out:
        out.write(text)
    if role=="software":
        bian_owner.provision(tomllib.loads(text),output=folder/"owner-once.txt",software=True,personal=personal)
    return config


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("role",choices=["software","pc"])
    p.add_argument("folder",type=Path)
    p.add_argument("--origin")
    p.add_argument("--model-port",type=int,default=8080)
    p.add_argument("--model-free",action="store_true",help="software gateway with no local inference")
    p.add_argument("--personal-continuation",action="store_true",help="individual software grant only, never shared")
    p.add_argument("--tasks",action="store_true",help="opt into local PC tasks and preferences")
    args=p.parse_args()
    try:
        path=create(args.folder,args.role,args.origin,tasks=args.tasks,personal=args.personal_continuation,
                    model_port=args.model_port,model_free=args.model_free)
        print("Created",path)
        print("Private 24h software code in owner-once.txt" if args.role=="software" else
              "Start with runtime/ops/windows.ps1 -Personal -Config <hub.toml>")
    except (OSError,ValueError):
        p.error("use a fresh protected directory and a valid configuration")

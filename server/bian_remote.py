"""Independent approvals for one software page or the current personal permanent code.

Only the offline administrator CLI issues approvals. A request contains the
hash of a random page proof, never the proof itself or the software code.
"""
import argparse
from contextlib import closing
import hmac
from pathlib import Path
import re
import secrets
import sqlite3
import time
import tomllib
from typing import NamedTuple

from bian_identity import digest

PROVIDERS = ("qwen", "ag")
HEX = re.compile("[0-9a-f]{64}")


def binding(cfg, owner, provider):
    item = cfg[provider]
    version="transition-ag-v1" if cfg.get("gateway_inference")=="transition_ag" else "remote-v1"
    return digest("|".join((version, cfg["owner_origin"], owner, provider,
                            item["url"].rstrip("/"), item["model"])))


class OwnerAccess(NamedTuple):
    owner: str
    provider: str
    grant: str


def owner_target(cfg, owner, provider):
    # Use the same ledger as legacy page grants. A different profile or
    # destination must be explicitly approved again, even with the same code.
    limit = cfg.get("cloud_calls_per_day")
    if provider == "ag" and (type(limit) is not int or not 1 <= limit <= 20):
        raise ValueError("personal Gemini requires a daily limit of at most 20")
    ledger = cfg["budget_database" if provider == "ag" else "qwen_budget_database"]
    return digest("personal-v1|" + binding(cfg, owner, provider) + "|" + str(Path(ledger).absolute()))


def change_owner(cfg, provider, *, enable, verified=False):
    """Offline only. Never read the plaintext code or rewrite its lifetime."""
    from bian_owner import SOFTWARE, scope, settings, valid_owner
    from bian_providers import remote_config
    path, origin = settings(cfg)
    if (provider not in PROVIDERS or path.is_symlink() or cfg.get("software_only") is not True
            or cfg.get("software_owner") is not True or cfg.get("gateway_inference") not in ("off","transition_ag")):
        raise ValueError()
    if enable and (verified is not True or provider not in remote_config(cfg)):
        raise ValueError()
    with closing(sqlite3.connect(path.as_uri()+"?mode=rw",uri=True)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("CREATE TABLE IF NOT EXISTS owner_remote_grants "
                   "(provider TEXT PRIMARY KEY, target TEXT NOT NULL, grant_id TEXT NOT NULL)")
        db.execute("DELETE FROM owner_remote_grants WHERE provider=?", (provider,))
        # No surviving fallback proof when switching modes or withdrawing access.
        if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='remote_pages'").fetchone():
            db.execute("UPDATE remote_pages SET until=0 WHERE provider=?", (provider,))
        if enable:
            current = valid_owner(db, SOFTWARE, scope(SOFTWARE,digest(origin)), time.time())
            if not current or current[1] is not None:
                raise ValueError()
            db.execute("INSERT INTO owner_remote_grants VALUES(?,?,?)",
                       (provider,owner_target(cfg,current[0],provider),secrets.token_hex(16)))


def owner_grants(path, cfg, owner):
    """Return only opaque grant generations. Recheck the permanent marker on every use."""
    from bian_owner import SOFTWARE, scope, valid_owner
    if (path.is_symlink() or cfg.get("software_only") is not True or cfg.get("software_owner") is not True
            or cfg.get("gateway_inference") not in ("off","transition_ag")):
        return {}
    try:
        with closing(sqlite3.connect(path.as_uri()+"?mode=ro",uri=True,timeout=.015)) as db:
            db.execute("BEGIN")
            current = valid_owner(db, SOFTWARE, scope(SOFTWARE,digest(cfg["owner_origin"])), time.time())
            if not current or current[1] is not None or not hmac.compare_digest(current[0],owner):
                return {}
            rows = db.execute("SELECT provider,target,grant_id FROM owner_remote_grants").fetchall()
    except (sqlite3.Error,ValueError,TypeError,KeyError,OSError):
        return {}
    result = {}
    for provider,target,grant in rows:
        try:
            if (provider in PROVIDERS and cfg[provider]["enabled"] is True
                    and (provider == "ag" or cfg["gateway_inference"] == "off")
                    and re.fullmatch("[a-f0-9]{32}",grant)
                    and hmac.compare_digest(target,owner_target(cfg,owner,provider))):
                result[provider] = grant
        except (ValueError,TypeError,KeyError,OSError):
            continue
    return result


def ticket(cfg, owner, provider, page, issued):
    target = binding(cfg, owner, provider)
    return f"{provider}.{issued}.{page}." + digest(f"{target}|{issued}|{page}")


def change(cfg, provider, request, *, approve=False, verified=False, minutes=15):
    """One active page per provider. Never modify the owner or its expiry."""
    from bian_owner import SOFTWARE, scope, settings, valid_owner
    path, origin = settings(cfg)
    if (provider not in PROVIDERS or path.is_symlink() or cfg.get("software_only") is not True
            or cfg.get("software_owner") is not True or (cfg.get("gateway_inference") != "off"
                and not (cfg.get("gateway_inference")=="transition_ag" and provider=="ag"))
            or not re.fullmatch(r"(qwen|ag)\.[0-9]{10}\.[a-f0-9]{64}\.[a-f0-9]{64}",request)):
        raise ValueError()
    _, issued, page, _ = request.split(".")
    with closing(sqlite3.connect(path.as_uri()+"?mode=rw",uri=True)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        now = time.time()
        grant = valid_owner(db, SOFTWARE, scope(SOFTWARE,digest(origin)), now)
        if not grant or not hmac.compare_digest(ticket(cfg,grant[0],provider,page,issued), request):
            raise ValueError()
        target = binding(cfg,grant[0],provider)
        if not approve:
            if not disable(db,target,page):
                raise ValueError()
            return
        if (not verified or not 1<=minutes<=60 or cfg[provider].get("enabled") is not True
                or not 0<=now-int(issued)<=600):
            raise ValueError()
        from bian_providers import remote_config
        remote_config(cfg)
        db.execute("CREATE TABLE IF NOT EXISTS remote_pages (provider TEXT, target TEXT, page TEXT PRIMARY KEY, until INTEGER)")
        db.execute("UPDATE remote_pages SET until=0 WHERE provider=?",(provider,))
        # A retired proof cannot be made live by approving an old request again.
        deadline = int(now)+60*minutes
        if grant[1] is not None:
            deadline = min(grant[1], deadline)
        db.execute("INSERT INTO remote_pages VALUES(?,?,?,?)",
                   (provider,target,page,deadline))


def disable(db,target,page):
    return db.execute("UPDATE remote_pages SET until=0 WHERE target=? AND page=? AND until>0",
                      (target,page)).rowcount == 1


def expires(path,cfg,access,*,release=False):
    """Callers also check the live owner. Permission lookup fails closed."""
    owner,provider,page = access
    try:
        target = binding(cfg,owner,provider)
        mode = "rw" if release else "ro"
        with closing(sqlite3.connect(path.as_uri()+"?mode="+mode,uri=True,timeout=.015)) as db, db:
            if release:
                return disable(db,target,page)
            row = db.execute("SELECT until FROM remote_pages WHERE provider=? AND target=? AND page=?",
                             (provider,target,page)).fetchone()
        if row and type(row[0]) is int and time.time()<row[0]:
            return row[0]
    except (sqlite3.Error,KeyError,TypeError,ValueError,OSError):
        pass
    return 0


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action",choices=("approve","revoke","owner-enable","owner-disable"))
    parser.add_argument("config",type=Path)
    parser.add_argument("--provider",choices=PROVIDERS,required=True)
    parser.add_argument("--request-file",type=Path)
    parser.add_argument("--verified-individual",action="store_true",help="verified individual and exclusive page or permanent code")
    parser.add_argument("--minutes",type=int)
    args=parser.parse_args()
    try:
        from bian_runtime import storage
        with args.config.open("rb") as source:
            config=tomllib.load(source)
        storage(config)
        if args.action.startswith("owner-"):
            if args.request_file is not None or args.minutes is not None:
                raise ValueError()
            change_owner(config,args.provider,enable=args.action=="owner-enable",verified=args.verified_individual)
        else:
            if not args.request_file or args.request_file.is_symlink() or not args.request_file.is_file():
                raise ValueError()
            with args.request_file.open("rb") as source:
                request=source.read(256)
            if len(request)>=256:
                raise ValueError()
            change(config,args.provider,request.decode("ascii").strip(),approve=args.action=="approve",
                   verified=args.verified_individual,minutes=15 if args.minutes is None else args.minutes)
    except (OSError,sqlite3.Error,KeyError,TypeError,ValueError):
        raise SystemExit("No change confirmed. Verify provider, target, request, expiry and administrator approval.") from None
    print("Remote permission updated locally. Software code and lifetime unchanged.")

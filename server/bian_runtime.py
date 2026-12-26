"""Foreground entry point. Neither mode starts the other, tunnels, or the legacy daemon."""

import argparse
import asyncio
import os
import sqlite3
import sys
import tomllib
from contextlib import AsyncExitStack, closing
from pathlib import Path

from aiohttp import web
from bian_gateway import Gateway
from bian_assets import ASR_FILES, TTS_FILES, configure, require_files
from bian_hub import Hub
from bian_media import Codec
from bian_providers import Providers, page_profile


def storage(config):
    """Protect SQLite files and their sidecars from accidental journal appends."""
    occupied = []
    for key in ("registry", "database", "budget_database", "qwen_budget_database", "owner_database", "journal"):
        value = config.get(key)
        if value is None or (key=="database" and value==":memory:"):
            continue
        path = Path(value)
        # Enrollment is an offline admin operation. The service only opens
        # the existing registry in mode=ro, including during credential checks.
        if key == "registry":
            if path.is_symlink() or not path.is_file() or not os.access(path, os.R_OK):
                raise ValueError("missing or unusable data path")
        elif (path.is_symlink() or not os.access(path.parent, os.W_OK)
              or path.exists() and (not path.is_file() or not os.access(path, os.W_OK))):
            raise ValueError("missing or unusable data path")
        path = path.resolve()
        suffixes = ("",) if key=="journal" else ("","-wal","-shm","-journal")
        for suffix in suffixes:
            name = Path(str(path)+suffix)
            if any(other==name or (name.exists() and other.exists() and name.samefile(other))
                   for other in occupied):
                raise ValueError("use distinct database and journal files")
            occupied.append(name)
        if key!="journal" and path.exists():
            try:
                with closing(sqlite3.connect(path.as_uri()+"?mode=ro",uri=True,timeout=.15)) as db:
                    if db.execute("PRAGMA quick_check(1)").fetchone()!=("ok",):
                        raise ValueError("database integrity check failed")
            except sqlite3.Error:
                raise ValueError("database unavailable or damaged") from None


def check(config):
    if ((Path(__file__).resolve().parents[1]/"runtime/model-free").exists()
            and config.get("gateway_inference")!="off"):
        raise ValueError("model-free media requires gateway_inference off")
    if ((Path(__file__).resolve().parents[1]/"runtime/transition-ag").exists()
            and config.get("gateway_inference")!="transition_ag"):
        raise ValueError("transition media requires transition_ag")
    if "gateway_inference" in config:
        page_profile(config)
    configure(config)
    role = config["role"]
    if role not in ("gateway", "hub"):
        raise ValueError("invalid role")
    if role == "gateway" and {"hub_timing", "planner", "rule_conditions", "prefer_rules", "profile", "hindsight", "database", "bridge_url", "owner_chat", "software_chat", "automatic_chat"}.intersection(config):
        raise ValueError("profiles, tasks and memory belong on the Windows Hub")
    if role == "hub" and {"bridge", "registry", "advertise", "libopus", "voice_timing", "owner_database", "owner_origin", "software_only", "software_owner"}.intersection(config):
        raise ValueError("device and speech settings belong on the gateway")
    if "condition_reads" in config and (role != "gateway" or type(config["condition_reads"]) is not bool
            or config["condition_reads"] and config.get("bridge") is not True):
        raise ValueError("condition reads need a paired gateway bridge")
    if "agent" in config and type(config["agent"]) is not bool:
        raise ValueError("agent must be boolean")
    if role == "hub" and "hindsight" in config and config.get("agent") is not True:
        raise ValueError("memory comparison needs the local agent")
    if role == "gateway" and config.get("agent") is True and config.get("bridge") is not True:
        raise ValueError("voice tasks need an authenticated Windows Hub bridge")
    ports = (
        [config.get("hub_port", 8010)]
        if role == "hub"
        else [config.get("voice_port", 8000)] if config.get("software_only") is True
        else [config.get("voice_port", 8000), config.get("ota_port", 8003)]
    )
    if any(type(n) is not int or not 1 <= n <= 65535 for n in ports) or len(set(ports)) != len(ports):
        raise ValueError("invalid or duplicate ports")
    if config.get("move") is not False and "move" in config:
        raise ValueError("automatic motion is disabled")
    if config.get("require_voice") and not (config.get("asr") and config.get("tts")):
        raise ValueError("missing ASR or TTS")
    storage(config)
    if config.get("gateway_inference")=="transition_ag":
        from bian_owner import SOFTWARE, settings
        existing=settings(config)
        if not existing:
            raise ValueError("transition requires existing software identity storage")
        owner,_=existing
        try:
            with closing(sqlite3.connect(owner.as_uri()+"?mode=ro",uri=True,timeout=.15)) as db:
                if not db.execute("SELECT 1 FROM owner WHERE id=?",(SOFTWARE,)).fetchone():
                    raise ValueError("missing existing software identity")
        except sqlite3.Error:
            raise ValueError("transition requires existing software identity storage") from None
    for name in ("asr", "tts", "llm", "fallback"):
        if name not in config:
            continue
        item = config[name]
        if name in ("asr", "tts") and role != "gateway":
            raise ValueError("speech providers belong on the gateway")
        if name == "asr" and item.get("engine") == "paraformer-small":
            if config.get("address", "enforce") != "enforce":
                raise ValueError("local read-only speech requires enforced addressing")
            continue  # Providers verifies all file digests and loads the native session.
        if "engine" in item and item["engine"] != {"asr": "vosk", "tts": "espeak-ng"}.get(name):
            raise ValueError("unsupported speech engine")
        if name == "asr" and item.get("engine") == "vosk":
            if item.get("cloud") or item.get("url") or item.get("binary"):
                raise ValueError("conflicting ASR mode")
            require_files(Path(item.get("model", "")), ASR_FILES)
            continue
        if item.get("cloud") and not config.get("cloud_calls_per_day"):
            raise ValueError("configure a daily cloud request limit")
        espeak = name == "tts" and item.get("engine") == "espeak-ng"
        if espeak:
            if not item.get("binary") or item.get("cloud") or item.get("url"):
                raise ValueError("expected local eSpeak NG")
            require_files(Path(item.get("data", "")) / "espeak-ng-data", TTS_FILES)
        if (not item.get("model") and not espeak) or not (item.get("binary") or item.get("url")):
            raise ValueError("missing provider parameters")
        if item.get("key_env") and not os.getenv(item["key_env"]):
            raise ValueError("missing provider credential")
        if item.get("binary"):
            for key in ("binary",) if espeak else ("binary", "model"):
                path = Path(item[key])
                if (
                    not path.is_absolute()
                    or not path.is_file()
                    or not os.access(path, os.X_OK if key == "binary" else os.R_OK)
                ):
                    raise ValueError("missing provider binary or model")
        elif name == "tts" and not item.get("voice"):
            raise ValueError("missing voice")
    if role == "gateway":
        gateway = Gateway(config)
        if not gateway.software_only:
            Codec(config.get("libopus"), 60).close()
        return gateway
    else:
        if not config.get("database"):
            raise ValueError("missing database")
        Hub.validate(config)
        Providers(config)


def applications(config, gateway=None):
    if config["role"] == "gateway":
        gateway = gateway or Gateway(config)
        if gateway.software_only:
            return [(config.get("voice_port", 8000), gateway.application("voice"))]
        return [
            (config.get("voice_port", 8000), gateway.application("voice")),
            (config.get("ota_port", 8003), gateway.application("ota")),
        ]
    if config["role"] == "hub":
        return [(config.get("hub_port", 8010), Hub(config).application())]
    raise ValueError("unknown role")


async def serve(config, gateway=None):
    async with AsyncExitStack() as stack:
        for port, app in applications(config, gateway):
            runner = web.AppRunner(app, access_log=None, handler_cancellation=True)
            await runner.setup()
            stack.push_async_callback(runner.cleanup)
            await web.TCPSite(runner, "127.0.0.1", port).start()
        await asyncio.Event().wait()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("config", type=Path)
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--hub-port", action="store_true")
    args = parser.parse_args()
    try:
        if (Path(__file__).resolve().parents[1]/"runtime/preview-only").exists():
            raise ValueError("preview media cannot start a service, use tests/preview_gateway.py")
        with args.config.open("rb") as file:
            settings = tomllib.load(file)
        prepared = check(settings)
        if prepared and prepared.providers.page_remote:
            label="gateway local inference off" if prepared.providers.model_free else "transition: existing loopback primary"
            print(label+"; remote options:",
                  ", ".join(sorted(prepared.providers.remote)) or "none",flush=True)
            for name in sorted(prepared.providers.unavailable):
                print(name+" disabled: missing or invalid dedicated credential",file=sys.stderr,flush=True)
        if args.hub_port:
            if settings["role"] != "hub":
                raise ValueError("wrong role")
            print(settings.get("hub_port", 8010))
        elif args.check:
            if prepared and prepared.providers.workers:
                asyncio.run(prepared.check_workers())
            print("configuration OK; local resources checked")
        else:
            asyncio.run(serve(settings, prepared))
    except KeyboardInterrupt:
        pass
    except (ValueError, RuntimeError, TypeError, KeyError, OSError) as error:
        print(
            "Startup failed:",
            type(error).__name__,
            str(error)
            if type(error) in (RuntimeError, ValueError)
            else "check credentials, config, paths and runtime dependencies",
            file=sys.stderr,
        )
        sys.exit(2)

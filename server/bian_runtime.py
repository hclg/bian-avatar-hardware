"""Foreground entry point. Neither mode starts the other, tunnels, or the legacy daemon."""

import argparse
import asyncio
import tomllib
from contextlib import AsyncExitStack
from pathlib import Path

from aiohttp import web
from bian_gateway import Gateway
from bian_hub import Hub


def applications(config):
    if config["role"] == "gateway":
        gateway = Gateway(config)
        return [
            (config.get("voice_port", 8000), gateway.application("voice")),
            (config.get("ota_port", 8003), gateway.application("ota")),
        ]
    if config["role"] == "hub":
        return [(config.get("hub_port", 8010), Hub(config).application())]
    raise ValueError("unknown role")


async def serve(config):
    async with AsyncExitStack() as stack:
        for port, app in applications(config):
            runner = web.AppRunner(app, access_log=None, handler_cancellation=True)
            await runner.setup()
            stack.push_async_callback(runner.cleanup)
            await web.TCPSite(runner, "127.0.0.1", port).start()
        await asyncio.Event().wait()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("config", type=Path)
    with parser.parse_args().config.open("rb") as file:
        settings = tomllib.load(file)
    try:
        asyncio.run(serve(settings))
    except KeyboardInterrupt:
        pass

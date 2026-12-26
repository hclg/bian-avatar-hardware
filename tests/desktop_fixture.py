"""Compile the test client before opening any time-sensitive rover sessions."""
import asyncio
import os
from pathlib import Path
import tempfile


async def run_client(*args, **env):
    proc = await asyncio.create_subprocess_exec(
        "dotnet", *args, stdout=asyncio.subprocess.PIPE,
        env=dict(os.environ, DOTNET_SYSTEM_NET_DISABLEIPV6="1", **env),
    )
    try:
        stdout, _ = await asyncio.wait_for(proc.communicate(), 120)
    finally:
        if proc.returncode is None:
            proc.kill()
            await proc.wait()
    if proc.returncode:
        raise AssertionError(stdout.decode())
    return stdout.decode()


async def build_client(case):
    project = Path(__file__).parent / "desktop_safety/Brake.csproj"
    out = case.enterContext(tempfile.TemporaryDirectory())
    await run_client("build", str(project), "--artifacts-path", out, "--source", out,
                     "--disable-build-servers", "-c", "Release")
    return str(Path(out) / "bin/Brake/release/Brake.dll")

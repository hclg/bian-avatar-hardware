"""Bounded SiliconFlow speech, used only by the dedicated device adapter."""
import asyncio
from datetime import datetime, timedelta, timezone
from pathlib import Path
import sqlite3

import aiohttp

MODEL = "FunAudioLLM/CosyVoice2-0.5B"
URL = "https://api.siliconflow.cn/v1/audio/speech"
BUDGET = Path("/var/lib/bian-web-e102106/private/device-speech.sqlite")
DAILY_BYTES = 20000  # 0.05 CNY per 1000 UTF-8 bytes. Review if the tariff changes.


def reserve(size, path=BUDGET):
    if not 0 < size <= 1600:
        return False
    day = datetime.now(timezone(timedelta(hours=8))).date().isoformat()
    db = sqlite3.connect(path, timeout=1)
    try:
        with db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("CREATE TABLE IF NOT EXISTS speech(day TEXT PRIMARY KEY, used INTEGER NOT NULL)")
            db.execute("INSERT OR IGNORE INTO speech VALUES(?,0)", (day,))
            return db.execute("UPDATE speech SET used=used+? WHERE day=? AND used BETWEEN 0 AND ?",
                              (size, day, DAILY_BYTES-size)).rowcount == 1
    finally:
        db.close()


async def audio(text, key, voice="claire"):
    if voice not in {"claire", "anna"} or not isinstance(text, str) or not text.strip():
        raise ValueError("invalid speech request")
    if not await asyncio.to_thread(reserve, len(text.encode())):
        raise PermissionError("daily speech budget")
    timeout = aiohttp.ClientTimeout(total=22, sock_connect=3, sock_read=5)
    async with aiohttp.ClientSession(timeout=timeout) as client:
        async with client.post(URL, allow_redirects=False, headers={"Authorization": "Bearer " + key},
                               json=dict(model=MODEL, voice=MODEL+":"+voice, input=text, speed=1.0,
                                         response_format="pcm", sample_rate=24000, stream=True)) as r:
            if r.status != 200 or r.content_type not in ("audio/pcm", "application/octet-stream",
                                                        "audio/x-pcm", "audio/mpeg"):
                raise ValueError((r.status, r.content_type))
            size = 0
            async for chunk in r.content.iter_chunked(11520):
                if not size and chunk.startswith((b"RIFF", b"ID3", b"OggS", b"{")):
                    raise ValueError("unexpected audio container")
                size += len(chunk)
                if size > 1440000:
                    raise ValueError("speech too long")
                yield chunk
            if not size or size % 2:
                raise ValueError("truncated PCM")

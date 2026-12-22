"""Per-installation daily cloud request ceiling. Never store request bodies."""
import asyncio
import hashlib
import time
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
import sqlite3


async def serialized(lock, fn, *args):
    """One outstanding storage operation per lane, even after caller cancellation."""
    await lock.acquire()
    try:
        job = asyncio.get_running_loop().run_in_executor(None,fn,*args)
    except BaseException:
        lock.release()
        raise

    def done(result):
        lock.release()
        if not result.cancelled():
            result.exception()

    job.add_done_callback(done)
    return await asyncio.shield(job)


class Deliveries:
    """Reserve a short-lived opaque event once. Never cache text, replies or consent."""
    def __init__(self, database, scope):
        self.path = None if str(database) == ":memory:" or not database else Path(database).absolute()
        self.scope = scope
        self.lock = asyncio.Lock()
        self.memory = {}
        self.pending = 0

    async def admit(self, event):
        if not isinstance(event, str) or not 0 < len(event) <= 64:
            raise ValueError("invalid event")
        key = hashlib.sha256((self.scope + "\0" + event).encode()).hexdigest()
        if not self.path:
            now = time.monotonic()
            self.memory = {k:t for k,t in self.memory.items() if t > now}
            if key in self.memory:
                return "duplicate"
            if len(self.memory) >= 1024:
                return "unavailable"
            self.memory[key] = now + 120
            return "new"
        if self.pending >= 16:
            return "unavailable"
        self.pending += 1
        try:
            async with asyncio.timeout(.3):
                return await serialized(self.lock, self.reserve, key)
        except (TimeoutError, sqlite3.Error, OSError):
            return "unavailable"
        finally:
            self.pending -= 1

    def reserve(self, key):
        if self.path.is_symlink():
            return "unavailable"
        with closing(sqlite3.connect(self.path, timeout=.15)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("CREATE TABLE IF NOT EXISTS delivered(event TEXT PRIMARY KEY, expires REAL NOT NULL)")
            now = time.time()
            db.execute("DELETE FROM delivered WHERE expires<=?", (now,))
            if db.execute("SELECT 1 FROM delivered WHERE event=?", (key,)).fetchone():
                return "duplicate"
            if db.execute("SELECT count(*) FROM delivered").fetchone()[0] >= 1024:
                return "unavailable"
            db.execute("INSERT INTO delivered VALUES(?,?)", (key,now+120))
            return "new"


class DailyLimit:
    def __init__(self, cfg):
        self.limit = cfg.get("cloud_calls_per_day", 0)
        self.path = cfg.get("budget_database")
        self.floor = {}
        self.lock = asyncio.Lock()
        if type(self.limit) is not int or not 0 <= self.limit < 2**63:
            raise ValueError("invalid cloud call budget")
        if self.limit:
            # Every reservation opens a new connection. SQLite's :memory: would
            # silently give every call its own empty balance.
            if (not isinstance(self.path, (str, Path)) or not str(self.path).strip()
                    or str(self.path).strip().lower().startswith((":memory:", "file:"))
                    or "\x00" in str(self.path)):
                raise ValueError("use a persistent cloud budget database path")
            self.path = Path(self.path).absolute()
            if self.path.is_symlink() or self.path.exists() and not self.path.is_file():
                raise ValueError("expected a regular cloud budget database file")

    async def admit(self):
        # A cancelled reservation can cost a credit, never authorize a later call.
        return bool(self.limit) and await serialized(self.lock,self.reserve)

    def reserve(self):
        if not self.limit:
            return False
        day = datetime.now(timezone.utc).date().isoformat()
        try:
            if self.path.is_symlink() or self.floor and not self.path.is_file():
                return False
            with closing(sqlite3.connect(self.path, timeout=0.15)) as db, db:
                db.execute("BEGIN IMMEDIATE")
                db.execute("CREATE TABLE IF NOT EXISTS usage_days(day TEXT PRIMARY KEY, calls INTEGER)")
                values = db.execute("SELECT calls FROM usage_days WHERE day=?", (day,)).fetchall()
                if len(values) > 1:
                    return False
                prior = values[0][0] if values else 0
                # A running process must not regain credit through a damaged
                # counter, dropped table or restoration of an older copy.
                if type(prior) is not int or not self.floor.get(day, 0) <= prior < self.limit:
                    return False
                if values:
                    db.execute("UPDATE usage_days SET calls=calls+1 WHERE day=?", (day,))
                else:
                    db.execute("INSERT INTO usage_days(day,calls) VALUES(?,1)", (day,))
                if db.execute("SELECT calls FROM usage_days WHERE day=?", (day,)).fetchall() != [(prior+1,)]:
                    return False
            self.floor[day] = max(self.floor.get(day, 0), prior+1)
            return True
        except (sqlite3.Error, OSError):
            return False

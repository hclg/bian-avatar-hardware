"""Per-installation daily cloud request ceiling. Never store request bodies."""

import sqlite3
from contextlib import closing
from datetime import datetime, timezone


class DailyLimit:
    def __init__(self, cfg):
        self.limit = cfg.get("cloud_calls_per_day", 0)
        self.path = cfg.get("budget_database")
        if type(self.limit) is not int or self.limit < 0 or (self.limit and not self.path):
            raise ValueError("invalid cloud call budget")

    def reserve(self):
        if not self.limit:
            return False
        day = datetime.now(timezone.utc).date().isoformat()
        try:
            with closing(sqlite3.connect(self.path, timeout=0.15)) as db, db:
                db.execute("CREATE TABLE IF NOT EXISTS usage_days(day TEXT PRIMARY KEY, calls INTEGER)")
                cur = db.execute(
                    "INSERT INTO usage_days VALUES(?,1) ON CONFLICT(day) DO UPDATE SET calls=calls+1 WHERE calls<?",
                    (day, self.limit),
                )
                return cur.rowcount == 1
        except sqlite3.Error:
            return False

"""Small SQLite store for cleaning history (our own long-term history)."""

import json
import sqlite3
import time
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS clean_records (
    begin INTEGER PRIMARY KEY,
    end INTEGER,
    duration INTEGER,          -- seconds
    area REAL,                 -- m^2
    clean_type TEXT,
    start_type TEXT,
    finish_reason TEXT,
    complete INTEGER,
    wash_count INTEGER,
    dust_collected INTEGER
);
CREATE TABLE IF NOT EXISTS room_cleans (
    ts INTEGER NOT NULL,
    segment_id INTEGER NOT NULL,
    source TEXT,               -- 'map' (detected after a run) / 'full' (whole-home record)
    PRIMARY KEY (ts, segment_id)
);
CREATE TABLE IF NOT EXISTS routines (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    revision INTEGER NOT NULL DEFAULT 1,
    settings TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS home_preferences (
    name TEXT PRIMARY KEY,
    value INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS maintenance_events (
    id INTEGER PRIMARY KEY,
    part TEXT NOT NULL,
    ts INTEGER NOT NULL,
    empty_count INTEGER
);
CREATE TABLE IF NOT EXISTS consumable_snapshots (
    ts INTEGER PRIMARY KEY,
    json TEXT NOT NULL
);
"""


class DB:
    def __init__(self, path: Path) -> None:
        self.conn = sqlite3.connect(path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(SCHEMA)
        self.conn.commit()

    # --- clean records -------------------------------------------------
    def known_record_ids(self) -> set[int]:
        return {r[0] for r in self.conn.execute("SELECT begin FROM clean_records")}

    def add_record(self, rec: dict) -> None:
        self.conn.execute(
            "INSERT OR IGNORE INTO clean_records VALUES "
            "(:begin,:end,:duration,:area,:clean_type,:start_type,:finish_reason,:complete,:wash_count,:dust_collected)",
            rec,
        )
        self.conn.commit()

    def records_since(self, ts: int) -> list[sqlite3.Row]:
        return list(self.conn.execute("SELECT * FROM clean_records WHERE begin >= ? ORDER BY begin", (ts,)))

    def recent_records(self, limit: int = 30) -> list[sqlite3.Row]:
        return list(self.conn.execute("SELECT * FROM clean_records ORDER BY begin DESC LIMIT ?", (limit,)))

    def first_record_ts(self) -> int | None:
        row = self.conn.execute("SELECT MIN(begin) FROM clean_records").fetchone()
        return row[0] if row else None

    # --- per-room history ----------------------------------------------
    def add_room_cleans(self, ts: int, segment_ids: list[int], source: str) -> None:
        self.conn.executemany(
            "INSERT OR IGNORE INTO room_cleans VALUES (?,?,?)", [(ts, s, source) for s in segment_ids]
        )
        self.conn.commit()

    def last_clean_per_room(self) -> dict[int, int]:
        rows = self.conn.execute("SELECT segment_id, MAX(ts) FROM room_cleans GROUP BY segment_id")
        return {r[0]: r[1] for r in rows}

    def room_clean_counts(self, since: int) -> dict[int, int]:
        rows = self.conn.execute(
            "SELECT segment_id, COUNT(*) FROM room_cleans WHERE ts >= ? GROUP BY segment_id", (since,)
        )
        return {r[0]: r[1] for r in rows}

    # --- consumables ---------------------------------------------------
    def snapshot_consumables(self, json_text: str) -> None:
        self.conn.execute("INSERT OR REPLACE INTO consumable_snapshots VALUES (?,?)", (int(time.time()), json_text))
        self.conn.commit()


    def log_maintenance(self, part: str, empty_count: int | None = None) -> None:
        with self.conn:
            self.conn.execute(
                "INSERT INTO maintenance_events (part, ts, empty_count) VALUES (?, ?, ?)",
                (part, int(time.time()), empty_count),
            )

    def maintenance_history(self) -> list[dict]:
        return [dict(row) for row in self.conn.execute(
            "SELECT part, ts FROM maintenance_events ORDER BY id DESC LIMIT 12"
        )]

    def empties_since_bag_change(self, current: int | None) -> int | None:
        row = self.conn.execute(
            "SELECT empty_count FROM maintenance_events WHERE part = 'dust_bag' ORDER BY id DESC LIMIT 1"
        ).fetchone()
        if not row or row[0] is None or current is None or current < row[0]:
            return None
        return current - row[0]

    def suggest_after(self) -> int:
        row = self.conn.execute("SELECT value FROM home_preferences WHERE name='suggest_after'").fetchone()
        return row[0] if row else 0

    def set_suggest_after(self, ts: int) -> None:
        with self.conn:
            self.conn.execute("INSERT OR REPLACE INTO home_preferences VALUES ('suggest_after', ?)", (ts,))

    def routines(self) -> list[dict]:
        return [{"id": row["id"], "revision": row["revision"], **json.loads(row["settings"])}
                for row in self.conn.execute("SELECT * FROM routines ORDER BY id")]

    def create_routine(self, settings: dict) -> int:
        with self.conn:
            row = self.conn.execute("INSERT INTO routines (settings) VALUES (?)", (json.dumps(settings),))
            return row.lastrowid

    def update_routine(self, routine_id: int, revision: int, settings: dict) -> bool:
        with self.conn:
            row = self.conn.execute(
                "UPDATE routines SET settings=?, revision=revision+1 WHERE id=? AND revision=?",
                (json.dumps(settings), routine_id, revision),
            )
            return row.rowcount == 1

    def delete_routine(self, routine_id: int, revision: int) -> bool:
        with self.conn:
            return self.conn.execute("DELETE FROM routines WHERE id=? AND revision=?", (routine_id, revision)).rowcount == 1

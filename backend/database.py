"""A small, thread-safe store: the questions with their answers, and the results of link checks."""

import json
import sqlite3
import threading
from datetime import UTC, datetime
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
    id INTEGER PRIMARY KEY, question TEXT NOT NULL, state TEXT NOT NULL, stage TEXT NOT NULL,
    data TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS checks (entry_id TEXT PRIMARY KEY, data TEXT NOT NULL);
"""


def now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


class Database:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._db = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self._db.row_factory = sqlite3.Row
        self._db.executescript(SCHEMA)
        # A question that was running when the program stopped can never finish.
        self._db.execute("UPDATE runs SET state = 'failed', stage = 'Patchbay was stopped before this answer was ready.' WHERE state = 'running'")

    def close(self) -> None:
        with self._lock:
            self._db.close()

    def add_run(self, question: str) -> int:
        with self._lock:
            sql = "INSERT INTO runs (question, state, stage, data, created_at) VALUES (?, 'running', 'Choosing APIs', '{}', ?)"
            return int(self._db.execute(sql, (question, now())).lastrowid or 0)

    def save_run(self, run_id: int, state: str, stage: str, data: dict) -> None:
        with self._lock:
            self._db.execute("UPDATE runs SET state = ?, stage = ?, data = ? WHERE id = ?", (state, stage, json.dumps(data, ensure_ascii=False), run_id))

    def run(self, run_id: int) -> dict | None:
        with self._lock:
            row = self._db.execute("SELECT * FROM runs WHERE id = ?", (run_id,)).fetchone()
        if not row:
            return None
        return {"calls": [], "answer": None, "model": ""} | json.loads(row["data"]) | {k: row[k] for k in ("id", "question", "state", "stage", "created_at")}

    def runs(self) -> list[dict]:
        with self._lock:
            rows = self._db.execute("SELECT id, question, state, created_at FROM runs ORDER BY id DESC LIMIT 100").fetchall()
        return [dict(row) for row in rows]

    def delete_run(self, run_id: int) -> None:
        with self._lock:
            self._db.execute("DELETE FROM runs WHERE id = ? AND state != 'running'", (run_id,))

    def save_check(self, entry_id: str, data: dict) -> None:
        with self._lock:
            self._db.execute("INSERT OR REPLACE INTO checks VALUES (?, ?)", (entry_id, json.dumps(data)))

    def checks(self) -> dict[str, dict]:
        with self._lock:
            return {row["entry_id"]: json.loads(row["data"]) for row in self._db.execute("SELECT * FROM checks")}

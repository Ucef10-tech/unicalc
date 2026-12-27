"""Persistent history backed by SQLite (stdlib only, no server needed)."""

from __future__ import annotations

import sqlite3
import time
from dataclasses import dataclass
from pathlib import Path

from .session import history_path


@dataclass
class HistoryEntry:
    id: int
    ts: float
    source: str
    mode: str
    result: str


class HistoryStore:
    """Append-only history with substring search. Thread-safe enough for a TUI."""

    def __init__(self, path: Path | None = None) -> None:
        self.path = path or history_path()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(self.path), check_same_thread=False)
        self._conn.execute(
            "CREATE TABLE IF NOT EXISTS history ("
            " id INTEGER PRIMARY KEY AUTOINCREMENT,"
            " ts REAL NOT NULL,"
            " source TEXT NOT NULL,"
            " mode TEXT NOT NULL,"
            " result TEXT NOT NULL)"
        )
        self._conn.commit()

    def add(self, source: str, mode: str, result: str) -> None:
        self._conn.execute(
            "INSERT INTO history (ts, source, mode, result) VALUES (?, ?, ?, ?)",
            (time.time(), source, mode, result[:4000]),
        )
        self._conn.commit()

    def recent(self, limit: int = 50) -> list[HistoryEntry]:
        cur = self._conn.execute(
            "SELECT id, ts, source, mode, result FROM history ORDER BY id DESC LIMIT ?",
            (limit,),
        )
        return [HistoryEntry(*row) for row in cur.fetchall()]

    def search(self, query: str, limit: int = 50) -> list[HistoryEntry]:
        cur = self._conn.execute(
            "SELECT id, ts, source, mode, result FROM history "
            "WHERE source LIKE ? ORDER BY id DESC LIMIT ?",
            (f"%{query}%", limit),
        )
        return [HistoryEntry(*row) for row in cur.fetchall()]

    def clear(self) -> None:
        self._conn.execute("DELETE FROM history")
        self._conn.commit()

    def close(self) -> None:
        self._conn.close()

"""SQLite local: configurações e projetos recentes. O conteúdo dos projetos fica em JSON próprio."""
from __future__ import annotations

import os
import sqlite3
import threading
from pathlib import Path
from typing import Optional

SCHEMA_VERSION = 1


def app_home() -> Path:
    """Pasta de dados do app (configurável por FRAMEPILOT_HOME, útil em testes)."""
    env = os.environ.get("FRAMEPILOT_HOME")
    if env:
        return Path(env)
    base = os.environ.get("APPDATA") or str(Path.home())
    return Path(base) / "FramePilotAI"


class Database:
    def __init__(self, path: Optional[Path] = None) -> None:
        self.path = Path(path) if path else app_home() / "framepilot.db"
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(str(self.path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._migrate()

    def _migrate(self) -> None:
        with self._lock, self._conn:
            self._conn.execute("CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT)")
            self._conn.execute("CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
            self._conn.execute(
                """CREATE TABLE IF NOT EXISTS recent_projects (
                       path TEXT PRIMARY KEY,
                       name TEXT NOT NULL,
                       last_opened TEXT NOT NULL,
                       modified TEXT NOT NULL DEFAULT '',
                       duration REAL NOT NULL DEFAULT 0,
                       media_count INTEGER NOT NULL DEFAULT 0,
                       status TEXT NOT NULL DEFAULT '',
                       demo INTEGER NOT NULL DEFAULT 0
                   )"""
            )
            self._conn.execute(
                "INSERT OR IGNORE INTO meta(key, value) VALUES('schema_version', ?)", (str(SCHEMA_VERSION),)
            )

    def execute(self, sql: str, params: tuple = ()) -> sqlite3.Cursor:
        with self._lock, self._conn:
            return self._conn.execute(sql, params)

    def query(self, sql: str, params: tuple = ()) -> list:
        with self._lock:
            return list(self._conn.execute(sql, params).fetchall())

    def close(self) -> None:
        with self._lock:
            self._conn.close()

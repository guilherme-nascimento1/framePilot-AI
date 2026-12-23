"""Repositórios sobre o SQLite."""
from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from .database import Database


def default_projects_dir() -> str:
    return str(Path.home() / "Documents" / "FramePilot AI" / "Projetos")


class SettingsRepository:
    DEFAULTS: dict = {
        "theme": "dark",
        "language": "pt-BR",
        "projects_dir": "",           # vazio = padrão
        "ffmpeg_path": "",            # vazio = detectar
        "autosave_seconds": 60,
        "ai_engine": "rules",
        "whisper_model": "medium",
        "whisper_device": "auto",
        "whisper_models_dir": "",     # vazio = detectar (modelos_whisper ou pasta própria)
        "export_resolution": "1920x1080",
        "export_fps": 30,
        "export_format": "mp4",
        "capcut_drafts_dir": "",
        "davinci_path": "",
        "premiere_path": "",
    }

    def __init__(self, db: Database) -> None:
        self.db = db

    def get(self, key: str, default: Any = None) -> Any:
        rows = self.db.query("SELECT value FROM settings WHERE key = ?", (key,))
        if rows:
            try:
                return json.loads(rows[0]["value"])
            except (ValueError, TypeError):
                pass
        if default is not None:
            return default
        return self.DEFAULTS.get(key)

    def set(self, key: str, value: Any) -> None:
        self.db.execute(
            "INSERT INTO settings(key, value) VALUES(?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, json.dumps(value, ensure_ascii=False)),
        )

    def all(self) -> dict:
        data = dict(self.DEFAULTS)
        for row in self.db.query("SELECT key, value FROM settings"):
            try:
                data[row["key"]] = json.loads(row["value"])
            except ValueError:
                pass
        return data

    def projects_dir(self) -> str:
        return self.get("projects_dir") or default_projects_dir()


@dataclass
class RecentProject:
    path: str
    name: str
    last_opened: str
    modified: str
    duration: float
    media_count: int
    status: str
    demo: bool

    @property
    def exists(self) -> bool:
        return Path(self.path).is_file()


class RecentProjectsRepository:
    def __init__(self, db: Database) -> None:
        self.db = db

    def upsert(self, path: str, name: str, modified: str, duration: float, media_count: int,
               status: str, demo: bool = False) -> None:
        now = datetime.now().isoformat(timespec="seconds")
        self.db.execute(
            """INSERT INTO recent_projects(path, name, last_opened, modified, duration, media_count, status, demo)
               VALUES(?,?,?,?,?,?,?,?)
               ON CONFLICT(path) DO UPDATE SET name=excluded.name, last_opened=excluded.last_opened,
                   modified=excluded.modified, duration=excluded.duration,
                   media_count=excluded.media_count, status=excluded.status, demo=excluded.demo""",
            (str(path), name, now, modified, float(duration), int(media_count), status, 1 if demo else 0),
        )

    def list(self, limit: int = 50) -> list:
        rows = self.db.query("SELECT * FROM recent_projects ORDER BY last_opened DESC LIMIT ?", (limit,))
        return [
            RecentProject(r["path"], r["name"], r["last_opened"], r["modified"], r["duration"],
                          r["media_count"], r["status"], bool(r["demo"]))
            for r in rows
        ]

    def remove(self, path: str) -> None:
        self.db.execute("DELETE FROM recent_projects WHERE path = ?", (str(path),))

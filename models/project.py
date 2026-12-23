"""Projeto: metadados, biblioteca de mídias (referências), timeline e histórico de prompts."""
from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional

from .media import MediaAsset
from .timeline import Timeline

FORMAT_VERSION = 1


def now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


@dataclass
class PromptEntry:
    text: str
    created: str = field(default_factory=now_iso)
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:10])

    @property
    def title(self) -> str:
        for line in self.text.splitlines():
            if line.strip():
                return line.strip()[:70]
        return "(vazio)"

    def to_dict(self) -> dict:
        return {"id": self.id, "created": self.created, "text": self.text}

    @classmethod
    def from_dict(cls, d: dict) -> "PromptEntry":
        return cls(text=d.get("text", ""), created=d.get("created", now_iso()), id=d.get("id") or uuid.uuid4().hex[:10])


@dataclass
class Project:
    name: str
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])
    created: str = field(default_factory=now_iso)
    modified: str = field(default_factory=now_iso)
    assets: list = field(default_factory=list)
    timeline: Timeline = field(default_factory=Timeline)
    prompts: list = field(default_factory=list)
    media_dirs: list = field(default_factory=list)
    current_prompt: str = ""
    notes: str = ""
    demo: bool = False
    file_path: Optional[str] = None   # runtime: caminho do project.json (não serializado)

    # ---- derivados ------------------------------------------------------
    @property
    def duration(self) -> float:
        return self.timeline.duration

    @property
    def media_count(self) -> int:
        return len(self.assets)

    @property
    def status(self) -> str:
        if self.demo:
            return "Demonstração"
        if self.timeline.clip_count:
            return "Em edição"
        if self.assets:
            return "Mídias importadas"
        return "Rascunho"

    def asset_by_id(self, asset_id: Optional[str]) -> Optional[MediaAsset]:
        if not asset_id:
            return None
        for a in self.assets:
            if a.id == asset_id:
                return a
        return None

    # ---- serialização ---------------------------------------------------
    def to_dict(self) -> dict:
        return {
            "format_version": FORMAT_VERSION,
            "app": "FramePilot AI",
            "id": self.id,
            "name": self.name,
            "created": self.created,
            "modified": self.modified,
            "demo": self.demo,
            "notes": self.notes,
            "media_dirs": list(self.media_dirs),
            "assets": [a.to_dict() for a in self.assets],
            "timeline": self.timeline.to_dict(),
            "current_prompt": self.current_prompt,
            "prompts": [p.to_dict() for p in self.prompts],
        }

    @classmethod
    def from_dict(cls, d: dict) -> "Project":
        return cls(
            id=d.get("id") or uuid.uuid4().hex[:12],
            name=d.get("name", "Sem nome"),
            created=d.get("created", now_iso()),
            modified=d.get("modified", now_iso()),
            demo=bool(d.get("demo", False)),
            notes=d.get("notes", ""),
            media_dirs=list(d.get("media_dirs", [])),
            assets=[MediaAsset.from_dict(a) for a in d.get("assets", [])],
            timeline=Timeline.from_dict(d.get("timeline")),
            current_prompt=d.get("current_prompt", ""),
            prompts=[PromptEntry.from_dict(p) for p in d.get("prompts", [])],
        )

"""Clipe da timeline. Estrutura de dados pura, sem dependência de interface."""
from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from typing import Optional

MIN_CLIP_DURATION = 0.1

# Tipos de clipe
KIND_VIDEO = "video"
KIND_IMAGE = "image"
KIND_MAP = "map"
KIND_TEXT = "text"
KIND_NARRATION = "narration"
KIND_MUSIC = "music"
KIND_SFX = "sfx"

KIND_LABELS = {
    KIND_VIDEO: "Vídeo",
    KIND_IMAGE: "Imagem",
    KIND_MAP: "Mapa",
    KIND_TEXT: "Texto",
    KIND_NARRATION: "Narração",
    KIND_MUSIC: "Música",
    KIND_SFX: "Efeito sonoro",
}

KIND_COLORS = {
    KIND_VIDEO: "#6D8DFF",
    KIND_IMAGE: "#8E6DFF",
    KIND_MAP: "#2FB6C9",
    KIND_TEXT: "#E0A33A",
    KIND_NARRATION: "#3DBB83",
    KIND_MUSIC: "#D96BA8",
    KIND_SFX: "#D98A4B",
}


@dataclass
class Clip:
    name: str
    kind: str
    start: float
    duration: float
    track_id: str = ""
    source: str = ""          # nome/caminho do arquivo de origem (vazio para texto)
    asset_id: Optional[str] = None
    color: str = ""
    id: str = ""
    meta: dict = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not self.id:
            self.id = uuid.uuid4().hex[:12]
        if not self.color:
            self.color = KIND_COLORS.get(self.kind, "#8A90A0")
        self.start = max(0.0, float(self.start))
        self.duration = max(MIN_CLIP_DURATION, float(self.duration))

    @property
    def end(self) -> float:
        return self.start + self.duration

    def contains(self, t: float) -> bool:
        return self.start <= t < self.end

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "name": self.name,
            "kind": self.kind,
            "start": round(self.start, 4),
            "duration": round(self.duration, 4),
            "track_id": self.track_id,
            "source": self.source,
            "asset_id": self.asset_id,
            "color": self.color,
            "meta": self.meta,
        }

    @classmethod
    def from_dict(cls, d: dict) -> "Clip":
        return cls(
            id=d.get("id", ""),
            name=d.get("name", ""),
            kind=d.get("kind", KIND_VIDEO),
            start=d.get("start", 0.0),
            duration=d.get("duration", 1.0),
            track_id=d.get("track_id", ""),
            source=d.get("source", ""),
            asset_id=d.get("asset_id"),
            color=d.get("color", ""),
            meta=dict(d.get("meta") or {}),
        )

"""Modelo de mídia: referências a arquivos originais (nunca cópias)."""
from __future__ import annotations

import uuid
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Optional


class MediaCategory(str, Enum):
    NARRATION = "narration"
    PHOTO = "photo"
    VIDEO = "video"
    MAP = "map"
    MUSIC = "music"
    SFX = "sfx"
    OTHER = "other"


CATEGORY_LABELS = {
    MediaCategory.NARRATION: "Narrações",
    MediaCategory.PHOTO: "Fotos",
    MediaCategory.VIDEO: "Vídeos",
    MediaCategory.MAP: "Mapas",
    MediaCategory.MUSIC: "Músicas",
    MediaCategory.SFX: "Efeitos sonoros",
    MediaCategory.OTHER: "Outros",
}

CATEGORY_SINGULAR = {
    MediaCategory.NARRATION: "Narração",
    MediaCategory.PHOTO: "Foto",
    MediaCategory.VIDEO: "Vídeo",
    MediaCategory.MAP: "Mapa",
    MediaCategory.MUSIC: "Música",
    MediaCategory.SFX: "Efeito sonoro",
    MediaCategory.OTHER: "Outro",
}

IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".gif", ".tif", ".tiff"}
VIDEO_EXTS = {".mp4", ".mov", ".mkv", ".avi", ".webm", ".m4v", ".wmv"}
AUDIO_EXTS = {".mp3", ".wav", ".m4a", ".aac", ".flac", ".ogg", ".opus", ".wma"}
OTHER_EXTS = {".txt", ".md", ".srt", ".vtt", ".yaml", ".yml", ".pdf", ".docx"}


def media_kind_for_ext(ext: str) -> str:
    """'image' | 'video' | 'audio' | 'other'."""
    ext = ext.lower()
    if ext in IMAGE_EXTS:
        return "image"
    if ext in VIDEO_EXTS:
        return "video"
    if ext in AUDIO_EXTS:
        return "audio"
    return "other"


@dataclass
class MediaAsset:
    """Referência a um arquivo. `path` None = placeholder de demonstração."""

    name: str
    path: Optional[str]
    category: MediaCategory
    id: str = ""
    size: Optional[int] = None
    duration: Optional[float] = None
    width: Optional[int] = None
    height: Optional[int] = None
    fmt: str = ""
    demo: bool = False
    analyzed: bool = False
    missing: bool = False  # recalculado ao abrir/verificar; não é a fonte da verdade

    def __post_init__(self) -> None:
        if not self.id:
            self.id = uuid.uuid4().hex[:12]
        if isinstance(self.category, str):
            self.category = MediaCategory(self.category)

    @property
    def kind(self) -> str:
        return media_kind_for_ext(Path(self.name).suffix)

    @property
    def stem(self) -> str:
        return Path(self.name).stem

    @property
    def resolution(self) -> str:
        return f"{self.width}×{self.height}" if self.width and self.height else ""

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "name": self.name,
            "path": self.path,
            "category": self.category.value,
            "size": self.size,
            "duration": self.duration,
            "width": self.width,
            "height": self.height,
            "fmt": self.fmt,
            "demo": self.demo,
            "analyzed": self.analyzed,
        }

    @classmethod
    def from_dict(cls, d: dict) -> "MediaAsset":
        return cls(
            id=d.get("id", ""),
            name=d["name"],
            path=d.get("path"),
            category=MediaCategory(d.get("category", "other")),
            size=d.get("size"),
            duration=d.get("duration"),
            width=d.get("width"),
            height=d.get("height"),
            fmt=d.get("fmt", ""),
            demo=bool(d.get("demo", False)),
            analyzed=bool(d.get("analyzed", False)),
        )


def format_duration(seconds: Optional[float]) -> str:
    if seconds is None:
        return "—"
    seconds = max(0.0, float(seconds))
    m, s = divmod(int(round(seconds)), 60)
    h, m = divmod(m, 60)
    return f"{h:d}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"


def format_size(n: Optional[int]) -> str:
    if n is None:
        return "—"
    size = float(n)
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024 or unit == "GB":
            return f"{size:.0f} {unit}" if unit == "B" else f"{size:.1f} {unit}"
        size /= 1024
    return f"{n} B"

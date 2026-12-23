"""Trilha da timeline."""
from __future__ import annotations

from dataclasses import dataclass, field

from .clip import (
    Clip,
    KIND_IMAGE,
    KIND_MAP,
    KIND_MUSIC,
    KIND_NARRATION,
    KIND_SFX,
    KIND_TEXT,
    KIND_VIDEO,
)


@dataclass
class Track:
    id: str                 # "V1", "A2"...
    label: str              # "Vídeos"
    group: str              # "video" | "text" | "audio"
    accepts: frozenset
    clips: list = field(default_factory=list)

    def accepts_kind(self, kind: str) -> bool:
        return kind in self.accepts

    def sorted_clips(self) -> list:
        return sorted(self.clips, key=lambda c: (c.start, c.id))

    def overlapping_ids(self) -> set:
        """IDs dos clipes que se sobrepõem a outro clipe da mesma trilha."""
        result: set = set()
        ordered = self.sorted_clips()
        for i, a in enumerate(ordered):
            for b in ordered[i + 1:]:
                if b.start >= a.end - 1e-9:
                    break
                result.add(a.id)
                result.add(b.id)
        return result

    def to_dict(self) -> dict:
        return {"id": self.id, "clips": [c.to_dict() for c in self.sorted_clips()]}


def default_tracks() -> list:
    visual = frozenset({KIND_VIDEO, KIND_IMAGE, KIND_MAP})
    audio = frozenset({KIND_NARRATION, KIND_MUSIC, KIND_SFX})
    return [
        Track("V1", "Vídeos", "video", visual),
        Track("V2", "Imagens e mapas", "video", visual),
        Track("V3", "Textos e gráficos", "text", frozenset({KIND_TEXT})),
        Track("A1", "Narração", "audio", audio),
        Track("A2", "Música", "audio", audio),
        Track("A3", "Efeitos sonoros", "audio", audio),
    ]

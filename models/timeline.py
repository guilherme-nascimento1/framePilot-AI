"""Timeline multipista. Fonte da verdade dos tempos; a interface só desenha e edita via estes métodos."""
from __future__ import annotations

from typing import Iterator, Optional, Tuple

from .clip import Clip, MIN_CLIP_DURATION
from .track import Track, default_tracks


class TimelineError(ValueError):
    pass


class Timeline:
    def __init__(self, tracks: Optional[list] = None) -> None:
        self.tracks: list = tracks if tracks is not None else default_tracks()

    # ---- consulta -------------------------------------------------------
    def track(self, track_id: str) -> Track:
        for t in self.tracks:
            if t.id == track_id:
                return t
        raise TimelineError(f"Trilha inexistente: {track_id}")

    def track_index(self, track_id: str) -> int:
        for i, t in enumerate(self.tracks):
            if t.id == track_id:
                return i
        raise TimelineError(f"Trilha inexistente: {track_id}")

    def clips(self) -> Iterator[Clip]:
        for t in self.tracks:
            yield from t.clips

    def find(self, clip_id: str) -> Optional[Tuple[Track, Clip]]:
        for t in self.tracks:
            for c in t.clips:
                if c.id == clip_id:
                    return t, c
        return None

    def get(self, clip_id: str) -> Clip:
        found = self.find(clip_id)
        if not found:
            raise TimelineError(f"Clipe inexistente: {clip_id}")
        return found[1]

    @property
    def duration(self) -> float:
        return max((c.end for c in self.clips()), default=0.0)

    @property
    def clip_count(self) -> int:
        return sum(len(t.clips) for t in self.tracks)

    def clips_at(self, t: float) -> list:
        """[(track, clip)] ativos no instante t, na ordem das trilhas."""
        out = []
        for tr in self.tracks:
            for c in tr.sorted_clips():
                if c.contains(t):
                    out.append((tr, c))
        return out

    # ---- edição ---------------------------------------------------------
    def add_clip(self, track_id: str, clip: Clip) -> Clip:
        tr = self.track(track_id)
        if not tr.accepts_kind(clip.kind):
            raise TimelineError(f"A trilha {tr.id} ({tr.label}) não aceita clipes do tipo '{clip.kind}'.")
        clip.track_id = tr.id
        clip.start = max(0.0, clip.start)
        clip.duration = max(MIN_CLIP_DURATION, clip.duration)
        tr.clips.append(clip)
        return clip

    def remove_clip(self, clip_id: str) -> bool:
        found = self.find(clip_id)
        if not found:
            return False
        found[0].clips.remove(found[1])
        return True

    def remove_clips(self, clip_ids) -> int:
        return sum(1 for cid in list(clip_ids) if self.remove_clip(cid))

    def move_clip(self, clip_id: str, start: float, track_id: Optional[str] = None) -> Clip:
        tr, clip = self._require(clip_id)
        if track_id and track_id != tr.id:
            dest = self.track(track_id)
            if not dest.accepts_kind(clip.kind):
                raise TimelineError(f"A trilha {dest.id} não aceita clipes do tipo '{clip.kind}'.")
            tr.clips.remove(clip)
            dest.clips.append(clip)
            clip.track_id = dest.id
        clip.start = max(0.0, start)
        return clip

    def resize_clip(self, clip_id: str, start: Optional[float] = None,
                    duration: Optional[float] = None) -> Clip:
        """Altera início e/ou duração mantendo a borda direita quando só `start` muda."""
        _, clip = self._require(clip_id)
        end = clip.end
        if start is not None:
            new_start = max(0.0, min(start, end - MIN_CLIP_DURATION))
            if duration is None:
                clip.start = new_start
                clip.duration = end - new_start
            else:
                clip.start = new_start
        if duration is not None:
            clip.duration = max(MIN_CLIP_DURATION, duration)
        return clip

    def split_clip(self, clip_id: str, t: float) -> Tuple[Clip, Clip]:
        tr, clip = self._require(clip_id)
        if not (clip.start + MIN_CLIP_DURATION <= t <= clip.end - MIN_CLIP_DURATION):
            raise TimelineError("O ponto de corte precisa estar dentro do clipe (com margem mínima de 0,1 s).")
        right = Clip(
            name=clip.name, kind=clip.kind, start=t, duration=clip.end - t,
            track_id=tr.id, source=clip.source, asset_id=clip.asset_id,
            color=clip.color, meta=dict(clip.meta),
        )
        right.meta["source_offset"] = float(clip.meta.get("source_offset", 0.0)) + (t - clip.start)
        clip.duration = t - clip.start
        tr.clips.append(right)
        return clip, right

    def clear(self) -> None:
        for t in self.tracks:
            t.clips.clear()

    def _require(self, clip_id: str) -> Tuple[Track, Clip]:
        found = self.find(clip_id)
        if not found:
            raise TimelineError(f"Clipe inexistente: {clip_id}")
        return found

    # ---- serialização ---------------------------------------------------
    def to_dict(self) -> dict:
        return {"tracks": [t.to_dict() for t in self.tracks]}

    @classmethod
    def from_dict(cls, d: Optional[dict]) -> "Timeline":
        tl = cls()
        if not d:
            return tl
        for td in d.get("tracks", []):
            try:
                tr = tl.track(td.get("id", ""))
            except TimelineError:
                continue  # trilha desconhecida (arquivo de versão futura): ignorada
            for cd in td.get("clips", []):
                clip = Clip.from_dict(cd)
                clip.track_id = tr.id
                tr.clips.append(clip)
        return tl

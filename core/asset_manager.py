"""Importação e organização da biblioteca. Nunca copia nem altera os arquivos originais."""
from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable, Optional

from models.media import (
    AUDIO_EXTS,
    IMAGE_EXTS,
    OTHER_EXTS,
    VIDEO_EXTS,
    MediaAsset,
    MediaCategory,
    media_kind_for_ext,
)
from models.project import Project

_MUSIC_HINTS = ("music", "musica", "música", "trilha", "bgm", "soundtrack", "tema")
_SFX_HINTS = ("som_", "sfx", "efeito", "whoosh", "fx_", "_fx", "efx", "impacto", "click", "alarme", "pop")
_NARRATION_HINTS = ("narr", "audio", "áudio", "voz", "voice", "locu", "vo_")
_MAP_HINTS = ("mapa", "map_", "_map", "maps")


@dataclass
class ImportReport:
    added: list = field(default_factory=list)
    duplicates: int = 0
    ignored: int = 0

    @property
    def summary(self) -> str:
        parts = [f"{len(self.added)} arquivo(s) adicionado(s)"]
        if self.duplicates:
            parts.append(f"{self.duplicates} já estavam na biblioteca")
        if self.ignored:
            parts.append(f"{self.ignored} ignorado(s) (formato não suportado)")
        return ", ".join(parts)


def classify(path: Path) -> Optional[MediaCategory]:
    """Categoria sugerida pelo tipo e pelo nome do arquivo; None = formato não suportado."""
    ext = path.suffix.lower()
    name = path.stem.lower()
    kind = media_kind_for_ext(ext)
    if ext not in IMAGE_EXTS | VIDEO_EXTS | AUDIO_EXTS | OTHER_EXTS:
        return None
    if kind == "image":
        return MediaCategory.MAP if any(h in name for h in _MAP_HINTS) else MediaCategory.PHOTO
    if kind == "video":
        return MediaCategory.MAP if any(h in name for h in _MAP_HINTS) else MediaCategory.VIDEO
    if kind == "audio":
        if any(h in name for h in _MUSIC_HINTS):
            return MediaCategory.MUSIC
        if any(h in name for h in _SFX_HINTS):
            return MediaCategory.SFX
        if any(h in name for h in _NARRATION_HINTS) or re.fullmatch(r"[a-z]?\d+(?:[_\- ].*)?", name):
            return MediaCategory.NARRATION
        return MediaCategory.NARRATION
    return MediaCategory.OTHER


def _norm(path: str) -> str:
    return os.path.normcase(os.path.abspath(path))


class AssetManager:
    def scan_folder(self, folder: str, recursive: bool = True) -> list:
        root = Path(folder)
        if not root.is_dir():
            return []
        it: Iterable = root.rglob("*") if recursive else root.glob("*")
        return sorted((p for p in it if p.is_file()), key=lambda p: str(p).lower())

    def import_paths(self, project: Project, paths: Iterable) -> ImportReport:
        report = ImportReport()
        known = {_norm(a.path) for a in project.assets if a.path}
        for raw in paths:
            p = Path(raw)
            if not p.is_file():
                report.ignored += 1
                continue
            cat = classify(p)
            if cat is None:
                report.ignored += 1
                continue
            key = _norm(str(p))
            if key in known:
                report.duplicates += 1
                continue
            known.add(key)
            asset = MediaAsset(name=p.name, path=str(p.resolve()), category=cat)
            project.assets.append(asset)
            report.added.append(asset)
        return report

    def import_folder(self, project: Project, folder: str, recursive: bool = True) -> ImportReport:
        if not Path(folder).is_dir():
            return ImportReport()
        folder_abs = str(Path(folder).resolve())
        if folder_abs not in project.media_dirs:
            project.media_dirs.append(folder_abs)
        return self.import_paths(project, self.scan_folder(folder, recursive))

    def remove(self, project: Project, asset_ids: Iterable) -> int:
        """Remove só a referência da biblioteca; o arquivo no disco não é tocado."""
        ids = set(asset_ids)
        before = len(project.assets)
        project.assets = [a for a in project.assets if a.id not in ids]
        return before - len(project.assets)

    def set_category(self, asset: MediaAsset, category: MediaCategory) -> None:
        asset.category = category

    def refresh_missing(self, project: Project) -> list:
        """Atualiza `missing` de cada asset e devolve a lista dos ausentes."""
        missing = []
        for a in project.assets:
            a.missing = bool(a.path) and not Path(a.path).is_file() and not a.demo
            if a.missing:
                missing.append(a)
        return missing

    def relink(self, project: Project, search_dir: str) -> int:
        """Procura arquivos ausentes pelo nome dentro de uma pasta e atualiza os caminhos."""
        index: dict = {}
        for p in self.scan_folder(search_dir):
            index.setdefault(p.name.lower(), p)
        fixed = 0
        for a in self.refresh_missing(project):
            hit = index.get(a.name.lower())
            if hit:
                a.path = str(hit.resolve())
                a.missing = False
                fixed += 1
        return fixed

    @staticmethod
    def search(assets: Iterable, text: str = "", category: Optional[MediaCategory] = None) -> list:
        text = text.strip().lower()
        out = []
        for a in assets:
            if category is not None and a.category != category:
                continue
            if text and text not in a.name.lower():
                continue
            out.append(a)
        return out

    @staticmethod
    def counts(assets: Iterable) -> dict:
        result = {c: 0 for c in MediaCategory}
        for a in assets:
            result[a.category] += 1
        return result

    @staticmethod
    def find_by_name(assets: Iterable, name: str) -> Optional[MediaAsset]:
        """Nome exato (ignora maiúsculas) → nome sem extensão → único prefixo."""
        n = name.strip().lower()
        if not n:
            return None
        items = list(assets)
        for a in items:
            if a.name.lower() == n:
                return a
        stem = Path(n).stem if Path(n).suffix.lower() in IMAGE_EXTS | VIDEO_EXTS | AUDIO_EXTS else n
        by_stem = [a for a in items if a.stem.lower() == stem]
        if by_stem:
            return by_stem[0]
        prefix = [a for a in items if a.stem.lower().startswith(stem)]
        return prefix[0] if len(prefix) == 1 else None

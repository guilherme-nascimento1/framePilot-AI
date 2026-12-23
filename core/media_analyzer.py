"""Leitura de metadados de mídia (tamanho, duração, resolução, formato)."""
from __future__ import annotations

from pathlib import Path

from integrations.ffmpeg import FFmpegTool
from models.media import MediaAsset


class MediaAnalyzer:
    def __init__(self, ffmpeg: FFmpegTool) -> None:
        self.ffmpeg = ffmpeg

    def analyze(self, asset: MediaAsset) -> dict:
        """Lê o arquivo e devolve os campos descobertos. Não altera o asset (seguro para threads)."""
        result: dict = {"analyzed": True}
        if asset.demo or not asset.path:
            return {}
        p = Path(asset.path)
        if not p.is_file():
            return {"missing": True}
        try:
            result["size"] = p.stat().st_size
        except OSError:
            return {"missing": True}
        result["fmt"] = p.suffix.lstrip(".").upper()
        kind = asset.kind
        if kind == "image":
            self._analyze_image(p, result)
        elif kind in ("video", "audio"):
            info = self.ffmpeg.probe(str(p))
            if info:
                result["duration"] = info.duration
                if info.width and info.height:
                    result["width"], result["height"] = info.width, info.height
        return result

    def _analyze_image(self, path: Path, result: dict) -> None:
        try:
            from PIL import Image

            with Image.open(path) as im:
                result["width"], result["height"] = im.size
        except Exception:
            info = self.ffmpeg.probe(str(path))
            if info and info.width:
                result["width"], result["height"] = info.width, info.height

    @staticmethod
    def apply(asset: MediaAsset, data: dict) -> None:
        for key in ("size", "duration", "width", "height", "fmt", "analyzed", "missing"):
            if key in data:
                setattr(asset, key, data[key])

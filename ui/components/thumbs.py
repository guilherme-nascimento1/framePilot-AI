"""Miniaturas: geradas em segundo plano (Pillow para imagens, FFmpeg para vídeo) com cache em disco."""
from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Optional

from PySide6.QtCore import QObject, QPointF, QRect, QRectF, QRunnable, Qt, QThreadPool, Signal
from PySide6.QtGui import QBrush, QColor, QFont, QImage, QLinearGradient, QPainter, QPen, QPixmap

from app import icons, theme
from models.media import CATEGORY_SINGULAR, MediaAsset, MediaCategory

THUMB_W, THUMB_H = 176, 100

CATEGORY_COLORS = {
    MediaCategory.NARRATION: "#3DBB83",
    MediaCategory.PHOTO: "#8E6DFF",
    MediaCategory.VIDEO: "#6D8DFF",
    MediaCategory.MAP: "#2FB6C9",
    MediaCategory.MUSIC: "#D96BA8",
    MediaCategory.SFX: "#D98A4B",
    MediaCategory.OTHER: "#8A90A0",
}
CATEGORY_ICONS = {
    MediaCategory.NARRATION: "mic",
    MediaCategory.PHOTO: "image",
    MediaCategory.VIDEO: "video",
    MediaCategory.MAP: "map",
    MediaCategory.MUSIC: "music",
    MediaCategory.SFX: "volume",
    MediaCategory.OTHER: "file-text",
}


def placeholder(category: MediaCategory, name: str = "", w: int = THUMB_W, h: int = THUMB_H,
                missing: bool = False, demo: bool = False) -> QPixmap:
    """Miniatura desenhada (usada para áudio, demonstração, arquivos ausentes e enquanto carrega)."""
    pm = QPixmap(w, h)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    base = QColor(CATEGORY_COLORS.get(category, "#8A90A0"))
    g = QLinearGradient(0, 0, w, h)
    g.setColorAt(0, base.darker(260))
    g.setColorAt(1, QColor("#14161A"))
    p.setBrush(QBrush(g))
    p.setPen(Qt.NoPen)
    p.drawRoundedRect(QRectF(0, 0, w, h), 8, 8)
    ic = 34
    iname = "alert" if missing else CATEGORY_ICONS.get(category, "file")
    p.drawPixmap(int((w - ic) / 2), int(h / 2 - ic / 2 - 6), icons.pixmap(iname, "#FF8A8A" if missing else base.lighter(150).name(), ic, 1.6))
    f = QFont(theme.pick_font_family())
    f.setPixelSize(10)
    f.setBold(True)
    p.setFont(f)
    tag = "ARQUIVO AUSENTE" if missing else ("PLACEHOLDER" if demo else CATEGORY_SINGULAR.get(category, "").upper())
    p.setPen(QColor("#FF8A8A") if missing else QColor(255, 255, 255, 150))
    p.drawText(QRect(0, h - 24, w, 16), Qt.AlignCenter, tag)
    p.end()
    return pm


class _Signals(QObject):
    ready = Signal(str, QImage)   # asset_id, imagem


class _Task(QRunnable):
    def __init__(self, svc: "ThumbnailService", asset: MediaAsset) -> None:
        super().__init__()
        self.svc, self.asset_id, self.path, self.kind = svc, asset.id, asset.path, asset.kind
        self.duration = asset.duration

    def run(self) -> None:
        img = self.svc.render(self.path, self.kind, self.duration)
        if img is not None and not img.isNull():
            self.svc.signals.ready.emit(self.asset_id, img)


class ThumbnailService(QObject):
    """Pede miniaturas de forma assíncrona. A UI conecta em `signals.ready`."""

    def __init__(self, cache_dir: Path, ffmpeg_getter) -> None:
        super().__init__()
        self.cache_dir = Path(cache_dir)
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self._ffmpeg = ffmpeg_getter
        self.signals = _Signals()
        self.pool = QThreadPool()
        self.pool.setMaxThreadCount(3)
        self._pending: set = set()
        self.signals.ready.connect(lambda aid, _img: self._pending.discard(aid))

    def has_thumbnail(self, asset: MediaAsset) -> bool:
        return asset.kind in ("image", "video") and bool(asset.path) and not asset.demo

    def request(self, asset: MediaAsset) -> None:
        if not self.has_thumbnail(asset) or asset.id in self._pending:
            return
        self._pending.add(asset.id)
        self.pool.start(_Task(self, asset))

    # roda na thread de trabalho
    def render(self, path: Optional[str], kind: str, duration: Optional[float]) -> Optional[QImage]:
        if not path or not Path(path).is_file():
            return None
        try:
            st = Path(path).stat()
        except OSError:
            return None
        key = hashlib.sha1(f"{path}|{st.st_mtime_ns}|{st.st_size}".encode("utf-8")).hexdigest()
        cached = self.cache_dir / f"{key}.png"
        if cached.is_file():
            img = QImage(str(cached))
            if not img.isNull():
                return img
        img = QImage()
        if kind == "image":
            try:
                from PIL import Image

                with Image.open(path) as im:
                    im = im.convert("RGB")
                    im.thumbnail((THUMB_W * 2, THUMB_H * 2))
                    data = im.tobytes("raw", "RGB")
                    img = QImage(data, im.width, im.height, im.width * 3, QImage.Format_RGB888).copy()
            except Exception:
                img = QImage(path).scaled(THUMB_W * 2, THUMB_H * 2, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        elif kind == "video":
            ff = self._ffmpeg()
            t = min(1.0, (duration or 2) / 3) if duration else 0.5
            data = ff.extract_frame(path, t, THUMB_W * 2) if ff and ff.available else None
            if data:
                img.loadFromData(data, "PNG")
        if not img.isNull():
            img.save(str(cached), "PNG")
        return img


def cover_pixmap(img: QImage, w: int = THUMB_W, h: int = THUMB_H) -> QPixmap:
    """Recorta a imagem para preencher w×h com cantos arredondados."""
    scaled = img.scaled(w, h, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
    pm = QPixmap(w, h)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.setRenderHint(QPainter.SmoothPixmapTransform)
    from PySide6.QtGui import QPainterPath

    path = QPainterPath()
    path.addRoundedRect(QRectF(0, 0, w, h), 8, 8)
    p.setClipPath(path)
    p.drawImage(QPointF((w - scaled.width()) / 2, (h - scaled.height()) / 2), scaled)
    p.end()
    return pm

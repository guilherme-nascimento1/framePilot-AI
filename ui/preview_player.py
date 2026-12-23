"""Pré-visualização: compõe os elementos visuais da timeline no instante atual.

Limitações (informadas na interface): sem áudio e sem renderização final. Imagens e quadros de
vídeo são reais (Pillow/FFmpeg); texto e transições simples são desenhados em tempo real.
"""
from __future__ import annotations

import os
from collections import OrderedDict
from pathlib import Path
from typing import Optional

from PySide6.QtCore import QElapsedTimer, QObject, QRectF, QRunnable, QSize, Qt, QThreadPool, QTimer, Signal
from PySide6.QtGui import (
    QBrush, QColor, QFont, QFontMetrics, QImage, QLinearGradient, QPainter, QPainterPath, QPen,
)
from PySide6.QtWidgets import QHBoxLayout, QLabel, QSizePolicy, QSlider, QToolButton, QVBoxLayout, QWidget

from app import icons, theme
from models.clip import KIND_LABELS, KIND_TEXT
from models.media import IMAGE_EXTS, VIDEO_EXTS, format_duration


def fmt_time(t: float) -> str:
    t = max(0.0, t)
    m, s = divmod(t, 60)
    return f"{int(m):02d}:{s:04.1f}"


class _FrameSignals(QObject):
    frame = Signal(object, QImage)


class _FrameTask(QRunnable):
    def __init__(self, ffmpeg, key, path: str, t: float, signals: _FrameSignals) -> None:
        super().__init__()
        self.ffmpeg, self.key, self.path, self.t, self.signals = ffmpeg, key, path, t, signals

    def run(self) -> None:
        data = self.ffmpeg.extract_frame(self.path, self.t, 960)
        img = QImage()
        if data:
            img.loadFromData(data, "PNG")
        self.signals.frame.emit(self.key, img)  # imagem nula = falha (evita nova tentativa infinita)


class FrameView(QWidget):
    def __init__(self, player: "PreviewPlayer") -> None:
        super().__init__()
        self.player = player
        self.setMinimumSize(320, 180)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)

    def frame_rect(self) -> QRectF:
        w, h = self.width(), self.height()
        fw = min(w, h * 16 / 9)
        fh = fw * 9 / 16
        return QRectF((w - fw) / 2, (h - fh) / 2, fw, fh)

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        p.fillRect(self.rect(), QColor("#0A0B0D"))
        r = self.frame_rect()
        path = QPainterPath()
        path.addRoundedRect(r, 6, 6)
        p.setClipPath(path)
        self.player.paint_frame(p, r)


class PreviewPlayer(QWidget):
    timeChanged = Signal(float)
    playingChanged = Signal(bool)

    def __init__(self, ctx, parent=None) -> None:
        super().__init__(parent)
        self.ctx = ctx
        self.timeline = None
        self.t = 0.0
        self._playing = False
        self._clock = QElapsedTimer()
        self._t0 = 0.0
        self._timer = QTimer(self)
        self._timer.setInterval(40)
        self._timer.timeout.connect(self._tick)
        self._images: dict = {}
        self._frames: "OrderedDict" = OrderedDict()
        self._failed: set = set()
        self._requested: set = set()
        self._last_frame: dict = {}
        self._sig = _FrameSignals()
        self._sig.frame.connect(self._on_frame)
        self._pool = QThreadPool()
        self._pool.setMaxThreadCount(2)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)
        self.view = FrameView(self)
        lay.addWidget(self.view, 1)

        bar = QHBoxLayout()
        bar.setSpacing(8)
        self.b_stop = self._tbtn("stop", "Parar (volta ao início)")
        self.b_play = self._tbtn("play", "Reproduzir / pausar (Espaço)")
        self.time_label = QLabel("00:00.0 / 00:00.0")
        self.time_label.setObjectName("Mono")
        self.slider = QSlider(Qt.Horizontal)
        self.slider.setRange(0, 0)
        bar.addWidget(self.b_stop)
        bar.addWidget(self.b_play)
        bar.addWidget(self.slider, 1)
        bar.addWidget(self.time_label)
        lay.addLayout(bar)
        self.note = QLabel("Prévia dos elementos visuais — sem áudio e sem renderização final.")
        self.note.setObjectName("Small")
        lay.addWidget(self.note)

        self.b_play.clicked.connect(self.toggle)
        self.b_stop.clicked.connect(self.stop)
        self.slider.sliderMoved.connect(lambda v: self._set_time(v / 100.0, True))
        self.slider.sliderPressed.connect(self._pause_for_scrub)

    def _tbtn(self, icon_name: str, tip: str) -> QToolButton:
        b = QToolButton()
        b.setObjectName("Transport")
        b.setIcon(icons.icon(icon_name, theme.TEXT, 16))
        b.setToolTip(tip)
        b.setCursor(Qt.PointingHandCursor)
        return b

    # ---- API -------------------------------------------------------------
    def set_timeline(self, tl) -> None:
        self.timeline = tl
        self._images.clear()
        self.stop()
        self._update_range()

    def refresh(self) -> None:
        """Chamar após editar a timeline."""
        self._update_range()
        self.view.update()

    def _duration(self) -> float:
        return self.timeline.duration if self.timeline else 0.0

    def _update_range(self) -> None:
        self.slider.setRange(0, int(self._duration() * 100))
        self._update_label()

    def seek(self, t: float) -> None:
        """Posição vinda de fora (playhead da timeline): não reemite o sinal."""
        self._set_time(t, False)

    def _set_time(self, t: float, emit: bool) -> None:
        self.t = max(0.0, min(t, self._duration())) if self._duration() > 0 else max(0.0, t)
        self.slider.blockSignals(True)
        self.slider.setValue(int(self.t * 100))
        self.slider.blockSignals(False)
        self._update_label()
        self.view.update()
        if emit:
            self.timeChanged.emit(self.t)

    def _update_label(self) -> None:
        self.time_label.setText(f"{fmt_time(self.t)} / {fmt_time(self._duration())}")

    def toggle(self) -> None:
        if self._playing:
            self.pause()
        else:
            self.play()

    def play(self) -> None:
        if not self.timeline or self._duration() <= 0:
            self.ctx.message.emit("A timeline está vazia: nada para reproduzir.")
            return
        if self.t >= self._duration() - 0.05:
            self._set_time(0.0, True)
        self._t0 = self.t
        self._clock.start()
        self._timer.start()
        self._playing = True
        self.b_play.setIcon(icons.icon("pause", theme.TEXT, 16))
        self.playingChanged.emit(True)

    def pause(self) -> None:
        self._timer.stop()
        self._playing = False
        self.b_play.setIcon(icons.icon("play", theme.TEXT, 16))
        self.playingChanged.emit(False)

    def stop(self) -> None:
        self.pause()
        self._set_time(0.0, True)

    def _pause_for_scrub(self) -> None:
        if self._playing:
            self.pause()

    @property
    def playing(self) -> bool:
        return self._playing

    def _tick(self) -> None:
        t = self._t0 + self._clock.elapsed() / 1000.0
        end = self._duration()
        if t >= end:
            self._set_time(end, True)
            self.pause()
            return
        self._set_time(t, True)

    # ---- frames de vídeo ---------------------------------------------------
    def _on_frame(self, key, img: QImage) -> None:
        self._requested.discard(key)
        if img.isNull():
            self._failed.add(key)
            return
        self._frames[key] = img
        self._last_frame[key[0]] = img
        while len(self._frames) > 80:
            self._frames.popitem(last=False)
        self.view.update()

    def _video_frame(self, path: str, offset: float) -> Optional[QImage]:
        step = 0.5 if self._playing else 0.1
        key = (path, round(offset / step) * step)
        if key in self._frames:
            return self._frames[key]
        if key not in self._requested and key not in self._failed and self.ctx.ffmpeg.available:
            self._requested.add(key)
            self._pool.start(_FrameTask(self.ctx.ffmpeg, key, path, max(0.0, key[1]), self._sig))
        return self._last_frame.get(path)

    def _image(self, path: str) -> Optional[QImage]:
        if path not in self._images:
            img = QImage(path)
            if not img.isNull() and max(img.width(), img.height()) > 1600:
                img = img.scaled(1600, 1600, Qt.KeepAspectRatio, Qt.SmoothTransformation)
            self._images[path] = img if not img.isNull() else None
        return self._images[path]

    # ---- composição ----------------------------------------------------------
    def _resolve_path(self, clip) -> Optional[str]:
        p = self.ctx.project
        asset = p.asset_by_id(clip.asset_id) if p else None
        if asset is not None:
            return asset.path if asset.path and Path(asset.path).is_file() else None
        if clip.source and os.path.isabs(clip.source) and Path(clip.source).is_file():
            return clip.source
        return None

    def paint_frame(self, p: QPainter, r: QRectF) -> None:
        tl = self.timeline
        if tl is None or tl.clip_count == 0:
            self._draw_message(p, r, "Timeline vazia", "Gere uma timeline pelo AI Editor ou adicione mídias.")
            return
        active = tl.clips_at(self.t)
        visuals = [c for tr, c in active if tr.id in ("V1", "V2")]
        texts = [c for tr, c in active if tr.id == "V3"]
        audio = [(tr, c) for tr, c in active if tr.group == "audio"]
        if not visuals:
            self._draw_message(p, r, "Sem imagem neste instante", "Nenhum clipe de vídeo ou imagem está ativo aqui.")
        for c in visuals:
            self._draw_visual(p, r, c)
        for c in texts:
            self._draw_text(p, r, c)
        self._draw_audio_chips(p, r, audio)

    def _draw_visual(self, p: QPainter, r: QRectF, c) -> None:
        path = self._resolve_path(c)
        progress = (self.t - c.start) / max(c.duration, 0.001)
        img: Optional[QImage] = None
        loading = False
        if path:
            ext = Path(path).suffix.lower()
            if ext in IMAGE_EXTS:
                img = self._image(path)
            elif ext in VIDEO_EXTS:
                img = self._video_frame(path, (self.t - c.start) + float(c.meta.get("source_offset", 0.0)))
                loading = img is None and self.ctx.ffmpeg.available
        if img is not None:
            scale = 1.0
            motion = c.meta.get("motion")
            if motion == "zoom_in":
                scale = 1.0 + 0.10 * progress
            elif motion == "zoom_out":
                scale = 1.10 - 0.10 * progress
            sw, sh = r.width(), r.height()
            ratio = min(sw / img.width(), sh / img.height()) * scale
            w, h = img.width() * ratio, img.height() * ratio
            p.drawImage(QRectF(r.center().x() - w / 2, r.center().y() - h / 2, w, h), img)
        else:
            if c.meta.get("unresolved"):
                sub = "Arquivo não existe na biblioteca (clipe pendente)"
            elif c.meta.get("demo") or (self.ctx.project and self.ctx.project.demo):
                sub = "Placeholder de demonstração"
            elif path is None:
                sub = "Arquivo ausente no disco"
            elif loading:
                sub = "Carregando quadro…"
            else:
                sub = "Não foi possível ler o quadro (FFmpeg ausente?)"
            self._draw_placeholder(p, r, c, sub)
        if c.meta.get("transition") == "fade_black":
            remain = c.end - self.t
            if remain < 1.5:
                p.fillRect(r, QColor(0, 0, 0, int(255 * (1 - remain / 1.5))))

    def _draw_placeholder(self, p: QPainter, r: QRectF, c, sub: str) -> None:
        base = QColor(c.color)
        g = QLinearGradient(r.topLeft(), r.bottomRight())
        g.setColorAt(0, base.darker(280))
        g.setColorAt(1, QColor("#101114"))
        p.fillRect(r, QBrush(g))
        f = QFont(theme.pick_font_family())
        f.setPixelSize(max(12, int(r.height() * 0.07)))
        f.setBold(True)
        p.setFont(f)
        p.setPen(QColor(255, 255, 255, 220))
        p.drawText(r.adjusted(16, 0, -16, -r.height() * 0.14), Qt.AlignCenter | Qt.TextWordWrap, c.name)
        f2 = QFont(f)
        f2.setPixelSize(max(10, int(r.height() * 0.04)))
        f2.setBold(False)
        p.setFont(f2)
        p.setPen(QColor(255, 255, 255, 140))
        p.drawText(r.adjusted(16, r.height() * 0.58, -16, 0), Qt.AlignHCenter | Qt.AlignTop | Qt.TextWordWrap,
                   f"{KIND_LABELS.get(c.kind, c.kind)} · {sub}")

    def _draw_text(self, p: QPainter, r: QRectF, c) -> None:
        text = c.meta.get("text") or c.name
        f = QFont(theme.pick_font_family())
        f.setPixelSize(max(14, int(r.height() * 0.075)))
        f.setBold(True)
        p.setFont(f)
        box = r.adjusted(r.width() * 0.08, 0, -r.width() * 0.08, -r.height() * 0.08)
        fm = QFontMetrics(f)
        tr = fm.boundingRect(box.toRect(), Qt.AlignHCenter | Qt.AlignBottom | Qt.TextWordWrap, text)
        bg = QRectF(tr).adjusted(-14, -6, 14, 6)
        alpha = 1.0
        fade = 0.3
        el, rem = self.t - c.start, c.end - self.t
        if el < fade:
            alpha = max(0.0, el / fade)
        elif rem < fade:
            alpha = max(0.0, rem / fade)
        p.setOpacity(alpha)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(0, 0, 0, 150))
        p.drawRoundedRect(bg, 6, 6)
        p.setPen(QColor("#FFFFFF"))
        p.drawText(box, Qt.AlignHCenter | Qt.AlignBottom | Qt.TextWordWrap, text)
        p.setOpacity(1.0)

    def _draw_audio_chips(self, p: QPainter, r: QRectF, audio: list) -> None:
        if not audio:
            return
        f = QFont(theme.pick_font_family())
        f.setPixelSize(max(9, int(r.height() * 0.035)))
        p.setFont(f)
        fm = QFontMetrics(f)
        x, y = r.left() + 8, r.top() + 8
        for tr, c in audio:
            text = f"♪ {tr.id}  {c.name}"
            w = fm.horizontalAdvance(text) + 14
            rect = QRectF(x, y, w, fm.height() + 6)
            col = QColor(c.color)
            col.setAlpha(190)
            p.setPen(Qt.NoPen)
            p.setBrush(col)
            p.drawRoundedRect(rect, 5, 5)
            p.setPen(QColor("#FFFFFF"))
            p.drawText(rect, Qt.AlignCenter, text)
            y += rect.height() + 4

    def _draw_message(self, p: QPainter, r: QRectF, title: str, sub: str) -> None:
        p.fillRect(r, QColor("#14161A"))
        f = QFont(theme.pick_font_family())
        f.setPixelSize(max(13, int(r.height() * 0.06)))
        f.setBold(True)
        p.setFont(f)
        p.setPen(QColor(theme.TEXT_DIM))
        p.drawText(r.adjusted(0, 0, 0, -r.height() * 0.08), Qt.AlignCenter, title)
        f.setBold(False)
        f.setPixelSize(max(10, int(r.height() * 0.04)))
        p.setFont(f)
        p.setPen(QColor("#6B7280"))
        p.drawText(r.adjusted(0, r.height() * 0.1, 0, 0), Qt.AlignHCenter | Qt.AlignVCenter, sub)

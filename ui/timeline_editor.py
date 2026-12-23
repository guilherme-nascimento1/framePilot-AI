"""Editor de timeline multipista: canvas customizado (régua, zoom, playhead, clipes) + página com inspetor."""
from __future__ import annotations

import math
from typing import Optional

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import (
    QAction, QBrush, QColor, QFont, QFontMetrics, QKeyEvent, QPainter, QPainterPath, QPen, QPolygonF,
)
from PySide6.QtWidgets import (
    QComboBox, QDoubleSpinBox, QFrame, QHBoxLayout, QInputDialog, QLineEdit, QMenu, QMessageBox,
    QScrollArea, QScrollBar, QSizePolicy, QSplitter, QVBoxLayout, QWidget,
)

from app import icons, theme
from models.clip import Clip, KIND_IMAGE, KIND_LABELS, KIND_MAP, KIND_MUSIC, KIND_NARRATION, KIND_SFX, KIND_TEXT, KIND_VIDEO, MIN_CLIP_DURATION
from models.media import MediaCategory, format_duration
from models.timeline import Timeline, TimelineError
from ui.components.widgets import ProjectPage, button, label
from ui.dialogs import AssetPicker
from ui.preview_player import PreviewPlayer, fmt_time

HEADER_W = 132
RULER_H = 30
TRACK_H = 46
GAP = 3
EDGE = 7            # largura da área de redimensionamento (px)
SNAP_PX = 8
MIN_PPS, MAX_PPS = 2.0, 400.0
TICK_STEPS = [0.1, 0.2, 0.5, 1, 2, 5, 10, 15, 30, 60, 120, 300, 600, 1800]


class TimelineCanvas(QWidget):
    selectionChanged = Signal()
    clipsDragging = Signal()          # alterações ao vivo durante o arraste
    clipsEdited = Signal()            # alteração concluída (soltou o mouse / apagou / dividiu)
    playheadChanged = Signal(float)   # usuário moveu o playhead
    viewChanged = Signal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.timeline: Optional[Timeline] = None
        self.pps = 40.0                 # pixels por segundo
        self.scroll = 0.0               # segundos no canto esquerdo
        self.playhead = 0.0
        self.selected: set = set()
        self._drag: Optional[dict] = None
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setMinimumHeight(RULER_H + 6 * (TRACK_H + GAP) + 6)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)

    # ---- geometria ----------------------------------------------------------
    def sizeHint(self) -> QSize:
        return QSize(900, RULER_H + 6 * (TRACK_H + GAP) + 6)

    def t2x(self, t: float) -> float:
        return HEADER_W + (t - self.scroll) * self.pps

    def x2t(self, x: float) -> float:
        return (x - HEADER_W) / self.pps + self.scroll

    def visible_span(self) -> float:
        return max(0.1, (self.width() - HEADER_W) / self.pps)

    def content_span(self) -> float:
        dur = self.timeline.duration if self.timeline else 0.0
        return max(dur + 15.0, self.visible_span())

    def max_scroll(self) -> float:
        return max(0.0, self.content_span() - self.visible_span())

    def track_top(self, index: int) -> float:
        return RULER_H + GAP + index * (TRACK_H + GAP)

    def track_at(self, y: float) -> int:
        if not self.timeline:
            return -1
        idx = int((y - RULER_H - GAP) // (TRACK_H + GAP))
        return idx if 0 <= idx < len(self.timeline.tracks) else -1

    def clip_rect(self, index: int, clip: Clip) -> QRectF:
        x = self.t2x(clip.start)
        return QRectF(x, self.track_top(index) + 3, max(2.0, clip.duration * self.pps), TRACK_H - 6)

    # ---- API ----------------------------------------------------------------
    def set_timeline(self, tl: Optional[Timeline]) -> None:
        self.timeline = tl
        self.selected.clear()
        self.scroll = 0.0
        self.playhead = 0.0
        self.viewChanged.emit()
        self.selectionChanged.emit()
        self.update()

    def refresh(self) -> None:
        """Após alteração externa do modelo."""
        if self.timeline:
            alive = {c.id for c in self.timeline.clips()}
            if not self.selected <= alive:
                self.selected &= alive
                self.selectionChanged.emit()
        self.set_scroll(self.scroll)
        self.viewChanged.emit()
        self.update()

    def set_scroll(self, s: float) -> None:
        self.scroll = max(0.0, min(s, self.max_scroll()))
        self.viewChanged.emit()
        self.update()

    def set_zoom(self, pps: float, anchor_x: Optional[float] = None) -> None:
        pps = max(MIN_PPS, min(MAX_PPS, pps))
        ax = anchor_x if anchor_x is not None else HEADER_W + (self.width() - HEADER_W) / 2
        t_anchor = self.x2t(ax)
        self.pps = pps
        self.scroll = max(0.0, min(t_anchor - (ax - HEADER_W) / self.pps, self.max_scroll()))
        self.viewChanged.emit()
        self.update()

    def zoom_by(self, factor: float, anchor_x: Optional[float] = None) -> None:
        self.set_zoom(self.pps * factor, anchor_x)

    def fit(self) -> None:
        dur = self.timeline.duration if self.timeline else 0.0
        if dur <= 0:
            self.set_zoom(40.0)
            return
        self.pps = max(MIN_PPS, min(MAX_PPS, (self.width() - HEADER_W - 24) / dur))
        self.scroll = 0.0
        self.viewChanged.emit()
        self.update()

    def set_playhead(self, t: float, follow: bool = False) -> None:
        self.playhead = max(0.0, t)
        if follow:
            right = self.scroll + self.visible_span()
            if self.playhead > right - 0.5 * self.visible_span() * 0.1 or self.playhead < self.scroll:
                self.set_scroll(self.playhead - self.visible_span() * 0.15)
        self.update()

    def select(self, ids) -> None:
        ids = set(ids)
        if ids != self.selected:
            self.selected = ids
            self.selectionChanged.emit()
            self.update()

    # ---- pintura -------------------------------------------------------------
    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.fillRect(self.rect(), QColor(theme.BG))
        if not self.timeline:
            return
        tl = self.timeline
        w = self.width()
        font = QFont(theme.pick_font_family())
        font.setPixelSize(11)
        p.setFont(font)
        # trilhas
        for i, tr in enumerate(tl.tracks):
            top = self.track_top(i)
            row = QRectF(0, top, w, TRACK_H)
            p.fillRect(row, QColor("#15171C" if i % 2 == 0 else "#181B21"))
        # clipes (dentro da área das trilhas)
        p.save()
        p.setClipRect(QRectF(HEADER_W, RULER_H, w - HEADER_W, self.height() - RULER_H))
        for i, tr in enumerate(tl.tracks):
            overlaps = tr.overlapping_ids()
            for clip in tr.sorted_clips():
                r = self.clip_rect(i, clip)
                if r.right() < HEADER_W or r.left() > w:
                    continue
                self._paint_clip(p, r, clip, clip.id in self.selected, clip.id in overlaps, font)
        p.restore()
        # cabeçalhos das trilhas
        for i, tr in enumerate(tl.tracks):
            top = self.track_top(i)
            hr = QRectF(0, top, HEADER_W, TRACK_H)
            p.fillRect(hr, QColor(theme.SIDEBAR))
            p.setPen(QPen(QColor(theme.BORDER)))
            p.drawLine(int(HEADER_W - 0.5), int(top), int(HEADER_W - 0.5), int(top + TRACK_H))
            badge = QRectF(10, top + (TRACK_H - 24) / 2, 30, 24)
            col = QColor(self._track_color(tr.id))
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(col.red(), col.green(), col.blue(), 50))
            p.drawRoundedRect(badge, 5, 5)
            bf = QFont(font)
            bf.setBold(True)
            p.setFont(bf)
            p.setPen(col)
            p.drawText(badge, Qt.AlignCenter, tr.id)
            p.setFont(font)
            p.setPen(QColor(theme.TEXT_DIM))
            p.drawText(QRectF(46, top, HEADER_W - 50, TRACK_H), Qt.AlignVCenter | Qt.TextWordWrap, tr.label)
        self._paint_ruler(p, font)
        # playhead
        x = self.t2x(self.playhead)
        if HEADER_W <= x <= w:
            p.setPen(QPen(QColor(theme.ACCENT), 1.5))
            p.drawLine(QPointF(x, 0), QPointF(x, self.height()))
            tri = QPolygonF([QPointF(x - 6, 0), QPointF(x + 6, 0), QPointF(x, 11)])
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(theme.ACCENT))
            p.drawPolygon(tri)
        # canto da régua
        p.fillRect(QRectF(0, 0, HEADER_W, RULER_H), QColor(theme.SIDEBAR))
        p.setPen(QColor(theme.TEXT_DIM))
        p.setFont(font)
        p.drawText(QRectF(10, 0, HEADER_W - 10, RULER_H), Qt.AlignVCenter, fmt_time(self.playhead))
        p.setPen(QPen(QColor(theme.BORDER)))
        p.drawLine(0, RULER_H, w, RULER_H)

    @staticmethod
    def _track_color(track_id: str) -> str:
        return {"V1": "#6D8DFF", "V2": "#8E6DFF", "V3": "#E0A33A", "A1": "#3DBB83", "A2": "#D96BA8", "A3": "#D98A4B"}.get(track_id, "#8A90A0")

    def _paint_ruler(self, p: QPainter, font: QFont) -> None:
        w = self.width()
        p.fillRect(QRectF(HEADER_W, 0, w - HEADER_W, RULER_H), QColor("#14161A"))
        step = next((s for s in TICK_STEPS if s * self.pps >= 70), TICK_STEPS[-1])
        sub = step / 5.0 if step >= 1 else step / 2.0
        t0 = math.floor(self.scroll / sub) * sub
        t = t0
        p.save()
        p.setClipRect(QRectF(HEADER_W, 0, w - HEADER_W, RULER_H))
        end_t = self.x2t(w) + sub
        while t <= end_t:
            x = self.t2x(t)
            major = abs((t / step) - round(t / step)) < 1e-6
            p.setPen(QPen(QColor("#5A606C" if major else "#363B45")))
            p.drawLine(QPointF(x, RULER_H - (13 if major else 6)), QPointF(x, RULER_H))
            if major:
                p.setPen(QColor(theme.TEXT_DIM))
                txt = fmt_time(t) if step < 1 else format_duration(t)
                p.drawText(QPointF(x + 4, RULER_H - 14), txt)
            t += sub
        p.restore()

    def _paint_clip(self, p: QPainter, r: QRectF, c: Clip, selected: bool, overlap: bool, font: QFont) -> None:
        pending = bool(c.meta.get("unresolved"))
        base = QColor(c.color)
        path = QPainterPath()
        path.addRoundedRect(r, 5, 5)
        if pending:
            fill = QColor("#262A31")
            border = QPen(QColor(base.red(), base.green(), base.blue(), 170), 1.2, Qt.DashLine)
        else:
            fill = QColor(base.red(), base.green(), base.blue(), 205)
            border = QPen(base.lighter(125), 1)
        p.setPen(Qt.NoPen)
        p.setBrush(fill)
        p.drawPath(path)
        p.setBrush(QColor(0, 0, 0, 55))
        p.drawRoundedRect(QRectF(r.left(), r.bottom() - 6, r.width(), 6), 3, 3)
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(QColor("#FFFFFF"), 2) if selected else border)
        p.drawPath(path)
        st = c.meta.get("align_status")
        if st in ("amarelo", "vermelho", "estimado"):
            p.setPen(QPen(QColor(theme.BG), 1))
            p.setBrush(QColor(theme.ACCENT if st == "vermelho" else theme.AMBER))
            p.drawEllipse(QPointF(r.right() - 9, r.top() + 9), 5, 5)
        if overlap:
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(theme.AMBER))
            p.drawRoundedRect(QRectF(r.left() + 3, r.top() + 2, max(0.0, r.width() - 6), 3), 1.5, 1.5)
        if r.width() > 24:
            p.save()
            p.setClipRect(r.adjusted(5, 0, -5, 0))
            fm = QFontMetrics(font)
            p.setPen(QColor("#FFFFFF" if not pending else "#B8BDC8"))
            bold = QFont(font)
            bold.setBold(True)
            p.setFont(bold)
            title = fm.elidedText(c.name, Qt.ElideRight, int(r.width() - 12))
            p.drawText(QPointF(r.left() + 7, r.top() + 17), title)
            if r.width() > 70:
                p.setFont(font)
                p.setPen(QColor(255, 255, 255, 170))
                extra = f"{fmt_time(c.start)} · {c.duration:.1f}s"
                if c.meta.get("estimated"):
                    extra += " · est."
                p.drawText(QPointF(r.left() + 7, r.top() + 32), extra)
            p.restore()

    # ---- hit test ---------------------------------------------------------------
    def hit_clip(self, pos: QPointF):
        """(índice da trilha, clipe, zona) ou None. Zona: left | right | body."""
        if not self.timeline or pos.x() < HEADER_W or pos.y() < RULER_H:
            return None
        ti = self.track_at(pos.y())
        if ti < 0:
            return None
        tr = self.timeline.tracks[ti]
        for clip in reversed(tr.sorted_clips()):
            r = self.clip_rect(ti, clip)
            if r.contains(pos):
                if r.width() > 18 and pos.x() - r.left() <= EDGE:
                    return ti, clip, "left"
                if r.width() > 18 and r.right() - pos.x() <= EDGE:
                    return ti, clip, "right"
                return ti, clip, "body"
        return None

    # ---- mouse --------------------------------------------------------------------
    def mousePressEvent(self, e) -> None:
        self.setFocus()
        if not self.timeline:
            return
        pos = e.position()
        if e.button() == Qt.RightButton:
            hit = self.hit_clip(pos)
            if hit and hit[1].id not in self.selected:
                self.select({hit[1].id})
            return
        if e.button() != Qt.LeftButton:
            return
        if pos.y() < RULER_H and pos.x() >= HEADER_W:
            self._drag = {"mode": "playhead"}
            self._set_playhead_from_x(pos.x())
            return
        hit = self.hit_clip(pos)
        if not hit:
            if not (e.modifiers() & Qt.ControlModifier):
                self.select(set())
            return
        ti, clip, zone = hit
        if e.modifiers() & Qt.ControlModifier:
            sel = set(self.selected)
            sel.symmetric_difference_update({clip.id})
            self.select(sel)
            if clip.id not in self.selected:
                return
        elif clip.id not in self.selected:
            self.select({clip.id})
        ids = list(self.selected)
        orig = {}
        for cid in ids:
            tr, c = self.timeline.find(cid)
            orig[cid] = (c.start, c.duration, tr.id)
        mode = "move" if (zone == "body" or len(ids) > 1) else ("resize_l" if zone == "left" else "resize_r")
        self._drag = {"mode": mode, "x": pos.x(), "y": pos.y(), "orig": orig, "primary": clip.id, "moved": False}

    def mouseMoveEvent(self, e) -> None:
        pos = e.position()
        d = self._drag
        if not d:
            hit = self.hit_clip(pos)
            if hit and hit[2] in ("left", "right"):
                self.setCursor(Qt.SizeHorCursor)
            elif hit:
                self.setCursor(Qt.OpenHandCursor)
            else:
                self.setCursor(Qt.ArrowCursor)
            return
        if d["mode"] == "playhead":
            self._set_playhead_from_x(pos.x())
            return
        if abs(pos.x() - d["x"]) < 3 and abs(pos.y() - d["y"]) < 3 and not d["moved"]:
            return
        d["moved"] = True
        dt = (pos.x() - d["x"]) / self.pps
        orig = d["orig"]
        pid = d["primary"]
        ostart, odur, _otrack = orig[pid]
        tl = self.timeline
        snap_pts = self._snap_points(set(orig))
        thr = SNAP_PX / self.pps
        if d["mode"] == "move":
            min_start = min(v[0] for v in orig.values())
            dt = max(dt, -min_start)
            best = None
            for cand in (ostart + dt, ostart + odur + dt):
                for sp in snap_pts:
                    diff = sp - cand
                    if abs(diff) <= thr and (best is None or abs(diff) < abs(best)):
                        best = diff
            if best is not None and min_start + dt + best >= 0:
                dt += best
            target_track = None
            if len(orig) == 1:
                ti = self.track_at(pos.y())
                if ti >= 0:
                    cand_tr = tl.tracks[ti]
                    c = tl.get(pid)
                    if cand_tr.accepts_kind(c.kind):
                        target_track = cand_tr.id
            for cid, (s, dur, trid) in orig.items():
                try:
                    tl.move_clip(cid, s + dt, target_track or trid)
                except TimelineError:
                    pass
            self.setCursor(Qt.ClosedHandCursor)
        elif d["mode"] == "resize_l":
            new_start = ostart + dt
            for sp in snap_pts:
                if abs(sp - new_start) <= thr:
                    new_start = sp
                    break
            tl.resize_clip(pid, start=max(0.0, min(new_start, ostart + odur - MIN_CLIP_DURATION)))
        elif d["mode"] == "resize_r":
            end = ostart + odur + dt
            for sp in snap_pts:
                if abs(sp - end) <= thr:
                    end = sp
                    break
            tl.resize_clip(pid, duration=max(MIN_CLIP_DURATION, end - ostart))
        self.clipsDragging.emit()
        self.update()

    def mouseReleaseEvent(self, e) -> None:
        d = self._drag
        self._drag = None
        if d and d["mode"] != "playhead" and d.get("moved"):
            self.clipsEdited.emit()
            self.viewChanged.emit()
        self.setCursor(Qt.ArrowCursor)
        self.update()

    def _snap_points(self, exclude: set) -> list:
        pts = [0.0, self.playhead]
        for c in self.timeline.clips():
            if c.id not in exclude:
                pts.append(c.start)
                pts.append(c.end)
        return pts

    def _set_playhead_from_x(self, x: float) -> None:
        self.playhead = max(0.0, self.x2t(x))
        self.playheadChanged.emit(self.playhead)
        self.update()

    def wheelEvent(self, e) -> None:
        delta = e.angleDelta().y() or e.angleDelta().x()
        if e.modifiers() & Qt.ControlModifier:
            self.zoom_by(1.2 if delta > 0 else 1 / 1.2, e.position().x())
        else:
            step = 80 / self.pps
            self.set_scroll(self.scroll - (step if delta > 0 else -step))
        e.accept()

    def resizeEvent(self, e) -> None:
        super().resizeEvent(e)
        self.set_scroll(self.scroll)

    # ---- teclado / contexto -------------------------------------------------------
    def keyPressEvent(self, e: QKeyEvent) -> None:
        if e.key() in (Qt.Key_Delete, Qt.Key_Backspace):
            self.delete_selected()
        elif e.key() == Qt.Key_Escape and self._drag and self._drag["mode"] != "playhead":
            for cid, (s, dur, trid) in self._drag["orig"].items():
                found = self.timeline.find(cid)
                if found:
                    self.timeline.move_clip(cid, s, trid)
                    found[1].duration = dur
            self._drag = None
            self.clipsDragging.emit()
            self.update()
        elif e.key() == Qt.Key_A and e.modifiers() & Qt.ControlModifier and self.timeline:
            self.select({c.id for c in self.timeline.clips()})
        elif e.key() in (Qt.Key_Left, Qt.Key_Right) and self.selected and self.timeline:
            d = (-0.1 if e.key() == Qt.Key_Left else 0.1) * (10 if e.modifiers() & Qt.ShiftModifier else 1)
            for cid in self.selected:
                c = self.timeline.get(cid)
                self.timeline.move_clip(cid, c.start + d)
            self.clipsEdited.emit()
            self.update()
        else:
            super().keyPressEvent(e)

    def delete_selected(self) -> int:
        if not self.timeline or not self.selected:
            return 0
        n = self.timeline.remove_clips(self.selected)
        self.selected.clear()
        self.selectionChanged.emit()
        self.clipsEdited.emit()
        self.update()
        return n

    def split_at_playhead(self) -> bool:
        if not self.timeline or len(self.selected) != 1:
            return False
        cid = next(iter(self.selected))
        try:
            _left, right = self.timeline.split_clip(cid, self.playhead)
        except TimelineError:
            return False
        self.select({right.id})
        self.clipsEdited.emit()
        self.update()
        return True

    def contextMenuEvent(self, e) -> None:
        if not self.timeline or not self.selected:
            return
        m = QMenu(self)
        a_split = m.addAction("Dividir no playhead")
        a_split.setEnabled(len(self.selected) == 1)
        a_del = m.addAction(f"Remover {len(self.selected)} clipe(s)")
        act = m.exec(e.globalPos())
        if act is a_split:
            if not self.split_at_playhead():
                QMessageBox.information(self, "Dividir clipe", "Posicione o playhead dentro do clipe selecionado.")
        elif act is a_del:
            self.delete_selected()


class TimelineWidget(QWidget):
    """Canvas + barra de rolagem horizontal."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.canvas = TimelineCanvas()
        self.bar = QScrollBar(Qt.Horizontal)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        lay.addWidget(self.canvas, 1)
        row = QHBoxLayout()
        row.setContentsMargins(HEADER_W, 0, 0, 0)
        row.addWidget(self.bar)
        lay.addLayout(row)
        self.canvas.viewChanged.connect(self._sync_bar)
        self.bar.valueChanged.connect(lambda v: self.canvas.set_scroll(v / 100.0))

    def _sync_bar(self) -> None:
        c = self.canvas
        self.bar.blockSignals(True)
        self.bar.setRange(0, int(c.max_scroll() * 100))
        self.bar.setPageStep(int(c.visible_span() * 100))
        self.bar.setValue(int(c.scroll * 100))
        self.bar.blockSignals(False)


class Inspector(QFrame):
    changed = Signal()

    def __init__(self, ctx, canvas: TimelineCanvas, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("Panel")
        self.ctx, self.canvas = ctx, canvas
        self.setMinimumWidth(270)
        self.setMaximumWidth(340)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 12)
        outer.setSpacing(8)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        outer.addWidget(scroll, 1)
        inner = QWidget()
        scroll.setWidget(inner)
        lay = QVBoxLayout(inner)
        lay.setContentsMargins(16, 14, 16, 4)
        lay.setSpacing(6)
        lay.addWidget(label("Inspetor", "H3"))
        self.title = label("Nenhum clipe selecionado", "H2", wrap=True)
        lay.addWidget(self.title)
        self.kind = label("", "Dim")
        lay.addWidget(self.kind)

        self.name = QLineEdit()
        self.track = QComboBox()
        self.start = self._spin()
        self.duration = self._spin()
        self.end = label("—")
        self.source = label("—", "Small", wrap=True)
        self.source.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.flags = label("", "Small", wrap=True)
        for cap, w in (("Nome", self.name), ("Trilha", self.track), ("Início (s)", self.start),
                       ("Duração (s)", self.duration), ("Fim", self.end), ("Arquivo de origem", self.source)):
            lay.addWidget(label(cap, "Small"))
            lay.addWidget(w)
        lay.addWidget(self.flags)
        lay.addStretch(1)
        self.b_split = button("Dividir no playhead", "scissors")
        self.b_delete = button("Remover clipe", "trash", danger=True)
        btns = QVBoxLayout()
        btns.setContentsMargins(16, 0, 16, 0)
        btns.setSpacing(6)
        btns.addWidget(self.b_split)
        btns.addWidget(self.b_delete)
        outer.addLayout(btns)

        self.name.editingFinished.connect(self._apply_name)
        self.start.editingFinished.connect(self._apply_times)
        self.duration.editingFinished.connect(self._apply_times)
        self.track.activated.connect(self._apply_track)
        self.b_delete.clicked.connect(canvas.delete_selected)
        self.b_split.clicked.connect(self._split)
        canvas.selectionChanged.connect(self.refresh)
        canvas.clipsDragging.connect(self.refresh_values)
        self.refresh()

    @staticmethod
    def _spin() -> QDoubleSpinBox:
        s = QDoubleSpinBox()
        s.setDecimals(2)
        s.setRange(0.0, 99999.0)
        s.setSingleStep(0.1)
        s.setKeyboardTracking(False)
        return s

    def _clip(self) -> Optional[Clip]:
        if self.canvas.timeline and len(self.canvas.selected) == 1:
            found = self.canvas.timeline.find(next(iter(self.canvas.selected)))
            return found[1] if found else None
        return None

    def refresh(self) -> None:
        n = len(self.canvas.selected)
        c = self._clip()
        single = c is not None
        for w in (self.name, self.track, self.start, self.duration, self.b_split):
            w.setEnabled(single)
        self.b_delete.setEnabled(n > 0)
        self.b_delete.setText("Remover clipe" if n <= 1 else f"Remover {n} clipes")
        if not single:
            self.title.setText("Nenhum clipe selecionado" if n == 0 else f"{n} clipes selecionados")
            self.kind.setText("Clique em um clipe na timeline." if n == 0 else "Selecione apenas um para editar.")
            self.name.setText("")
            self.end.setText("—")
            self.source.setText("—")
            self.flags.setText("")
            self.track.clear()
            return
        self.title.setText(c.name)
        self.kind.setText(KIND_LABELS.get(c.kind, c.kind))
        self.name.setText(c.name)
        self.track.blockSignals(True)
        self.track.clear()
        for tr in self.canvas.timeline.tracks:
            if tr.accepts_kind(c.kind):
                self.track.addItem(f"{tr.id} — {tr.label}", tr.id)
        self.track.setCurrentIndex(self.track.findData(c.track_id))
        self.track.blockSignals(False)
        self.refresh_values()

    def refresh_values(self) -> None:
        c = self._clip()
        if not c:
            return
        for s, v in ((self.start, c.start), (self.duration, c.duration)):
            s.blockSignals(True)
            s.setValue(v)
            s.blockSignals(False)
        self.end.setText(f"{c.end:.2f} s  ({fmt_time(c.end)})")
        p = self.ctx.project
        asset = p.asset_by_id(c.asset_id) if p else None
        if c.kind == KIND_TEXT:
            self.source.setText("— (texto na tela)")
        elif asset is not None:
            self.source.setText(asset.path or f"{asset.name} (placeholder, sem arquivo em disco)")
        else:
            self.source.setText(f"{c.source or c.name}")
        notes = []
        if c.meta.get("unresolved"):
            notes.append("⚠ Arquivo não encontrado na biblioteca (pendente).")
        st = c.meta.get("align_status")
        if st == "ok":
            notes.append(f"Alinhado com a narração ({c.meta.get('align_score')}%).")
        elif st:
            notes.append(f"⚠ Alinhamento {st} ({c.meta.get('align_score')}%): revise o tempo.")
        if c.meta.get("align_text"):
            notes.append(f"Ouvido: “{c.meta['align_text']}”")
        if c.meta.get("estimated") and not st:
            notes.append("Tempo estimado por contagem de palavras; ajuste manualmente.")
        if c.meta.get("motion"):
            notes.append(f"Movimento: {c.meta['motion']}")
        if c.meta.get("transition"):
            notes.append(f"Transição: {c.meta['transition']}")
        self.flags.setText("\n".join(notes))
        if self.title.text() != c.name:
            self.title.setText(c.name)

    def _commit(self) -> None:
        self.canvas.update()
        self.canvas.viewChanged.emit()
        self.changed.emit()

    def _apply_name(self) -> None:
        c = self._clip()
        if c and self.name.text().strip() and self.name.text() != c.name:
            c.name = self.name.text().strip()
            if c.kind == KIND_TEXT:
                c.meta["text"] = c.name
            self.title.setText(c.name)
            self._commit()

    def _apply_times(self) -> None:
        c = self._clip()
        if not c:
            return
        tl = self.canvas.timeline
        if abs(self.start.value() - c.start) > 1e-6:
            tl.move_clip(c.id, self.start.value())
        if abs(self.duration.value() - c.duration) > 1e-6:
            tl.resize_clip(c.id, duration=self.duration.value())
        self.refresh_values()
        self._commit()

    def _apply_track(self) -> None:
        c = self._clip()
        tid = self.track.currentData()
        if c and tid and tid != c.track_id:
            try:
                self.canvas.timeline.move_clip(c.id, c.start, tid)
            except TimelineError as e:
                QMessageBox.warning(self, "Trilha incompatível", str(e))
            self._commit()

    def _split(self) -> None:
        if not self.canvas.split_at_playhead():
            QMessageBox.information(self, "Dividir clipe", "Posicione o playhead dentro do clipe selecionado (com 0,1 s de margem).")


class TimelineEditorPage(ProjectPage):
    def __init__(self, ctx, parent=None) -> None:
        super().__init__(ctx, "timeline", "Timeline",
                         "Abra ou crie um projeto para editar a timeline multipista.", parent)
        self._fit_pending = False
        self._build()

    def _build(self) -> None:
        root = QVBoxLayout(self.content)
        root.setContentsMargins(24, 20, 24, 16)
        root.setSpacing(10)

        head = QHBoxLayout()
        head.addWidget(label("Timeline", "H1"))
        self.info = label("", "Dim")
        head.addWidget(self.info, 1, Qt.AlignVCenter)
        root.addLayout(head)

        split = QSplitter(Qt.Vertical)
        root.addWidget(split, 1)

        top = QWidget()
        tl_ = QHBoxLayout(top)
        tl_.setContentsMargins(0, 0, 0, 0)
        tl_.setSpacing(12)
        self.player = PreviewPlayer(self.ctx)
        tl_.addWidget(self.player, 1)
        self.tlw = TimelineWidget()
        self.canvas = self.tlw.canvas
        self.inspector = Inspector(self.ctx, self.canvas)
        tl_.addWidget(self.inspector)
        split.addWidget(top)

        bottom = QWidget()
        bl = QVBoxLayout(bottom)
        bl.setContentsMargins(0, 0, 0, 0)
        bl.setSpacing(8)
        bar = QHBoxLayout()
        bar.setSpacing(6)
        self.b_media = button("Adicionar mídia", "plus", primary=True)
        self.b_text = button("Adicionar texto", "type")
        self.b_split = button("Dividir", "scissors", tooltip="Divide o clipe selecionado no playhead")
        self.b_delete = button("Remover", "trash", danger=True, tooltip="Remove os clipes selecionados (Delete)")
        for b in (self.b_media, self.b_text, self.b_split, self.b_delete):
            bar.addWidget(b)
        bar.addStretch(1)
        self.b_zout = button("", "zoom-out", flat=True, tooltip="Diminuir zoom (Ctrl + roda)")
        self.b_zin = button("", "zoom-in", flat=True, tooltip="Aumentar zoom (Ctrl + roda)")
        self.b_fit = button("Ajustar", "maximize", flat=True, tooltip="Ajustar a timeline à janela")
        self.zoom_label = label("", "Small")
        for w in (self.b_zout, self.zoom_label, self.b_zin, self.b_fit):
            bar.addWidget(w)
        bl.addLayout(bar)
        bl.addWidget(self.tlw, 1)
        self.hint = label("Arraste para mover · bordas redimensionam · Ctrl+clique seleciona vários · Delete remove · Ctrl+roda dá zoom · "
                          "clique na régua move o playhead · Esc cancela o arraste", "Small")
        bl.addWidget(self.hint)
        split.addWidget(bottom)
        top.setMinimumHeight(240)
        split.setStretchFactor(0, 0)
        split.setStretchFactor(1, 1)
        split.setChildrenCollapsible(False)
        split.setSizes([390, 400])

        self.canvas.playheadChanged.connect(self._playhead_from_canvas)
        self.canvas.clipsDragging.connect(self._on_dragging)
        self.canvas.clipsEdited.connect(self._on_edited)
        self.inspector.changed.connect(self._on_edited)
        self.canvas.selectionChanged.connect(self._update_buttons)
        self.player.timeChanged.connect(self._playhead_from_player)
        self.b_media.clicked.connect(self.add_media)
        self.b_text.clicked.connect(self.add_text)
        self.b_split.clicked.connect(self._split)
        self.b_delete.clicked.connect(self.canvas.delete_selected)
        self.b_zin.clicked.connect(lambda: self._zoom(1.25))
        self.b_zout.clicked.connect(lambda: self._zoom(0.8))
        self.b_fit.clicked.connect(self._fit)
        self._update_buttons()

    # ---- ciclo de vida -----------------------------------------------------------
    def on_project_changed(self) -> None:
        tl = self.ctx.project.timeline
        self.canvas.set_timeline(tl)
        self.player.set_timeline(tl)
        if self.isVisible():
            self._fit()
        else:
            self._fit_pending = True
        self._update_info()

    def showEvent(self, e) -> None:
        super().showEvent(e)
        # a timeline pode ter sido substituída por outra página (geração pelo AI Editor)
        p = self.ctx.project
        if p and self.canvas.timeline is not p.timeline:
            self._fit_pending = True
            self.on_project_changed()
        elif p:
            self.canvas.refresh()
            self.player.refresh()
            self._update_info()
        if self._fit_pending:
            self._fit_pending = False
            QTimer.singleShot(0, self._fit)

    def keyPressEvent(self, e) -> None:
        if e.key() == Qt.Key_Space:
            self.player.toggle()
        else:
            super().keyPressEvent(e)

    # ---- eventos ---------------------------------------------------------------------
    def _playhead_from_canvas(self, t: float) -> None:
        self.player.seek(t)

    def _playhead_from_player(self, t: float) -> None:
        self.canvas.set_playhead(t, follow=self.player.playing)

    def _on_dragging(self) -> None:
        self.player.refresh()
        self._update_info()

    def _on_edited(self) -> None:
        self.ctx.mark_dirty()
        self.canvas.refresh()
        self.player.refresh()
        self._update_info()

    def _update_buttons(self) -> None:
        n = len(self.canvas.selected)
        self.b_delete.setEnabled(n > 0)
        self.b_split.setEnabled(n == 1)

    def _update_info(self) -> None:
        tl = self.ctx.project.timeline if self.ctx.project else None
        if not tl:
            return
        self.info.setText(f"  {tl.clip_count} clipe(s) · duração {format_duration(tl.duration)} ({tl.duration:.1f} s)")
        self.zoom_label.setText(f"{self.canvas.pps:.0f} px/s")

    def _zoom(self, f: float) -> None:
        self.canvas.zoom_by(f)
        self._update_info()

    def _fit(self) -> None:
        self.canvas.fit()
        self._update_info()

    def _split(self) -> None:
        if not self.canvas.split_at_playhead():
            QMessageBox.information(self, "Dividir clipe", "Selecione um clipe e posicione o playhead dentro dele (margem mínima de 0,1 s).")

    # ---- adicionar ---------------------------------------------------------------------
    def add_media(self) -> None:
        p = self.ctx.project
        if not p.assets:
            QMessageBox.information(self, "Biblioteca vazia", "Importe mídias na Biblioteca antes de adicioná-las à timeline.")
            return
        dlg = AssetPicker(self, p.assets)
        if dlg.exec() != AssetPicker.Accepted:
            return
        asset = p.asset_by_id(dlg.selected_asset_id())
        if not asset:
            return
        cat = asset.category
        mapping = {
            MediaCategory.NARRATION: ("A1", KIND_NARRATION),
            MediaCategory.MUSIC: ("A2", KIND_MUSIC),
            MediaCategory.SFX: ("A3", KIND_SFX),
            MediaCategory.VIDEO: ("V1", KIND_VIDEO),
            MediaCategory.PHOTO: ("V2", KIND_IMAGE),
            MediaCategory.MAP: ("V2", KIND_MAP if asset.kind != "video" else KIND_MAP),
        }
        if cat not in mapping:
            QMessageBox.information(self, "Tipo não suportado", "Arquivos da categoria 'Outros' não podem ser colocados na timeline.")
            return
        track, kind = mapping[cat]
        default = 5.0 if kind in (KIND_IMAGE, KIND_MAP) and asset.kind == "image" else 3.0
        dur = asset.duration if asset.duration and asset.kind in ("video", "audio") else default
        clip = Clip(name=asset.name, kind=kind, start=self.canvas.playhead, duration=dur,
                    source=asset.path or asset.name, asset_id=asset.id, meta={"demo": True} if asset.demo else {})
        try:
            p.timeline.add_clip(track, clip)
        except TimelineError as e:
            QMessageBox.warning(self, "Não foi possível adicionar", str(e))
            return
        self.canvas.select({clip.id})
        self._on_edited()

    def add_text(self) -> None:
        text, ok = QInputDialog.getText(self, "Adicionar texto", "Texto que aparecerá na tela:")
        if not ok or not text.strip():
            return
        clip = Clip(name=text.strip(), kind=KIND_TEXT, start=self.canvas.playhead, duration=3.0, meta={"text": text.strip()})
        self.ctx.project.timeline.add_clip("V3", clip)
        self.canvas.select({clip.id})
        self._on_edited()

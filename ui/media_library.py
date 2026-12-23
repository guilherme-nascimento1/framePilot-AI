"""Biblioteca de mídias: importação por referência, filtros, miniaturas e metadados."""
from __future__ import annotations

import os
import subprocess
from pathlib import Path
from typing import Optional

from PySide6.QtCore import QObject, QRunnable, QSize, Qt, QThreadPool, Signal
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (
    QComboBox, QFileDialog, QFormLayout, QFrame, QHBoxLayout, QLineEdit, QListView, QListWidget,
    QListWidgetItem, QMenu, QMessageBox, QProgressBar, QSplitter, QVBoxLayout, QWidget,
)

from app import icons, theme
from models.media import CATEGORY_LABELS, MediaAsset, MediaCategory, format_duration, format_size
from ui.components.thumbs import THUMB_H, THUMB_W, ThumbnailService, cover_pixmap, placeholder
from ui.components.widgets import Banner, Pill, ProjectPage, button, label

FILE_FILTER = ("Mídias (*.jpg *.jpeg *.png *.webp *.bmp *.gif *.tif *.tiff *.mp4 *.mov *.mkv *.avi *.webm *.m4v *.wmv "
               "*.mp3 *.wav *.m4a *.aac *.flac *.ogg *.opus *.wma *.txt *.md *.srt *.vtt *.yaml *.yml *.pdf *.docx);;Todos os arquivos (*.*)")


class _AnalysisSignals(QObject):
    done = Signal(str, dict)


class _AnalysisTask(QRunnable):
    def __init__(self, analyzer, asset: MediaAsset, signals: _AnalysisSignals) -> None:
        super().__init__()
        self.analyzer, self.signals = analyzer, signals
        self.snapshot = MediaAsset(name=asset.name, path=asset.path, category=asset.category, id=asset.id, demo=asset.demo)

    def run(self) -> None:
        try:
            data = self.analyzer.analyze(self.snapshot)
        except Exception:  # noqa: BLE001
            data = {"analyzed": True}
        self.signals.done.emit(self.snapshot.id, data)


class MediaLibraryPage(ProjectPage):
    def __init__(self, ctx, parent=None) -> None:
        super().__init__(ctx, "library", "Biblioteca de mídias",
                         "Abra ou crie um projeto para importar narrações, fotos, vídeos, mapas, músicas e efeitos.", parent)
        self.category: Optional[MediaCategory] = None
        self._items: dict = {}
        self._pending = 0
        self._total = 0
        self._signals = _AnalysisSignals()
        self._signals.done.connect(self._on_analysis)
        self._pool = QThreadPool()
        self._pool.setMaxThreadCount(3)
        self._build()
        ctx.thumbs.signals.ready.connect(self._on_thumb)

    # ---- construção ------------------------------------------------------
    def _build(self) -> None:
        root = QVBoxLayout(self.content)
        root.setContentsMargins(32, 28, 32, 20)
        root.setSpacing(12)

        head = QHBoxLayout()
        col = QVBoxLayout()
        col.setSpacing(2)
        col.addWidget(label("Biblioteca", "H1"))
        self.subtitle = label("", "Dim")
        col.addWidget(self.subtitle)
        head.addLayout(col, 1)
        self.b_files = button("Importar arquivos…", "plus", primary=True)
        self.b_folder = button("Importar pasta…", "folder-plus")
        self.b_check = button("Verificar ausentes", "refresh")
        for b in (self.b_check, self.b_folder, self.b_files):
            head.addWidget(b)
        root.addLayout(head)

        self.banner = Banner("FFmpeg não encontrado: duração, resolução e miniaturas de vídeo/áudio ficam indisponíveis. "
                             "Instale (winget install Gyan.FFmpeg) ou informe o caminho em Configurações.")
        root.addWidget(self.banner)

        bar = QHBoxLayout()
        bar.setSpacing(6)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Pesquisar por nome…")
        self.search.setClearButtonEnabled(True)
        self.search.setMinimumWidth(240)
        self.search.setMaximumWidth(300)
        self.search.addAction(icons.icon("search", theme.TEXT_DIM, 16), QLineEdit.LeadingPosition)
        bar.addWidget(self.search)
        self.chips: dict = {}
        for cat in [None] + list(MediaCategory):
            b = button("", flat=False)
            b.setProperty("chip", True)
            b.setCheckable(True)
            b.setProperty("cat", cat)
            b.clicked.connect(lambda _c=False, c=cat: self.set_category(c))
            self.chips[cat] = b
            bar.addWidget(b)
        bar.addStretch(1)
        root.addLayout(bar)

        split = QSplitter(Qt.Horizontal)
        root.addWidget(split, 1)
        self.grid = QListWidget()
        self.grid.setViewMode(QListView.IconMode)
        self.grid.setResizeMode(QListView.Adjust)
        self.grid.setMovement(QListView.Static)
        self.grid.setIconSize(QSize(THUMB_W, THUMB_H))
        self.grid.setGridSize(QSize(THUMB_W + 22, THUMB_H + 50))
        self.grid.setSpacing(4)
        self.grid.setWordWrap(True)
        self.grid.setTextElideMode(Qt.ElideMiddle)
        self.grid.setSelectionMode(QListWidget.ExtendedSelection)
        self.grid.setContextMenuPolicy(Qt.CustomContextMenu)
        split.addWidget(self.grid)

        side = QFrame()
        side.setObjectName("Panel")
        side.setMinimumWidth(260)
        sl = QVBoxLayout(side)
        sl.setContentsMargins(16, 14, 16, 14)
        sl.setSpacing(10)
        self.d_title = label("Nenhum item selecionado", "H2", wrap=True)
        self.d_pill = Pill("", theme.TEXT_DIM)
        self.d_pill.hide()
        sl.addWidget(self.d_title)
        sl.addWidget(self.d_pill, 0, Qt.AlignLeft)
        form = QFormLayout()
        form.setSpacing(7)
        self.d_cat = QComboBox()
        for c in MediaCategory:
            self.d_cat.addItem(CATEGORY_LABELS[c], c)
        self.d_fmt, self.d_size, self.d_dur, self.d_res = label("—"), label("—"), label("—"), label("—")
        self.d_path = label("—", "Small", wrap=True)
        self.d_path.setTextInteractionFlags(Qt.TextSelectableByMouse)
        for k, w in (("Categoria", self.d_cat), ("Formato", self.d_fmt), ("Tamanho", self.d_size),
                     ("Duração", self.d_dur), ("Resolução", self.d_res), ("Caminho", self.d_path)):
            form.addRow(label(k, "Small"), w)
        sl.addLayout(form)
        sl.addStretch(1)
        self.b_reveal = button("Mostrar no Explorer", "external")
        self.b_remove = button("Remover da biblioteca", "trash", danger=True,
                               tooltip="Remove só a referência. O arquivo original não é apagado.")
        sl.addWidget(self.b_reveal)
        sl.addWidget(self.b_remove)
        split.addWidget(side)
        split.setSizes([800, 300])

        foot = QHBoxLayout()
        self.progress = QProgressBar()
        self.progress.setMaximumWidth(220)
        self.progress.hide()
        self.status = label("", "Small")
        foot.addWidget(self.progress)
        foot.addWidget(self.status, 1)
        root.addLayout(foot)

        self.search.textChanged.connect(self.refresh_grid)
        self.grid.itemSelectionChanged.connect(self.show_details)
        self.grid.customContextMenuRequested.connect(self.context_menu)
        self.d_cat.activated.connect(self.change_category)
        self.b_files.clicked.connect(self.import_files)
        self.b_folder.clicked.connect(self.import_folder)
        self.b_check.clicked.connect(self.check_missing)
        self.b_reveal.clicked.connect(self.reveal)
        self.b_remove.clicked.connect(self.remove_selected)
        self.ctx.settingsChanged.connect(self._update_banner)

    # ---- dados ---------------------------------------------------------------
    def on_project_changed(self) -> None:
        self.category = None
        self.search.clear()
        self._update_banner()
        self.refresh_grid()
        self.start_analysis([a for a in self.ctx.project.assets if not a.analyzed and not a.demo and not a.missing])

    def _update_banner(self) -> None:
        self.banner.setVisible(not self.ctx.ffmpeg.available)

    def _update_chips(self) -> None:
        p = self.ctx.project
        counts = self.ctx.assets.counts(p.assets)
        for cat, b in self.chips.items():
            n = len(p.assets) if cat is None else counts[cat]
            b.setText(f"{'Todas' if cat is None else CATEGORY_LABELS[cat]}  {n}")
            b.setChecked(cat == self.category)
        demo = " · mídias fictícias (placeholders)" if p.demo else ""
        miss = sum(1 for a in p.assets if a.missing)
        self.subtitle.setText(f"{len(p.assets)} item(ns) referenciados{demo}"
                              + (f" · {miss} ausente(s)" if miss else "") + " · os arquivos originais nunca são copiados nem alterados")

    def set_category(self, cat: Optional[MediaCategory]) -> None:
        self.category = cat
        self.refresh_grid()

    def refresh_grid(self) -> None:
        p = self.ctx.project
        if not p:
            return
        self._update_chips()
        selected = {i.data(Qt.UserRole) for i in self.grid.selectedItems()}
        self.grid.blockSignals(True)
        self.grid.clear()
        self._items.clear()
        for a in self.ctx.assets.search(p.assets, self.search.text(), self.category):
            it = QListWidgetItem(self._icon_for(a), self._caption(a))
            it.setData(Qt.UserRole, a.id)
            it.setSizeHint(QSize(THUMB_W + 18, THUMB_H + 46))
            it.setToolTip(a.path or "Placeholder de demonstração (sem arquivo em disco)")
            self.grid.addItem(it)
            self._items[a.id] = it
            if a.id in selected:
                it.setSelected(True)
            self.ctx.thumbs.request(a)
        self.grid.blockSignals(False)
        self.show_details()

    def _icon_for(self, a: MediaAsset) -> QIcon:
        return QIcon(placeholder(a.category, a.name, missing=a.missing, demo=a.demo))

    @staticmethod
    def _caption(a: MediaAsset) -> str:
        bits = []
        if a.duration is not None and a.kind in ("video", "audio"):
            bits.append(format_duration(a.duration))
        if a.resolution:
            bits.append(a.resolution)
        if a.fmt:
            bits.append(a.fmt)
        return a.name + ("\n" + " · ".join(bits) if bits else "\n ")

    def _on_thumb(self, asset_id: str, img) -> None:
        it = self._items.get(asset_id)
        if it is not None:
            it.setIcon(QIcon(cover_pixmap(img)))

    # ---- importação ----------------------------------------------------------
    def import_files(self) -> None:
        paths, _ = QFileDialog.getOpenFileNames(self, "Importar arquivos", "", FILE_FILTER)
        if paths:
            self._import(lambda p: self.ctx.assets.import_paths(p, paths))

    def import_folder(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Importar pasta (inclui subpastas)")
        if folder:
            self._import(lambda p: self.ctx.assets.import_folder(p, folder))

    def import_folder_path(self, folder: str) -> None:
        self._import(lambda p: self.ctx.assets.import_folder(p, folder))

    def _import(self, fn) -> None:
        p = self.ctx.project
        if not p:
            return
        report = fn(p)
        self.status.setText(report.summary)
        if report.added:
            self.ctx.mark_dirty()
        self.refresh_grid()
        self.start_analysis(report.added)

    # ---- análise -------------------------------------------------------------
    def start_analysis(self, assets: list) -> None:
        if not assets:
            return
        self._total += len(assets)
        self._pending += len(assets)
        self.progress.setMaximum(self._total)
        self.progress.setValue(self._total - self._pending)
        self.progress.show()
        for a in assets:
            self._pool.start(_AnalysisTask(self.ctx.analyzer, a, self._signals))

    def _on_analysis(self, asset_id: str, data: dict) -> None:
        p = self.ctx.project
        self._pending = max(0, self._pending - 1)
        self.progress.setValue(self._total - self._pending)
        if p:
            a = p.asset_by_id(asset_id)
            if a and data:
                from core.media_analyzer import MediaAnalyzer

                MediaAnalyzer.apply(a, data)
                it = self._items.get(asset_id)
                if it is not None:
                    it.setText(self._caption(a))
                    if a.missing:
                        it.setIcon(self._icon_for(a))
                self.ctx.mark_dirty()
                if it is not None and it.isSelected():
                    self.show_details()
        if self._pending == 0:
            self._total = 0
            self.progress.hide()
            self._update_chips()
            if p and not self.ctx.ffmpeg.available and any(a.kind in ("video", "audio") for a in p.assets):
                self.status.setText("Análise concluída. Sem FFmpeg, durações de vídeo/áudio não puderam ser lidas.")
            else:
                self.status.setText("Análise concluída.")

    # ---- seleção / detalhes ----------------------------------------------------
    def selected_assets(self) -> list:
        p = self.ctx.project
        return [a for a in (p.asset_by_id(i.data(Qt.UserRole)) for i in self.grid.selectedItems()) if a] if p else []

    def show_details(self) -> None:
        sel = self.selected_assets()
        has = bool(sel)
        self.b_remove.setEnabled(has)
        self.b_reveal.setEnabled(len(sel) == 1 and bool(sel[0].path))
        self.d_cat.setEnabled(has)
        if not has:
            self.d_title.setText("Nenhum item selecionado")
            self.d_pill.hide()
            for w in (self.d_fmt, self.d_size, self.d_dur, self.d_res, self.d_path):
                w.setText("—")
            return
        if len(sel) > 1:
            self.d_title.setText(f"{len(sel)} itens selecionados")
            self.d_pill.hide()
            for w in (self.d_fmt, self.d_size, self.d_dur, self.d_res, self.d_path):
                w.setText("—")
            return
        a = sel[0]
        self.d_title.setText(a.name)
        if a.demo:
            self.d_pill.set_state("Placeholder de demonstração", theme.AMBER)
        elif a.missing:
            self.d_pill.set_state("Arquivo ausente", theme.ACCENT)
        else:
            self.d_pill.set_state("Disponível", theme.GREEN)
        self.d_pill.show()
        self.d_cat.blockSignals(True)
        self.d_cat.setCurrentIndex(self.d_cat.findData(a.category))
        self.d_cat.blockSignals(False)
        self.d_fmt.setText(a.fmt or "—")
        self.d_size.setText(format_size(a.size))
        self.d_dur.setText(format_duration(a.duration) if a.duration is not None else "—")
        self.d_res.setText(a.resolution or "—")
        self.d_path.setText(a.path or "— (sem arquivo em disco)")

    def change_category(self) -> None:
        cat = self.d_cat.currentData()
        for a in self.selected_assets():
            self.ctx.assets.set_category(a, cat)
        self.ctx.mark_dirty()
        self.refresh_grid()

    def context_menu(self, pos) -> None:
        sel = self.selected_assets()
        if not sel:
            return
        m = QMenu(self)
        sub = m.addMenu("Mover para categoria")
        for c in MediaCategory:
            act = sub.addAction(CATEGORY_LABELS[c])
            act.triggered.connect(lambda _=False, cat=c: self._set_cat(cat))
        a_reveal = m.addAction("Mostrar no Explorer")
        a_reveal.setEnabled(len(sel) == 1 and bool(sel[0].path))
        a_reveal.triggered.connect(self.reveal)
        m.addSeparator()
        m.addAction("Remover da biblioteca").triggered.connect(self.remove_selected)
        m.exec(self.grid.mapToGlobal(pos))

    def _set_cat(self, cat: MediaCategory) -> None:
        for a in self.selected_assets():
            self.ctx.assets.set_category(a, cat)
        self.ctx.mark_dirty()
        self.refresh_grid()

    def reveal(self) -> None:
        sel = self.selected_assets()
        if len(sel) == 1 and sel[0].path:
            if Path(sel[0].path).exists():
                subprocess.Popen(["explorer", "/select,", os.path.normpath(sel[0].path)])
            else:
                QMessageBox.information(self, "Arquivo ausente", f"O arquivo não existe mais:\n{sel[0].path}")

    def remove_selected(self) -> None:
        sel = self.selected_assets()
        if not sel:
            return
        used = {c.asset_id for c in self.ctx.project.timeline.clips()}
        in_use = sum(1 for a in sel if a.id in used)
        extra = f"\n\n{in_use} deles estão em uso na timeline (os clipes permanecem, sem vínculo)." if in_use else ""
        r = QMessageBox.question(self, "Remover da biblioteca",
                                 f"Remover {len(sel)} item(ns) da biblioteca?\nOs arquivos originais NÃO serão apagados.{extra}")
        if r == QMessageBox.Yes:
            self.ctx.assets.remove(self.ctx.project, [a.id for a in sel])
            self.ctx.mark_dirty()
            self.refresh_grid()

    def check_missing(self) -> None:
        p = self.ctx.project
        missing = self.ctx.assets.refresh_missing(p)
        self.refresh_grid()
        if not missing:
            self.status.setText("Todos os arquivos estão presentes.")
            return
        self.status.setText(f"{len(missing)} arquivo(s) ausente(s).")
        r = QMessageBox.question(self, "Arquivos ausentes",
                                 f"{len(missing)} arquivo(s) não foram encontrados nos caminhos originais.\n\n"
                                 "Deseja procurar por nome em outra pasta para reconectá-los?")
        if r == QMessageBox.Yes:
            folder = QFileDialog.getExistingDirectory(self, "Pasta onde procurar os arquivos ausentes")
            if folder:
                fixed = self.ctx.assets.relink(p, folder)
                self.status.setText(f"{fixed} arquivo(s) reconectado(s); {len(missing) - fixed} continuam ausentes.")
                if fixed:
                    self.ctx.mark_dirty()
                self.refresh_grid()
                self.start_analysis([a for a in p.assets if not a.missing and not a.analyzed and not a.demo])

"""Gerenciamento de projetos: lista, informações e ações."""
from __future__ import annotations

import os
import subprocess
from pathlib import Path

from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import (
    QFormLayout, QFrame, QHBoxLayout, QInputDialog, QLabel, QListWidget, QListWidgetItem, QMessageBox,
    QSplitter, QVBoxLayout, QWidget,
)

from core.project_manager import ProjectError
from models.media import format_duration
from ui.components.widgets import Pill, button, label
from ui.dashboard import STATUS_COLORS, format_when
from app import theme


class ProjectsPage(QWidget):
    def __init__(self, ctx, parent=None) -> None:
        super().__init__(parent)
        self.ctx = ctx
        root = QVBoxLayout(self)
        root.setContentsMargins(32, 28, 32, 28)
        root.setSpacing(14)

        head = QHBoxLayout()
        col = QVBoxLayout()
        col.setSpacing(2)
        col.addWidget(label("Projetos", "H1"))
        col.addWidget(label("Todos os projetos conhecidos neste computador. Excluir da lista não apaga nenhum arquivo.", "Dim"))
        head.addLayout(col, 1)
        self.btn_new = button("Novo projeto", "plus", primary=True)
        self.btn_open = button("Abrir…", "folder")
        head.addWidget(self.btn_open)
        head.addWidget(self.btn_new)
        root.addLayout(head)

        split = QSplitter(Qt.Horizontal)
        root.addWidget(split, 1)
        self.list = QListWidget()
        self.list.setSpacing(2)
        self.list.setWordWrap(True)
        split.addWidget(self.list)

        side = QFrame()
        side.setObjectName("Panel")
        sl = QVBoxLayout(side)
        sl.setContentsMargins(18, 16, 18, 16)
        sl.setSpacing(10)
        self.title = label("Selecione um projeto", "H2", wrap=True)
        sl.addWidget(self.title)
        self.status = Pill("", theme.TEXT_DIM)
        self.status.hide()
        sl.addWidget(self.status, 0, Qt.AlignLeft)
        self.form = QFormLayout()
        self.form.setSpacing(8)
        self.form.setLabelAlignment(Qt.AlignLeft)
        self.f_path = label("—", "Small", wrap=True)
        self.f_modified = label("—")
        self.f_created = label("—")
        self.f_duration = label("—")
        self.f_media = label("—")
        self.f_backups = label("—")
        for k, w in (("Local", self.f_path), ("Última edição", self.f_modified), ("Criado em", self.f_created),
                     ("Duração", self.f_duration), ("Mídias", self.f_media), ("Backups", self.f_backups)):
            cap = label(k, "Small")
            self.form.addRow(cap, w)
        sl.addLayout(self.form)
        sl.addStretch(1)
        self.b_open = button("Abrir projeto", "folder", primary=True)
        self.b_rename = button("Renomear", "edit")
        self.b_save_as = button("Salvar como…", "save")
        self.b_show = button("Mostrar na pasta", "external")
        self.b_forget = button("Remover da lista", "trash", danger=True)
        for b in (self.b_open, self.b_rename, self.b_save_as, self.b_show, self.b_forget):
            sl.addWidget(b)
        split.addWidget(side)
        split.setSizes([560, 360])

        self.list.currentItemChanged.connect(lambda *_: self.show_selected())
        self.list.itemDoubleClicked.connect(lambda _i: self.open_selected())
        self.btn_new.clicked.connect(lambda: ctx.navigate.emit("new_project"))
        self.btn_open.clicked.connect(lambda: ctx.navigate.emit("open_project"))
        self.b_open.clicked.connect(self.open_selected)
        self.b_rename.clicked.connect(self.rename_selected)
        self.b_save_as.clicked.connect(lambda: ctx.navigate.emit("save_as"))
        self.b_show.clicked.connect(self.show_in_folder)
        self.b_forget.clicked.connect(self.forget_selected)
        ctx.recentsChanged.connect(self.refresh)
        ctx.projectChanged.connect(self.refresh)
        self.refresh()

    # ---- dados -----------------------------------------------------------
    def refresh(self) -> None:
        current = self._selected_path()
        self.list.blockSignals(True)
        self.list.clear()
        active = self.ctx.project.file_path if self.ctx.project else None
        for rp in self.ctx.projects.recent_projects(200):
            tag = "   ●  aberto" if active and os.path.normcase(rp.path) == os.path.normcase(active) else ""
            it = QListWidgetItem(f"{rp.name}{tag}\n{format_when(rp.modified)}  ·  {rp.media_count} mídia(s)  ·  {format_duration(rp.duration)}")
            it.setData(Qt.UserRole, rp.path)
            it.setSizeHint(QSize(0, 56))
            if not rp.exists:
                it.setForeground(Qt.gray)
            self.list.addItem(it)
            if rp.path == current:
                self.list.setCurrentItem(it)
        self.list.blockSignals(False)
        if self.list.currentItem() is None and self.list.count():
            self.list.setCurrentRow(0)
        self.show_selected()

    def _selected_path(self):
        it = self.list.currentItem()
        return it.data(Qt.UserRole) if it else None

    def _selected_recent(self):
        path = self._selected_path()
        for rp in self.ctx.projects.recent_projects(200):
            if rp.path == path:
                return rp
        return None

    def show_selected(self) -> None:
        rp = self._selected_recent()
        has = rp is not None
        for b in (self.b_open, self.b_rename, self.b_show, self.b_forget):
            b.setEnabled(has)
        self.b_save_as.setEnabled(self.ctx.project is not None)
        if not rp:
            self.title.setText("Selecione um projeto" if self.list.count() else "Nenhum projeto ainda")
            self.status.hide()
            for w in (self.f_path, self.f_modified, self.f_created, self.f_duration, self.f_media, self.f_backups):
                w.setText("—")
            return
        self.title.setText(rp.name)
        self.status.set_state(rp.status or "Rascunho", STATUS_COLORS.get(rp.status, theme.TEXT_DIM))
        self.status.show()
        self.f_path.setText(rp.path if rp.exists else rp.path + "\n(arquivo não encontrado)")
        self.f_modified.setText(format_when(rp.modified))
        self.f_duration.setText(format_duration(rp.duration))
        self.f_media.setText(str(rp.media_count))
        created, backups = "—", "—"
        if rp.exists:
            try:
                import json

                created = format_when(json.loads(Path(rp.path).read_text(encoding="utf-8")).get("created", ""))
            except (OSError, ValueError):
                created = "—"
            backups = str(len(list((Path(rp.path).parent / "backups").glob("project_*.json"))))
        self.f_created.setText(created)
        self.f_backups.setText(backups)

    # ---- ações -------------------------------------------------------------
    def open_selected(self) -> None:
        path = self._selected_path()
        if path:
            self.ctx.navigate.emit("open_path:" + path)

    def rename_selected(self) -> None:
        rp = self._selected_recent()
        if not rp:
            return
        name, ok = QInputDialog.getText(self, "Renomear projeto", "Novo nome:", text=rp.name)
        if not ok or not name.strip():
            return
        try:
            if self.ctx.project and self.ctx.project.file_path and os.path.normcase(self.ctx.project.file_path) == os.path.normcase(rp.path):
                self.ctx.rename(name)
            else:
                proj = self.ctx.projects.open(rp.path)
                self.ctx.projects.rename(proj, name)
                self.ctx.recentsChanged.emit()
        except ProjectError as e:
            QMessageBox.warning(self, "Não foi possível renomear", str(e))

    def show_in_folder(self) -> None:
        path = self._selected_path()
        if path and Path(path).exists():
            subprocess.Popen(["explorer", "/select,", os.path.normpath(path)])
        else:
            QMessageBox.information(self, "Arquivo não encontrado", "O arquivo deste projeto não existe mais no disco.")

    def forget_selected(self) -> None:
        rp = self._selected_recent()
        if not rp:
            return
        r = QMessageBox.question(self, "Remover da lista",
                                 f"Remover “{rp.name}” da lista de projetos?\n\nOs arquivos do projeto NÃO serão apagados.")
        if r == QMessageBox.Yes:
            self.ctx.projects.forget(rp.path)
            self.ctx.recentsChanged.emit()

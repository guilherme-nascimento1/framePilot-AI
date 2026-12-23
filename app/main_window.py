"""Janela principal: sidebar, topbar, páginas e ações de projeto."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtWidgets import (
    QFileDialog, QFrame, QHBoxLayout, QLabel, QMainWindow, QMenu, QMessageBox, QPushButton,
    QStackedWidget, QToolButton, QVBoxLayout, QWidget, QInputDialog,
)

from app import icons, theme
from app.context import AppContext
from app.navigation import Sidebar
from core.project_manager import ProjectError
from ui.components.thumbs import ThumbnailService
from ui.components.widgets import Pill
from ui.dashboard import DashboardPage
from ui.dialogs import ProjectDialog
from ui.media_library import MediaLibraryPage
from ui.projects import ProjectsPage
from ui.prompt_editor import PromptEditorPage
from ui.settings import SettingsPage
from ui.timeline_editor import TimelineEditorPage


class MainWindow(QMainWindow):
    def __init__(self, ctx: AppContext) -> None:
        super().__init__()
        self.ctx = ctx
        ctx.thumbs = ThumbnailService(ctx.home / "cache" / "thumbs", lambda: ctx.ffmpeg)
        self.setWindowTitle("FramePilot AI")
        self.resize(1480, 920)
        self.setMinimumSize(1120, 720)

        central = QWidget()
        self.setCentralWidget(central)
        outer = QHBoxLayout(central)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        self.sidebar = Sidebar()
        outer.addWidget(self.sidebar)
        right = QVBoxLayout()
        right.setSpacing(0)
        outer.addLayout(right, 1)
        right.addWidget(self._build_topbar())

        self.stack = QStackedWidget()
        self.stack.setObjectName("Content")
        right.addWidget(self.stack, 1)
        self.pages = {
            "dashboard": DashboardPage(ctx),
            "projects": ProjectsPage(ctx),
            "library": MediaLibraryPage(ctx),
            "ai": PromptEditorPage(ctx),
            "timeline": TimelineEditorPage(ctx),
            "settings": SettingsPage(ctx),
        }
        for page in self.pages.values():
            self.stack.addWidget(page)
        right.addWidget(self._build_statusbar())

        self._build_actions()
        self.sidebar.pageRequested.connect(self.show_page)
        ctx.navigate.connect(self._on_navigate)
        ctx.projectChanged.connect(self._refresh_topbar)
        ctx.projectModified.connect(self._refresh_topbar)
        ctx.projectSaved.connect(self._refresh_topbar)
        ctx.settingsChanged.connect(self._refresh_topbar)
        ctx.message.connect(self._show_message)
        self.show_page("dashboard")
        self._refresh_topbar()

    # ---- construção ---------------------------------------------------------------
    def _build_topbar(self) -> QWidget:
        bar = QFrame()
        bar.setObjectName("Topbar")
        bar.setFixedHeight(54)
        lay = QHBoxLayout(bar)
        lay.setContentsMargins(16, 0, 14, 0)
        lay.setSpacing(10)
        logo = QLabel()
        logo.setFixedSize(30, 30)
        logo.setAlignment(Qt.AlignCenter)
        logo.setStyleSheet(f"background: {theme.ACCENT}; border-radius: 8px;")
        logo.setPixmap(icons.pixmap("play", "#FFFFFF", 16, 2.4))
        name = QLabel("FramePilot AI")
        name.setStyleSheet("font-size: 15px; font-weight: 700;")
        lay.addWidget(logo)
        lay.addWidget(name)
        sep = QFrame()
        sep.setFixedSize(1, 22)
        sep.setStyleSheet(f"background: {theme.BORDER};")
        lay.addSpacing(6)
        lay.addWidget(sep)
        lay.addSpacing(6)
        self.project_btn = QPushButton("Nenhum projeto aberto")
        self.project_btn.setProperty("flat", True)
        self.project_btn.setCursor(Qt.PointingHandCursor)
        self.project_btn.setToolTip("Clique para renomear o projeto")
        self.project_btn.clicked.connect(self.rename_project)
        lay.addWidget(self.project_btn)
        self.save_pill = Pill("Sem projeto", theme.TEXT_DIM)
        lay.addWidget(self.save_pill)
        lay.addStretch(1)
        self.sys_pill = Pill("", theme.TEXT_DIM)
        lay.addWidget(self.sys_pill)
        self.file_btn = QToolButton()
        self.file_btn.setObjectName("TopBtn")
        self.file_btn.setText("Arquivo")
        self.file_btn.setPopupMode(QToolButton.InstantPopup)
        self.file_btn.setStyleSheet("QToolButton { padding: 6px 12px; font-weight: 500; } QToolButton::menu-indicator { image: none; }")
        lay.addWidget(self.file_btn)
        set_btn = QToolButton()
        set_btn.setObjectName("TopBtn")
        set_btn.setIcon(icons.icon("sliders", theme.TEXT_DIM, 18))
        set_btn.setToolTip("Configurações")
        set_btn.clicked.connect(lambda: self.show_page("settings"))
        lay.addWidget(set_btn)
        avatar = QLabel("U")
        avatar.setFixedSize(30, 30)
        avatar.setAlignment(Qt.AlignCenter)
        avatar.setStyleSheet(f"background: #2B3245; color: {theme.BLUE}; border-radius: 15px; font-weight: 700;")
        avatar.setToolTip("Usuário local (sem autenticação nesta versão)")
        lay.addWidget(avatar)
        return bar

    def _build_statusbar(self) -> QWidget:
        bar = QFrame()
        bar.setObjectName("StatusBar")
        bar.setFixedHeight(26)
        lay = QHBoxLayout(bar)
        lay.setContentsMargins(14, 0, 14, 0)
        self.status_msg = QLabel("Pronto.")
        self.status_path = QLabel("")
        lay.addWidget(self.status_msg, 1)
        lay.addWidget(self.status_path)
        self._msg_timer = QTimer(self)
        self._msg_timer.setSingleShot(True)
        self._msg_timer.timeout.connect(lambda: self.status_msg.setText("Pronto."))
        return bar

    def _build_actions(self) -> None:
        def act(text, shortcut, slot, icon_name=None):
            a = QAction(text, self)
            if shortcut:
                a.setShortcut(QKeySequence(shortcut))
            if icon_name:
                a.setIcon(icons.icon(icon_name, theme.TEXT, 16))
            a.triggered.connect(slot)
            self.addAction(a)
            return a

        self.a_new = act("Novo projeto…", "Ctrl+N", self.new_project, "plus")
        self.a_open = act("Abrir projeto…", "Ctrl+O", self.open_project, "folder")
        self.a_folder = act("Selecionar pasta de projeto…", None, self.pick_folder, "folder-plus")
        self.a_save = act("Salvar", "Ctrl+S", self.save, "save")
        self.a_save_as = act("Salvar como…", "Ctrl+Shift+S", self.save_as, "save")
        self.a_rename = act("Renomear projeto…", "F2", self.rename_project, "edit")
        self.a_close = act("Fechar projeto", None, self.close_project)
        menu = QMenu(self)
        for a in (self.a_new, self.a_open, self.a_folder):
            menu.addAction(a)
        menu.addSeparator()
        for a in (self.a_save, self.a_save_as, self.a_rename):
            menu.addAction(a)
        menu.addSeparator()
        menu.addAction(self.a_close)
        self.file_btn.setMenu(menu)

    # ---- navegação ---------------------------------------------------------------------
    def show_page(self, key: str) -> None:
        page = self.pages.get(key)
        if page is None:
            return
        self.stack.setCurrentWidget(page)
        self.sidebar.select(key)

    def _on_navigate(self, key: str) -> None:
        if key in self.pages:
            self.show_page(key)
        elif key == "new_project":
            self.new_project()
        elif key == "open_project":
            self.open_project()
        elif key == "pick_folder":
            self.pick_folder()
        elif key == "save_as":
            self.save_as()
        elif key.startswith("open_path:"):
            self.open_path(key.split(":", 1)[1])

    # ---- barra superior --------------------------------------------------------------------
    def _refresh_topbar(self) -> None:
        p = self.ctx.project
        has = p is not None
        self.project_btn.setText(p.name if has else "Nenhum projeto aberto")
        self.project_btn.setEnabled(has)
        for a in (self.a_save, self.a_save_as, self.a_rename, self.a_close):
            a.setEnabled(has)
        if not has:
            self.save_pill.set_state("Sem projeto", theme.TEXT_DIM)
            self.setWindowTitle("FramePilot AI")
            self.status_path.setText("")
        else:
            if self.ctx.dirty:
                self.save_pill.set_state("● Não salvo", theme.AMBER)
            else:
                self.save_pill.set_state("✓ Salvo", theme.GREEN)
            self.setWindowTitle(f"{p.name}{' *' if self.ctx.dirty else ''} — FramePilot AI")
            self.status_path.setText(p.file_path or "")
        if self.ctx.ffmpeg.available:
            self.sys_pill.set_state("FFmpeg OK", theme.GREEN)
            self.sys_pill.setToolTip(str(self.ctx.ffmpeg.ffmpeg))
        else:
            self.sys_pill.set_state("FFmpeg ausente", theme.AMBER)
            self.sys_pill.setToolTip("Instale o FFmpeg ou configure o caminho em Configurações.")

    def _show_message(self, text: str) -> None:
        self.status_msg.setText(text)
        self._msg_timer.start(7000)

    # ---- ações de projeto ----------------------------------------------------------------------
    def _error(self, title: str, e: Exception) -> None:
        QMessageBox.warning(self, title, str(e))

    def _confirm_discard(self) -> bool:
        """True se pode prosseguir (salvou, descartou ou não havia alterações)."""
        if not (self.ctx.project and self.ctx.dirty):
            return True
        box = QMessageBox(self)
        box.setWindowTitle("Alterações não salvas")
        box.setText(f"O projeto “{self.ctx.project.name}” tem alterações não salvas.")
        save = box.addButton("Salvar", QMessageBox.AcceptRole)
        discard = box.addButton("Descartar", QMessageBox.DestructiveRole)
        box.addButton("Cancelar", QMessageBox.RejectRole)
        box.exec()
        clicked = box.clickedButton()
        if clicked is save:
            try:
                self.ctx.save()
            except ProjectError as e:
                self._error("Não foi possível salvar", e)
                return False
            return True
        return clicked is discard

    def new_project(self) -> None:
        if not self._confirm_discard():
            return
        dlg = ProjectDialog(self, "Novo projeto", self.ctx.projects_dir())
        if dlg.exec() != ProjectDialog.Accepted:
            return
        try:
            self.ctx.new_project(dlg.name, dlg.folder)
        except ProjectError as e:
            self._error("Não foi possível criar o projeto", e)
            return
        self.show_page("library")

    def open_project(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Abrir projeto", self.ctx.projects_dir(),
                                              "Projeto FramePilot (project.json *.json);;Todos (*.*)")
        if path:
            self.open_path(path)

    def open_path(self, path: str) -> None:
        if not self._confirm_discard():
            return
        try:
            self.ctx.open_project(path)
        except ProjectError as e:
            self._error("Não foi possível abrir o projeto", e)
            if not Path(path).exists():
                if QMessageBox.question(self, "Projeto não encontrado", "Remover este projeto da lista de recentes?") == QMessageBox.Yes:
                    self.ctx.projects.forget(path)
                    self.ctx.recentsChanged.emit()
            return
        self.show_page("timeline" if self.ctx.project.timeline.clip_count else "library")

    def pick_folder(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Selecionar pasta de projeto", self.ctx.projects_dir())
        if not folder:
            return
        if (Path(folder) / "project.json").is_file():
            self.open_path(folder)
            return
        r = QMessageBox.question(
            self, "Nova pasta de mídias",
            f"A pasta não contém um projeto do FramePilot AI:\n{folder}\n\n"
            "Criar um novo projeto e importar as mídias desta pasta (e subpastas)?\n"
            "Os arquivos NÃO serão copiados nem alterados.")
        if r != QMessageBox.Yes:
            return
        if not self._confirm_discard():
            return
        try:
            self.ctx.new_project(Path(folder).name or "Novo projeto")
        except ProjectError as e:
            self._error("Não foi possível criar o projeto", e)
            return
        self.show_page("library")
        self.pages["library"].import_folder_path(folder)

    def save(self) -> None:
        if not self.ctx.project:
            return
        try:
            self.ctx.save()
            self._show_message("Projeto salvo.")
        except ProjectError as e:
            self._error("Não foi possível salvar", e)

    def save_as(self) -> None:
        p = self.ctx.project
        if not p:
            return
        base = str(Path(p.file_path).parent.parent) if p.file_path else self.ctx.projects_dir()
        dlg = ProjectDialog(self, "Salvar como", base, name=f"{p.name} (cópia)", ok_text="Salvar cópia")
        if dlg.exec() != ProjectDialog.Accepted:
            return
        try:
            self.ctx.save_as(dlg.folder, dlg.name)
        except ProjectError as e:
            self._error("Não foi possível salvar como", e)

    def rename_project(self) -> None:
        p = self.ctx.project
        if not p:
            return
        name, ok = QInputDialog.getText(self, "Renomear projeto", "Novo nome:", text=p.name)
        if ok and name.strip():
            try:
                self.ctx.rename(name)
            except ProjectError as e:
                self._error("Não foi possível renomear", e)

    def close_project(self) -> None:
        if self._confirm_discard():
            self.ctx.close_project()
            self.show_page("dashboard")

    def closeEvent(self, e) -> None:
        if self._confirm_discard():
            e.accept()
        else:
            e.ignore()

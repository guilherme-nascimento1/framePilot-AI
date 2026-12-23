"""Dashboard: boas-vindas, ações principais e projetos recentes."""
from __future__ import annotations

from datetime import datetime

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QFrame, QGridLayout, QHBoxLayout, QLabel, QScrollArea, QVBoxLayout, QWidget,
)

from app import icons, theme
from models.media import format_duration
from ui.components.widgets import Card, Pill, button, label

STATUS_COLORS = {"Demonstração": theme.AMBER, "Em edição": theme.GREEN, "Mídias importadas": theme.BLUE,
                 "Rascunho": theme.TEXT_DIM}


def format_when(iso: str) -> str:
    try:
        dt = datetime.fromisoformat(iso)
    except (ValueError, TypeError):
        return "—"
    delta = datetime.now() - dt
    if delta.days == 0:
        if delta.seconds < 60:
            return "agora há pouco"
        if delta.seconds < 3600:
            return f"há {delta.seconds // 60} min"
        return f"hoje, {dt:%H:%M}"
    if delta.days == 1:
        return f"ontem, {dt:%H:%M}"
    return f"{dt:%d/%m/%Y %H:%M}"


class ProjectCard(Card):
    def __init__(self, rp, parent=None) -> None:
        super().__init__(parent, clickable=True)
        self.recent = rp
        self.setMinimumSize(280, 150)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 14, 16, 14)
        lay.setSpacing(8)
        top = QHBoxLayout()
        ic = QLabel()
        ic.setPixmap(icons.pixmap("clapper", theme.ACCENT, 20))
        top.addWidget(ic)
        top.addStretch(1)
        top.addWidget(Pill(rp.status or "Rascunho", STATUS_COLORS.get(rp.status, theme.TEXT_DIM)))
        lay.addLayout(top)
        name = label(rp.name, "H2")
        name.setWordWrap(True)
        lay.addWidget(name)
        if not rp.exists:
            lay.addWidget(Pill("Arquivo não encontrado", theme.ACCENT))
        lay.addStretch(1)
        info = QGridLayout()
        info.setHorizontalSpacing(14)
        for i, (k, v) in enumerate((("Última edição", format_when(rp.modified)),
                                    ("Duração", format_duration(rp.duration)),
                                    ("Mídias", str(rp.media_count)))):
            cap = label(k, "Small")
            val = label(v)
            info.addWidget(cap, 0, i)
            info.addWidget(val, 1, i)
        lay.addLayout(info)
        self.setToolTip(rp.path)


class DashboardPage(QWidget):
    def __init__(self, ctx, parent=None) -> None:
        super().__init__(parent)
        self.ctx = ctx
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        outer.addWidget(scroll)
        body = QWidget()
        scroll.setWidget(body)
        lay = QVBoxLayout(body)
        lay.setContentsMargins(32, 28, 32, 28)
        lay.setSpacing(18)

        lay.addWidget(label("Bem-vindo ao FramePilot AI", "H1"))
        lay.addWidget(label("Transforme instruções em projetos audiovisuais organizados: mídias, narrações e timeline em um só lugar.", "Dim", wrap=True))

        row = QHBoxLayout()
        row.setSpacing(10)
        self.btn_new = button("Novo projeto", "plus", primary=True)
        self.btn_open = button("Abrir projeto…", "folder")
        self.btn_folder = button("Selecionar pasta de projeto…", "folder-plus")
        for b in (self.btn_new, self.btn_open, self.btn_folder):
            row.addWidget(b)
        row.addStretch(1)
        lay.addLayout(row)

        head = QHBoxLayout()
        head.addWidget(label("Projetos recentes", "H2"))
        head.addStretch(1)
        lay.addSpacing(8)
        lay.addLayout(head)
        self.grid_host = QWidget()
        self.grid = QGridLayout(self.grid_host)
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setSpacing(14)
        lay.addWidget(self.grid_host)
        self.empty = label("Nenhum projeto ainda. Crie um novo projeto.", "Dim", wrap=True)
        lay.addWidget(self.empty)
        lay.addStretch(1)

        self.btn_new.clicked.connect(lambda: ctx.navigate.emit("new_project"))
        self.btn_open.clicked.connect(lambda: ctx.navigate.emit("open_project"))
        self.btn_folder.clicked.connect(lambda: ctx.navigate.emit("pick_folder"))
        ctx.recentsChanged.connect(self.refresh)
        self.refresh()

    def refresh(self) -> None:
        while self.grid.count():
            item = self.grid.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        recents = self.ctx.projects.recent_projects(12)
        self.empty.setVisible(not recents)
        cols = 3
        for i, rp in enumerate(recents):
            card = ProjectCard(rp)
            card.clicked.connect(lambda path=rp.path: self.ctx.navigate.emit("open_path:" + path))
            self.grid.addWidget(card, i // cols, i % cols)
        for c in range(cols):
            self.grid.setColumnStretch(c, 1)

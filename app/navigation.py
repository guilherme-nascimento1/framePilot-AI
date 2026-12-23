"""Sidebar de navegação."""
from __future__ import annotations

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtWidgets import QButtonGroup, QFrame, QLabel, QSizePolicy, QToolButton, QVBoxLayout

from app import icons, theme

NAV_ITEMS = [
    ("dashboard", "Dashboard", "home"),
    ("projects", "Projetos", "folder"),
    ("library", "Biblioteca", "library"),
    ("ai", "AI Editor", "sparkles"),
    ("timeline", "Timeline", "timeline"),
    ("settings", "Configurações", "sliders"),
]


class Sidebar(QFrame):
    pageRequested = Signal(str)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("Sidebar")
        self.setFixedWidth(208)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 14, 12, 12)
        lay.setSpacing(3)
        title = QLabel("MENU")
        title.setObjectName("Small")
        title.setContentsMargins(10, 0, 0, 6)
        lay.addWidget(title)
        self.group = QButtonGroup(self)
        self.group.setExclusive(True)
        self.buttons: dict = {}
        for key, text, ic in NAV_ITEMS:
            b = QToolButton()
            b.setObjectName("Nav")
            b.setText("  " + text)
            b.setIcon(icons.icon(ic, theme.TEXT_DIM, 18))
            b.setIconSize(QSize(18, 18))
            b.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            b.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
            b.setProperty("nav_icon", ic)
            b.toggled.connect(lambda on, btn=b: self._recolor(btn, on))
            b.clicked.connect(lambda _c=False, k=key: self.pageRequested.emit(k))
            self.group.addButton(b)
            self.buttons[key] = b
            lay.addWidget(b)
        lay.addStretch(1)
        ver = QLabel("FramePilot AI · MVP 0.1")
        ver.setObjectName("Small")
        ver.setContentsMargins(10, 0, 0, 0)
        lay.addWidget(ver)

    def _recolor(self, btn: QToolButton, on: bool) -> None:
        btn.setIcon(icons.icon(btn.property("nav_icon"), theme.ACCENT if on else theme.TEXT_DIM, 18))

    def select(self, key: str) -> None:
        b = self.buttons.get(key)
        if b:
            b.setChecked(True)

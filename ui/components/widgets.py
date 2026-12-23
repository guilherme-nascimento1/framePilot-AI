"""Componentes visuais reutilizáveis."""
from __future__ import annotations

from typing import Optional

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QFrame, QHBoxLayout, QLabel, QPushButton, QStackedWidget, QVBoxLayout, QWidget,
)

from app import icons, theme


def button(text: str = "", icon_name: Optional[str] = None, primary: bool = False, flat: bool = False,
           danger: bool = False, tooltip: str = "") -> QPushButton:
    b = QPushButton(text)
    if icon_name:
        b.setIcon(icons.icon(icon_name, "#FFFFFF" if primary else theme.TEXT, 16))
        b.setIconSize(QSize(16, 16))
    if primary:
        b.setProperty("primary", True)
    if flat:
        b.setProperty("flat", True)
    if danger:
        b.setProperty("danger", True)
    if tooltip:
        b.setToolTip(tooltip)
    b.setCursor(Qt.PointingHandCursor)
    return b


def label(text: str = "", name: str = "", wrap: bool = False) -> QLabel:
    lb = QLabel(text)
    if name:
        lb.setObjectName(name)
    lb.setWordWrap(wrap)
    return lb


def hsep() -> QFrame:
    f = QFrame()
    f.setObjectName("Separator")
    f.setFrameShape(QFrame.NoFrame)
    return f


class Card(QFrame):
    clicked = Signal()

    def __init__(self, parent=None, clickable: bool = False) -> None:
        super().__init__(parent)
        self.setObjectName("Card")
        self._clickable = clickable
        if clickable:
            self.setCursor(Qt.PointingHandCursor)

    def mouseReleaseEvent(self, e) -> None:
        if self._clickable and e.button() == Qt.LeftButton and self.rect().contains(e.position().toPoint()):
            self.clicked.emit()
        super().mouseReleaseEvent(e)

    def set_selected(self, on: bool) -> None:
        self.setProperty("selected", on)
        self.style().unpolish(self)
        self.style().polish(self)


class Pill(QLabel):
    """Etiqueta pequena colorida (status)."""

    def __init__(self, text: str = "", color: str = theme.TEXT_DIM, parent=None) -> None:
        super().__init__(text, parent)
        self.setFixedHeight(22)
        self.setAlignment(Qt.AlignCenter)
        self.set_state(text, color)

    def set_state(self, text: str, color: str) -> None:
        self.setText(text)
        c = QColor(color)
        self.setStyleSheet(
            f"background: rgba({c.red()},{c.green()},{c.blue()},38); color: {color};"
            f"border: 1px solid rgba({c.red()},{c.green()},{c.blue()},90); border-radius: 10px;"
            "padding: 2px 10px; font-size: 12px; font-weight: 600;")


class Banner(QFrame):
    """Faixa de aviso/informação."""

    def __init__(self, text: str, kind: str = "warn", parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("Banner" if kind == "warn" else "BannerInfo")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(12, 8, 12, 8)
        ic = QLabel()
        ic.setPixmap(icons.pixmap("alert" if kind == "warn" else "info", theme.AMBER if kind == "warn" else theme.BLUE, 16))
        self.text = QLabel(text)
        self.text.setWordWrap(True)
        lay.addWidget(ic, 0, Qt.AlignTop)
        lay.addWidget(self.text, 1)


class PageHeader(QWidget):
    def __init__(self, title: str, subtitle: str = "", parent=None) -> None:
        super().__init__(parent)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        col = QVBoxLayout()
        col.setSpacing(2)
        self.title = label(title, "H1")
        self.subtitle = label(subtitle, "Dim", wrap=True)
        col.addWidget(self.title)
        if subtitle:
            col.addWidget(self.subtitle)
        lay.addLayout(col, 1)
        self.actions = QHBoxLayout()
        self.actions.setSpacing(8)
        lay.addLayout(self.actions)

    def add_action(self, w: QWidget) -> None:
        self.actions.addWidget(w)


class EmptyState(QWidget):
    def __init__(self, icon_name: str, title: str, text: str, parent=None) -> None:
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setAlignment(Qt.AlignCenter)
        lay.setSpacing(10)
        ic = QLabel()
        ic.setPixmap(icons.pixmap(icon_name, theme.TEXT_DIM, 44, 1.5))
        ic.setAlignment(Qt.AlignCenter)
        t = label(title, "H2")
        t.setAlignment(Qt.AlignCenter)
        d = label(text, "Dim", wrap=True)
        d.setAlignment(Qt.AlignCenter)
        d.setMaximumWidth(420)
        lay.addWidget(ic)
        lay.addWidget(t)
        lay.addWidget(d, 0, Qt.AlignHCenter)
        self.actions = QHBoxLayout()
        self.actions.setAlignment(Qt.AlignCenter)
        lay.addLayout(self.actions)

    def add_action(self, w: QWidget) -> None:
        self.actions.addWidget(w)


class ProjectPage(QWidget):
    """Página que só faz sentido com um projeto aberto: mostra um estado vazio caso contrário."""

    def __init__(self, ctx, empty_icon: str, empty_title: str, empty_text: str, parent=None) -> None:
        super().__init__(parent)
        self.ctx = ctx
        self._stack = QStackedWidget()
        self.empty = EmptyState(empty_icon, empty_title, empty_text)
        new_btn = button("Novo projeto", "plus", primary=True)
        new_btn.clicked.connect(lambda: ctx.navigate.emit("new_project"))
        self.empty.add_action(new_btn)
        self.content = QWidget()
        self._stack.addWidget(self.empty)
        self._stack.addWidget(self.content)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(self._stack)
        ctx.projectChanged.connect(self._sync)

    def _sync(self) -> None:
        has = self.ctx.project is not None
        self._stack.setCurrentIndex(1 if has else 0)
        if has:
            self.on_project_changed()

    def on_project_changed(self) -> None:  # sobrescrever
        pass

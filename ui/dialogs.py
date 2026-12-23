"""Diálogos comuns: novo projeto, salvar como, escolher mídia."""
from __future__ import annotations

from typing import Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog, QDialogButtonBox, QFileDialog, QFormLayout, QHBoxLayout, QLineEdit, QListWidget,
    QListWidgetItem, QMessageBox, QVBoxLayout, QLabel, QWidget,
)

from core.project_manager import safe_name
from models.media import CATEGORY_LABELS
from ui.components.widgets import button, label


class ProjectDialog(QDialog):
    """Pede nome e pasta. Usado em 'Novo projeto' e 'Salvar como'."""

    def __init__(self, parent: QWidget, title: str, default_dir: str, name: str = "",
                 ok_text: str = "Criar projeto", ask_name: bool = True) -> None:
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setMinimumWidth(520)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 20, 20, 16)
        lay.setSpacing(12)
        lay.addWidget(label(title, "H2"))
        form = QFormLayout()
        form.setSpacing(10)
        self.name_edit = QLineEdit(name)
        self.name_edit.setPlaceholderText("Ex.: Meu documentário")
        self.dir_edit = QLineEdit(default_dir)
        browse = button("Procurar…", "folder")
        browse.clicked.connect(self._browse)
        row = QHBoxLayout()
        row.addWidget(self.dir_edit, 1)
        row.addWidget(browse)
        if ask_name:
            form.addRow("Nome do projeto", self.name_edit)
        form.addRow("Pasta de projetos", row)
        lay.addLayout(form)
        self.preview = label("", "Small", wrap=True)
        lay.addWidget(self.preview)
        self.name_edit.textChanged.connect(self._update_preview)
        self.dir_edit.textChanged.connect(self._update_preview)
        self._update_preview()
        box = QDialogButtonBox()
        ok = button(ok_text, primary=True)
        cancel = button("Cancelar")
        box.addButton(ok, QDialogButtonBox.AcceptRole)
        box.addButton(cancel, QDialogButtonBox.RejectRole)
        box.accepted.connect(self._accept)
        box.rejected.connect(self.reject)
        lay.addWidget(box)
        self._ask_name = ask_name

    def _browse(self) -> None:
        d = QFileDialog.getExistingDirectory(self, "Escolher pasta", self.dir_edit.text())
        if d:
            self.dir_edit.setText(d)

    def _update_preview(self) -> None:
        name = safe_name(self.name_edit.text() or "…")
        self.preview.setText(f"O projeto será salvo em:  {self.dir_edit.text()}\\{name}\\project.json")

    def _accept(self) -> None:
        if self._ask_name and not self.name_edit.text().strip():
            QMessageBox.warning(self, "Nome obrigatório", "Informe um nome para o projeto.")
            return
        if not self.dir_edit.text().strip():
            QMessageBox.warning(self, "Pasta obrigatória", "Escolha a pasta onde o projeto será salvo.")
            return
        self.accept()

    @property
    def name(self) -> str:
        return self.name_edit.text().strip()

    @property
    def folder(self) -> str:
        return self.dir_edit.text().strip()


class AssetPicker(QDialog):
    """Escolhe uma mídia da biblioteca do projeto para inserir na timeline."""

    def __init__(self, parent: QWidget, assets: list) -> None:
        super().__init__(parent)
        self.setWindowTitle("Adicionar mídia à timeline")
        self.setMinimumSize(460, 420)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 20, 20, 16)
        lay.addWidget(label("Adicionar mídia à timeline", "H2"))
        self.filter = QLineEdit()
        self.filter.setPlaceholderText("Pesquisar por nome…")
        lay.addWidget(self.filter)
        self.list = QListWidget()
        lay.addWidget(self.list, 1)
        self._assets = list(assets)
        self._fill()
        self.filter.textChanged.connect(self._fill)
        self.list.itemDoubleClicked.connect(lambda _i: self.accept())
        box = QDialogButtonBox()
        ok = button("Adicionar no playhead", primary=True)
        cancel = button("Cancelar")
        box.addButton(ok, QDialogButtonBox.AcceptRole)
        box.addButton(cancel, QDialogButtonBox.RejectRole)
        box.accepted.connect(self.accept)
        box.rejected.connect(self.reject)
        lay.addWidget(box)

    def _fill(self) -> None:
        text = self.filter.text().strip().lower()
        self.list.clear()
        for a in self._assets:
            if text and text not in a.name.lower():
                continue
            if a.category.value == "other":
                continue
            it = QListWidgetItem(f"{a.name}    ·    {CATEGORY_LABELS[a.category]}")
            it.setData(Qt.UserRole, a.id)
            self.list.addItem(it)
        if self.list.count():
            self.list.setCurrentRow(0)

    def selected_asset_id(self) -> Optional[str]:
        it = self.list.currentItem()
        return it.data(Qt.UserRole) if it else None

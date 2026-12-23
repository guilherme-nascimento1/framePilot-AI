"""Configurações do aplicativo (persistidas em SQLite)."""
from __future__ import annotations

import re

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox, QFileDialog, QFormLayout, QFrame, QGroupBox, QHBoxLayout, QLineEdit, QMessageBox,
    QScrollArea, QSpinBox, QVBoxLayout, QWidget,
)

from app import theme
from integrations import whisper
from integrations.capcut import exporters
from integrations.ffmpeg import FFmpegTool
from integrations.llm import engines
from ui.components.widgets import Pill, button, label


def _combo(options: list, disabled: tuple = ()) -> QComboBox:
    c = QComboBox()
    c.setMinimumWidth(260)
    for text, data in options:
        c.addItem(text, data)
        if data in disabled:
            c.model().item(c.count() - 1).setEnabled(False)
    return c


class SettingsPage(QWidget):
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
        lay.setSpacing(16)
        head = QHBoxLayout()
        col = QVBoxLayout()
        col.setSpacing(2)
        col.addWidget(label("Configurações", "H1"))
        col.addWidget(label("Preferências do aplicativo. Nenhuma chave de API é necessária nesta versão.", "Dim"))
        head.addLayout(col, 1)
        self.b_save = button("Salvar configurações", "save", primary=True)
        head.addWidget(self.b_save)
        lay.addLayout(head)

        # Aparência
        g = self._group("Aparência")
        f = g.layout()
        self.theme = _combo([("Escuro", "dark"), ("Claro (em breve)", "light")], disabled=("light",))
        self.lang = _combo([("Português (Brasil)", "pt-BR"), ("English (em breve)", "en")], disabled=("en",))
        f.addRow("Tema", self.theme)
        f.addRow("Idioma", self.lang)
        lay.addWidget(g)

        # Projetos
        g = self._group("Projetos")
        f = g.layout()
        self.projects_dir = QLineEdit()
        self.projects_dir.setPlaceholderText(self.ctx.settings.get("projects_dir") or self.ctx.projects_dir())
        f.addRow("Pasta padrão de projetos", self._with_browse(self.projects_dir, folder=True))
        self.autosave = QSpinBox()
        self.autosave.setRange(0, 3600)
        self.autosave.setSuffix(" s")
        self.autosave.setSpecialValueText("Desativado")
        f.addRow("Salvamento automático a cada", self.autosave)
        lay.addWidget(g)

        # FFmpeg
        g = self._group("FFmpeg")
        f = g.layout()
        self.ffmpeg_path = QLineEdit()
        self.ffmpeg_path.setPlaceholderText("Vazio = detectar automaticamente (PATH / WinGet)")
        f.addRow("Caminho do ffmpeg.exe", self._with_browse(self.ffmpeg_path, folder=False))
        row = QHBoxLayout()
        self.ffmpeg_pill = Pill("", theme.TEXT_DIM)
        self.ffmpeg_info = label("", "Small", wrap=True)
        self.ffmpeg_info.setMinimumHeight(40)
        self.b_detect = button("Detectar / testar", "refresh")
        row.addWidget(self.ffmpeg_pill)
        row.addWidget(self.ffmpeg_info, 1)
        row.addWidget(self.b_detect)
        f.addRow("Status", row)
        lay.addWidget(g)

        # IA
        g = self._group("Inteligência artificial")
        f = g.layout()
        self.ai = _combo([(e.info().label + ("" if e.info().available else " (indisponível)"), e.id) for e in engines()],
                         disabled=tuple(e.id for e in engines() if not e.info().available))
        f.addRow("Motor de análise de instruções", self.ai)
        f.addRow(label("Hoje só existe o parser por regras (sem IA). A integração com modelos de linguagem "
                       "(API ou local) será adicionada em versões futuras e não exigirá configuração agora.", "Small", wrap=True))
        lay.addWidget(g)

        # Whisper
        g = self._group("Whisper (transcrição)")
        f = g.layout()
        self.w_model = _combo([(m, m) for m in ("tiny", "base", "small", "medium", "large-v3")])
        self.w_device = _combo([("Automático", "auto"), ("CPU", "cpu"), ("GPU (CUDA)", "cuda")])
        f.addRow("Modelo", self.w_model)
        f.addRow("Dispositivo", self.w_device)
        self.w_dir = QLineEdit()
        self.w_dir.setPlaceholderText(str(whisper.find_models_dir("")) + "  (detectada)")
        f.addRow("Pasta dos modelos", self._with_browse(self.w_dir, folder=True))
        ok, msg = whisper.status()
        row = QHBoxLayout()
        row.addWidget(Pill("Instalado" if ok else "Não instalado", theme.GREEN if ok else theme.AMBER))
        row.addWidget(label(msg, "Small", wrap=True), 1)
        f.addRow("Status", row)
        lay.addWidget(g)

        # Exportação
        g = self._group("Exportação")
        f = g.layout()
        self.x_res = _combo([("1920×1080 (Full HD)", "1920x1080"), ("1280×720 (HD)", "1280x720"), ("3840×2160 (4K)", "3840x2160"),
                             ("1080×1920 (vertical)", "1080x1920")])
        self.x_fps = _combo([("24 fps", 24), ("25 fps", 25), ("30 fps", 30), ("60 fps", 60)])
        self.x_fmt = _combo([("MP4 (H.264)", "mp4"), ("MOV", "mov")])
        f.addRow("Resolução", self.x_res)
        f.addRow("Taxa de quadros", self.x_fps)
        f.addRow("Formato", self.x_fmt)
        f.addRow(label("Valores padrão para as futuras exportações. A renderização final ainda não existe nesta versão.", "Small", wrap=True))
        lay.addWidget(g)

        # Editores externos
        g = self._group("Integração com editores externos")
        f = g.layout()
        self.capcut_dir = QLineEdit()
        self.capcut_dir.setPlaceholderText("Pasta de rascunhos do CapCut")
        self.davinci = QLineEdit()
        self.premiere = QLineEdit()
        f.addRow("CapCut — pasta de rascunhos", self._with_browse(self.capcut_dir, folder=True))
        f.addRow("DaVinci Resolve — executável", self._with_browse(self.davinci, folder=False))
        f.addRow("Adobe Premiere — executável", self._with_browse(self.premiere, folder=False))
        self.ext_status = QVBoxLayout()
        f.addRow("Status", self.ext_status)
        lay.addWidget(g)
        lay.addStretch(1)

        self.b_save.clicked.connect(self.save)
        self.b_detect.clicked.connect(self.detect_ffmpeg)
        self.load()

    # ---- helpers -----------------------------------------------------------------
    def _group(self, title: str) -> QGroupBox:
        g = QGroupBox(title)
        form = QFormLayout(g)
        form.setSpacing(10)
        form.setLabelAlignment(Qt.AlignLeft)
        form.setFieldGrowthPolicy(QFormLayout.ExpandingFieldsGrow)
        return g

    def _with_browse(self, edit: QLineEdit, folder: bool) -> QWidget:
        w = QWidget()
        row = QHBoxLayout(w)
        row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(edit, 1)
        b = button("Procurar…", "folder")

        def pick() -> None:
            if folder:
                p = QFileDialog.getExistingDirectory(self, "Escolher pasta", edit.text())
            else:
                p, _ = QFileDialog.getOpenFileName(self, "Escolher arquivo", edit.text(), "Executáveis (*.exe);;Todos (*.*)")
            if p:
                edit.setText(p)

        b.clicked.connect(pick)
        row.addWidget(b)
        return w

    def _set(self, combo: QComboBox, value) -> None:
        i = combo.findData(value)
        if i >= 0:
            combo.setCurrentIndex(i)

    # ---- carregar / salvar -----------------------------------------------------------
    def load(self) -> None:
        s = self.ctx.settings.all()
        self._set(self.theme, s["theme"])
        self._set(self.lang, s["language"])
        self.projects_dir.setText(s["projects_dir"])
        self.autosave.setValue(int(s["autosave_seconds"]))
        self.ffmpeg_path.setText(s["ffmpeg_path"])
        self._set(self.ai, s["ai_engine"])
        self._set(self.w_model, s["whisper_model"])
        self._set(self.w_device, s["whisper_device"])
        self.w_dir.setText(s["whisper_models_dir"])
        self._set(self.x_res, s["export_resolution"])
        self._set(self.x_fps, s["export_fps"])
        self._set(self.x_fmt, s["export_format"])
        self.capcut_dir.setText(s["capcut_drafts_dir"])
        self.davinci.setText(s["davinci_path"])
        self.premiere.setText(s["premiere_path"])
        self._show_ffmpeg(self.ctx.ffmpeg)
        self._show_exporters(s)

    def save(self) -> None:
        st = self.ctx.settings
        pdir = self.projects_dir.text().strip()
        if pdir and not self._can_use_dir(pdir):
            return
        path = self.ffmpeg_path.text().strip()
        for key, val in (("theme", self.theme.currentData()), ("language", self.lang.currentData()),
                         ("projects_dir", pdir), ("autosave_seconds", self.autosave.value()),
                         ("ffmpeg_path", path), ("ai_engine", self.ai.currentData()),
                         ("whisper_model", self.w_model.currentData()), ("whisper_device", self.w_device.currentData()),
                         ("whisper_models_dir", self.w_dir.text().strip()),
                         ("export_resolution", self.x_res.currentData()), ("export_fps", self.x_fps.currentData()),
                         ("export_format", self.x_fmt.currentData()), ("capcut_drafts_dir", self.capcut_dir.text().strip()),
                         ("davinci_path", self.davinci.text().strip()), ("premiere_path", self.premiere.text().strip())):
            st.set(key, val)
        self.ctx.reload_services()
        self._show_ffmpeg(self.ctx.ffmpeg)
        self._show_exporters(st.all())
        self.ctx.message.emit("Configurações salvas.")

    def _can_use_dir(self, path: str) -> bool:
        from pathlib import Path

        try:
            Path(path).mkdir(parents=True, exist_ok=True)
            return True
        except OSError as e:
            QMessageBox.warning(self, "Pasta inválida", f"Não foi possível usar a pasta de projetos:\n{path}\n{e}")
            return False

    def detect_ffmpeg(self) -> None:
        tool = FFmpegTool(self.ffmpeg_path.text().strip())
        self._show_ffmpeg(tool)

    def _show_ffmpeg(self, tool: FFmpegTool) -> None:
        if tool.available:
            m = re.match(r"ffmpeg version (\S+)", tool.version())
            ver = f"versão {m.group(1)}" if m else "versão não identificada"
            self.ffmpeg_pill.set_state("Encontrado", theme.GREEN)
            extra = "" if tool.ffprobe else " · ffprobe não encontrado: metadados lidos pelo ffmpeg"
            self.ffmpeg_info.setText(f"{tool.ffmpeg}\n{ver}{extra}")
        else:
            self.ffmpeg_pill.set_state("Não encontrado", theme.ACCENT)
            self.ffmpeg_info.setText("Instale com  winget install Gyan.FFmpeg  ou informe o caminho do ffmpeg.exe.")

    def _show_exporters(self, settings: dict) -> None:
        while self.ext_status.count():
            it = self.ext_status.takeAt(0)
            if it.widget():
                it.widget().deleteLater()
        for ex in exporters(settings):
            ok, msg = ex.status()
            row = QWidget()
            h = QHBoxLayout(row)
            h.setContentsMargins(0, 0, 0, 0)
            h.addWidget(Pill(ex.name, theme.GREEN if ok else theme.TEXT_DIM))
            h.addWidget(label(msg, "Small", wrap=True), 1)
            self.ext_status.addWidget(row)

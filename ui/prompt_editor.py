"""AI Prompt Editor: escrita das instruções, análise (parser por regras) e geração da timeline."""
from __future__ import annotations

import re
from pathlib import Path

from PySide6.QtCore import QRegularExpression, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QSyntaxHighlighter, QTextCharFormat, QTextCursor
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QFileDialog, QFrame, QHBoxLayout, QListWidget, QListWidgetItem, QMessageBox,
    QPlainTextEdit, QSplitter, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget,
)

from app import icons, theme
from core.prompt_parser import ParseResult, resolve_references
from core.timeline_engine import build_timeline
from core.aligner import summarize
from integrations import whisper
from integrations.llm import engines, get_engine
from models.project import PromptEntry
from ui.alignment_dialog import run_alignment
from ui.components.widgets import Banner, ProjectPage, button, label


EXAMPLE_PROMPT = (
    "Áudio 1 · narracao_01.mp3\n"
    "Música: trilha_ambiente bem baixinha desde o primeiro segundo.\n\n"
    "1. \"Primeira frase da narração...\" → imagem_abertura.jpg.\n"
    "   Texto: TÍTULO DA CENA.\n"
    "   Efeito: zoom lento.\n"
    "2. \"Segunda frase da narração...\" → video_cena_02.mp4.\n"
    "   Transição: fade preto.\n"
)


class PromptHighlighter(QSyntaxHighlighter):
    def __init__(self, doc) -> None:
        super().__init__(doc)
        def fmt(color, bold=False, italic=False):
            f = QTextCharFormat()
            f.setForeground(QColor(color))
            if bold:
                f.setFontWeight(QFont.Bold)
            f.setFontItalic(italic)
            return f
        self.rules = [
            (QRegularExpression(r"^\s*[ÁáAa]udio\s*\d*\s*[·•|:\-–—]\s*\S+"), fmt(theme.GREEN, True)),
            (QRegularExpression(r"^\s*M[úu]sica\s*:.*", QRegularExpression.CaseInsensitiveOption), fmt("#D96BA8")),
            (QRegularExpression(r"^\s*\d+\s*[.)]"), fmt(theme.ACCENT, True)),
            (QRegularExpression(r"[\"“][^\"”]*[\"”]"), fmt("#C9CDD6", False, True)),
            (QRegularExpression(r"→|->|=>"), fmt(theme.AMBER, True)),
            (QRegularExpression(r"\b[\w\-]+\.(mp4|mov|mkv|avi|webm|jpg|jpeg|png|webp|mp3|wav|m4a|ogg|flac)\b", QRegularExpression.CaseInsensitiveOption), fmt(theme.BLUE)),
            (QRegularExpression(r"^\s*(Texto|Efeito|Som|Movimento|Transi[çc][ãa]o)\s*:", QRegularExpression.CaseInsensitiveOption), fmt("#2FB6C9", True)),
            (QRegularExpression(r"^\s*(#|//|>).*"), fmt("#6B7280", False, True)),
        ]

    def highlightBlock(self, text: str) -> None:
        for rx, f in self.rules:
            it = rx.globalMatch(text)
            while it.hasNext():
                m = it.next()
                self.setFormat(m.capturedStart(), m.capturedLength(), f)


class PromptEditorPage(ProjectPage):
    def __init__(self, ctx, parent=None) -> None:
        super().__init__(ctx, "sparkles", "AI Editor",
                         "Abra ou crie um projeto para escrever instruções de montagem e gerar a timeline.", parent)
        self.result: ParseResult | None = None
        self._loading = False
        self._build()
        self._save_timer = QTimer(self)
        self._save_timer.setSingleShot(True)
        self._save_timer.setInterval(600)
        self._save_timer.timeout.connect(self._store_current)

    def _build(self) -> None:
        root = QVBoxLayout(self.content)
        root.setContentsMargins(32, 28, 32, 20)
        root.setSpacing(12)

        head = QHBoxLayout()
        col = QVBoxLayout()
        col.setSpacing(2)
        col.addWidget(label("AI Editor", "H1"))
        col.addWidget(label("Escreva as instruções de montagem e transforme-as em cenas e clipes na timeline.", "Dim"))
        head.addLayout(col, 1)
        root.addLayout(head)

        self.engine_note = Banner("", "info")
        root.addWidget(self.engine_note)

        bar = QHBoxLayout()
        bar.setSpacing(8)
        self.b_import = button("Importar TXT/MD…", "file-text")
        self.b_example = button("Inserir exemplo", "wand")
        self.b_save = button("Salvar prompt", "save")
        self.b_clear = button("Limpar", "trash", danger=True)
        self.engine = QComboBox()
        for e in engines():
            info = e.info()
            self.engine.addItem(info.label + ("" if info.available else "  (indisponível)"), info.id)
            if not info.available:
                idx = self.engine.count() - 1
                self.engine.model().item(idx).setEnabled(False)
        self.engine.setToolTip("Motor de análise. Modelos de linguagem serão adicionados em versões futuras.")
        for w in (self.b_import, self.b_example, self.b_save, self.b_clear):
            bar.addWidget(w)
        bar.addStretch(1)
        bar.addWidget(self.engine)
        self.b_analyze = button("Analisar instruções", "sparkles", primary=True)
        self.b_generate = button("Gerar timeline", "timeline")
        self.b_generate.setEnabled(False)
        self.chk_align = QCheckBox("Alinhar com Whisper")
        ok, msg = whisper.status()
        self.chk_align.setChecked(ok)
        self.chk_align.setEnabled(ok)
        self.chk_align.setToolTip("Transcreve a narração (local, na GPU quando disponível) e posiciona cada cena no "
                                  "instante real da fala.\n" + msg)
        bar.addWidget(self.b_analyze)
        bar.addWidget(self.chk_align)
        bar.addWidget(self.b_generate)
        root.addLayout(bar)

        split = QSplitter(Qt.Horizontal)
        root.addWidget(split, 1)

        left = QSplitter(Qt.Vertical)
        self.editor = QPlainTextEdit()
        self.editor.setObjectName("Code")
        self.editor.setPlaceholderText('Escreva as instruções, por exemplo:\n\nÁudio 1 · 1.mp3\nMúsica: musica_misterio bem baixinha.\n\n'
                                       '1. "Brasil. Domingo, trinta e um de maio..." → mapa_rio_galeao.mp4.\n   Texto: BRASIL · 31/05/2009.\n   Efeito: som_maquina_escrever.')
        self.editor.setTabStopDistance(28)
        self.highlighter = PromptHighlighter(self.editor.document())
        left.addWidget(self.editor)
        hist = QFrame()
        hist.setObjectName("Panel")
        hl = QVBoxLayout(hist)
        hl.setContentsMargins(12, 10, 12, 10)
        hl.setSpacing(6)
        hh = QHBoxLayout()
        ic = label("")
        ic.setPixmap(icons.pixmap("history", theme.TEXT_DIM, 16))
        hh.addWidget(ic)
        hh.addWidget(label("Histórico de prompts", "H3"))
        hh.addStretch(1)
        self.hist_hint = label("duplo clique para carregar", "Small")
        hh.addWidget(self.hist_hint)
        hl.addLayout(hh)
        self.history = QListWidget()
        self.history.setContextMenuPolicy(Qt.ActionsContextMenu)
        hl.addWidget(self.history)
        left.addWidget(hist)
        left.setSizes([480, 170])
        split.addWidget(left)

        right = QFrame()
        right.setObjectName("Panel")
        rl = QVBoxLayout(right)
        rl.setContentsMargins(12, 12, 12, 12)
        rl.setSpacing(8)
        self.summary = label("Nenhuma análise executada.", "H3", wrap=True)
        rl.addWidget(self.summary)
        self.tree = QTreeWidget()
        self.tree.setHeaderHidden(True)
        self.tree.setIndentation(14)
        self.tree.setStyleSheet("QTreeWidget { border: 0; background: transparent; }")
        rl.addWidget(self.tree, 1)
        right.setMinimumWidth(340)
        split.addWidget(right)
        split.setSizes([760, 380])

        self.b_import.clicked.connect(self.import_file)
        self.b_example.clicked.connect(self.insert_example)
        self.b_save.clicked.connect(self.save_prompt)
        self.b_clear.clicked.connect(self.clear)
        self.b_analyze.clicked.connect(self.analyze)
        self.b_generate.clicked.connect(self.generate)
        self.editor.textChanged.connect(self._on_text_changed)
        self.history.itemDoubleClicked.connect(self.load_history_item)
        self.tree.itemClicked.connect(self._jump)
        act = self.history.addAction("Excluir do histórico")
        act.triggered.connect(self.delete_history_item)
        self.engine.currentIndexChanged.connect(self._update_engine_note)
        self._update_engine_note()

    # ---- estado ---------------------------------------------------------------
    def on_project_changed(self) -> None:
        p = self.ctx.project
        self._loading = True
        self.editor.setPlainText(p.current_prompt)
        self._loading = False
        self.result = None
        self.b_generate.setEnabled(False)
        self.tree.clear()
        self.summary.setText("Nenhuma análise executada.")
        self.refresh_history()

    def _update_engine_note(self) -> None:
        info = get_engine(self.engine.currentData() or "rules").info()
        self.engine_note.text.setText(f"{info.label}: {info.note} Nenhuma IA está sendo usada nesta análise — "
                                      "apenas reconhecimento de padrões do formato descrito no README.")

    def _on_text_changed(self) -> None:
        if self._loading:
            return
        self.b_generate.setEnabled(False)
        self._save_timer.start()

    def _store_current(self) -> None:
        p = self.ctx.project
        if p and p.current_prompt != self.editor.toPlainText():
            p.current_prompt = self.editor.toPlainText()
            self.ctx.mark_dirty()

    # ---- arquivo / histórico --------------------------------------------------
    def import_file(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Importar instruções", "", "Texto (*.txt *.md);;Todos (*.*)")
        if not path:
            return
        try:
            text = None
            for enc in ("utf-8-sig", "cp1252"):
                try:
                    text = Path(path).read_text(encoding=enc)
                    break
                except UnicodeDecodeError:
                    continue
            if text is None:
                raise OSError("codificação de texto não reconhecida")
        except OSError as e:
            QMessageBox.warning(self, "Não foi possível ler o arquivo", f"{path}\n{e}")
            return
        if self.editor.toPlainText().strip() and QMessageBox.question(
                self, "Substituir texto", "Substituir o texto atual pelo conteúdo do arquivo?\n(O texto atual pode ser salvo antes no histórico.)") != QMessageBox.Yes:
            return
        self.editor.setPlainText(text)
        self.ctx.message.emit(f"Instruções importadas de {Path(path).name}.")

    def insert_example(self) -> None:
        if self.editor.toPlainText().strip():
            if QMessageBox.question(self, "Inserir exemplo", "Substituir o texto atual pelo exemplo?") != QMessageBox.Yes:
                return
        self.editor.setPlainText(EXAMPLE_PROMPT)

    def clear(self) -> None:
        if self.editor.toPlainText().strip():
            r = QMessageBox.question(self, "Limpar", "Limpar o campo de texto?\nDica: use 'Salvar prompt' antes para guardá-lo no histórico.")
            if r != QMessageBox.Yes:
                return
        self.editor.clear()
        self.tree.clear()
        self.result = None
        self.summary.setText("Nenhuma análise executada.")

    def save_prompt(self) -> None:
        p = self.ctx.project
        text = self.editor.toPlainText().strip()
        if not text:
            QMessageBox.information(self, "Nada para salvar", "O campo de texto está vazio.")
            return
        if p.prompts and p.prompts[-1].text.strip() == text:
            self.ctx.message.emit("Este prompt já é o último do histórico.")
            return
        p.prompts.append(PromptEntry(text=text))
        p.current_prompt = self.editor.toPlainText()
        self.ctx.mark_dirty()
        self.refresh_history()
        self.ctx.message.emit("Prompt salvo no histórico do projeto.")

    def refresh_history(self) -> None:
        self.history.clear()
        for e in reversed(self.ctx.project.prompts):
            it = QListWidgetItem(f"{e.created.replace('T', ' ')[:16]}   ·   {e.title}")
            it.setData(Qt.UserRole, e.id)
            self.history.addItem(it)
        self.hist_hint.setVisible(self.history.count() > 0)

    def _entry(self, item):
        eid = item.data(Qt.UserRole) if item else None
        return next((e for e in self.ctx.project.prompts if e.id == eid), None)

    def load_history_item(self, item) -> None:
        e = self._entry(item)
        if e:
            self.editor.setPlainText(e.text)

    def delete_history_item(self) -> None:
        e = self._entry(self.history.currentItem())
        if e:
            self.ctx.project.prompts.remove(e)
            self.ctx.mark_dirty()
            self.refresh_history()

    # ---- análise ---------------------------------------------------------------
    def analyze(self) -> ParseResult:
        text = self.editor.toPlainText()
        self._store_current()
        engine = get_engine(self.engine.currentData() or "rules")
        try:
            result = engine.analyze(text)
        except NotImplementedError as e:
            QMessageBox.warning(self, "Motor indisponível", str(e))
            return None
        resolve_references(result, self.ctx.project.assets)
        self.result = result
        self.show_result(result)
        self.b_generate.setEnabled(result.ok)
        return result

    def show_result(self, r: ParseResult) -> None:
        found = sum(1 for x in r.unique_files() if x.found)
        total = len(r.unique_files())
        self.summary.setText(f"{len(r.blocks)} bloco(s) · {r.scene_count} cena(s) · {found}/{total} arquivos na biblioteca · "
                             f"{len(r.warnings)} aviso(s) · {len(r.errors)} erro(s)")
        self.tree.clear()

        def section(title, color, icon_name):
            it = QTreeWidgetItem([title])
            f = it.font(0)
            f.setBold(True)
            it.setFont(0, f)
            it.setForeground(0, QColor(color))
            it.setIcon(0, icons.icon(icon_name, color, 16))
            self.tree.addTopLevelItem(it)
            return it

        def add(parent, text, line=0, color=None, icon_name=None):
            c = QTreeWidgetItem([text])
            c.setData(0, Qt.UserRole, line)
            if color:
                c.setForeground(0, QColor(color))
            if icon_name:
                c.setIcon(0, icons.icon(icon_name, color or theme.TEXT_DIM, 14))
            parent.addChild(c)

        files = section(f"Arquivos identificados ({total})", theme.BLUE, "file")
        for ref in r.unique_files():
            ok = ref.found
            add(files, f"{ref.name}   ·   {ref.role}" + ("" if ok else "   ·   não encontrado"), ref.line,
                theme.GREEN if ok else theme.AMBER, "check" if ok else "alert")
        audios = section(f"Áudios encontrados ({sum(1 for b in r.blocks if b.audio)})", theme.GREEN, "mic")
        for b in r.blocks:
            if b.audio:
                add(audios, f"{b.audio.name}   ·   {len(b.scenes)} cena(s)", b.line, theme.GREEN if b.audio.found else theme.AMBER,
                    "check" if b.audio.found else "alert")
        scenes = section(f"Cenas identificadas ({r.scene_count})", theme.ACCENT, "film")
        for b in r.blocks:
            for s in b.scenes:
                extra = []
                if s.texts:
                    extra.append("texto")
                if s.effects:
                    extra.append(f"{len(s.effects)} efeito(s)")
                if s.motions:
                    extra.append("movimento")
                if s.transitions:
                    extra.append("transição")
                add(scenes, f"{b.number or '?'}.{s.n}  “{s.phrase[:38]}{'…' if len(s.phrase) > 38 else ''}”  → {s.visual.name}" + (f"  [{', '.join(extra)}]" if extra else ""), s.line)
        rec = section(f"Instruções reconhecidas ({len(r.recognized)})", "#2FB6C9", "wand")
        for kind, value, line in r.recognized:
            add(rec, f"{kind}:  {value}", line)
        warn = section(f"Avisos ({len(r.warnings)})", theme.AMBER, "alert")
        for m in r.warnings:
            add(warn, (f"Linha {m.line}: " if m.line else "") + m.text, m.line, theme.AMBER)
        err = section(f"Erros ({len(r.errors)})", theme.ACCENT, "x-circle")
        for m in r.errors:
            add(err, (f"Linha {m.line}: " if m.line else "") + m.text, m.line, "#FF8A8A")
        for i in range(self.tree.topLevelItemCount()):
            it = self.tree.topLevelItem(i)
            it.setExpanded(it.childCount() > 0 and (i in (0, 4, 5) or (i == 2 and it.childCount() <= 12)))

    def _jump(self, item, _col=0) -> None:
        line = item.data(0, Qt.UserRole)
        if not line:
            return
        block = self.editor.document().findBlockByLineNumber(int(line) - 1)
        if block.isValid():
            cur = QTextCursor(block)
            cur.select(QTextCursor.LineUnderCursor)
            self.editor.setTextCursor(cur)
            self.editor.setFocus()

    # ---- geração da timeline --------------------------------------------------
    def generate(self) -> None:
        r = self.analyze()
        if r is None or not r.ok:
            QMessageBox.warning(self, "Não foi possível gerar", "Corrija os erros da análise antes de gerar a timeline.")
            return
        p = self.ctx.project
        if p.timeline.clip_count:
            box = QMessageBox(self)
            box.setWindowTitle("Substituir timeline")
            box.setText(f"A timeline atual tem {p.timeline.clip_count} clipe(s). Gerar uma nova substitui todo o conteúdo.\n"
                        "Um backup do projeto será criado antes.")
            ok = box.addButton("Substituir", QMessageBox.AcceptRole)
            box.addButton("Cancelar", QMessageBox.RejectRole)
            box.exec()
            if box.clickedButton() is not ok:
                return
            try:
                self.ctx.backup("antes_gerar_timeline")
            except Exception as e:  # noqa: BLE001
                QMessageBox.warning(self, "Backup falhou", f"Operação cancelada, pois o backup falhou:\n{e}")
                return
        timings, outcome = None, None
        if self.chk_align.isChecked():
            outcome, err = run_alignment(self, self.ctx, r)
            if err == "cancelado":
                return
            if err:
                ask = QMessageBox.question(self, "Alinhamento falhou",
                                           f"Não foi possível alinhar com o Whisper:\n{err}\n\n"
                                           "Gerar a timeline com tempos ESTIMADOS (contagem de palavras)?")
                if ask != QMessageBox.Yes:
                    return
                outcome = None
            else:
                timings = outcome.timings
        report = build_timeline(r, p.assets, timings)
        p.timeline = report.timeline
        self.ctx.mark_dirty()
        lines = [f"Timeline gerada: {report.summary}."]
        if outcome is not None:
            allt = [t for ts in outcome.timings.values() for t in ts]
            c = summarize(allt)
            lines.append(f"\nAlinhamento Whisper: {len(outcome.timings)} bloco(s) em {outcome.seconds:.0f} s "
                         f"({outcome.device or 'cache'}; {outcome.cached} do cache). Cenas: {c['ok']} firmes, "
                         f"{c['amarelo']} amarelas, {c['vermelho']} vermelhas, {c['estimado']} estimadas.")
            for name, why in outcome.skipped:
                lines.append(f"  • {name}: não alinhado ({why}); tempos estimados.")
            for vis, n, status, score in report.review[:10]:
                lines.append(f"  ! cena {n} ({vis}): {status}" + (f" {score}%" if score is not None else "") + " — revisar")
        if report.unresolved_files:
            lines.append(f"\n{len(report.unresolved_files)} arquivo(s) citado(s) não existem na biblioteca; "
                         "os clipes foram criados como pendentes (cinza/tracejado):\n  • " + "\n  • ".join(report.unresolved_files[:12])
                         + ("\n  • …" if len(report.unresolved_files) > 12 else ""))
        lines.extend("\n" + n for n in report.notes)
        QMessageBox.information(self, "Timeline gerada", "\n".join(lines))
        self.ctx.navigate.emit("timeline")

"""Executa transcrição + alinhamento em segundo plano, com progresso e cancelamento."""
from __future__ import annotations

from PySide6.QtCore import QEventLoop, QObject, Qt, QThread, Signal
from PySide6.QtWidgets import QProgressDialog

from core.alignment_service import align_result
from integrations import whisper


class _Worker(QObject):
    progress = Signal(int, int, str)
    finished = Signal(object)
    failed = Signal(str)

    def __init__(self, result, assets, cache_dir, model, device, models_dir) -> None:
        super().__init__()
        self.args = (result, assets, cache_dir)
        self.kw = dict(model=model, device=device, models_dir=models_dir)
        self._cancel = False

    def cancel(self) -> None:
        self._cancel = True

    def run(self) -> None:
        try:
            out = align_result(*self.args, progress=lambda i, n, l: self.progress.emit(i, n, l),
                               cancelled=lambda: self._cancel, **self.kw)
            self.finished.emit(out)
        except whisper.TranscriptionCancelled:
            self.failed.emit("cancelado")
        except Exception as e:  # noqa: BLE001
            self.failed.emit(str(e))


def run_alignment(parent, ctx, result) -> tuple:
    """Devolve (AlignmentOutcome | None, erro | None). erro == 'cancelado' quando o usuário cancela."""
    s = ctx.settings
    models_dir = whisper.find_models_dir(s.get("whisper_models_dir") or "")
    model = s.get("whisper_model") or "medium"
    note = ""
    if not whisper.model_downloaded(models_dir, model):
        note = f"\n(o modelo '{model}' será baixado na primeira vez)"
    dlg = QProgressDialog(f"Transcrevendo a narração com Whisper ({model})…{note}", "Cancelar", 0, 0, parent)
    dlg.setWindowTitle("Alinhando narração")
    dlg.setWindowModality(Qt.WindowModal)
    dlg.setMinimumDuration(0)
    dlg.setAutoClose(False)
    dlg.setAutoReset(False)
    dlg.setMinimumWidth(420)
    thread = QThread()
    worker = _Worker(result, ctx.project.assets, ctx.home / "cache" / "transcricoes", model,
                     s.get("whisper_device") or "auto", models_dir)
    worker.moveToThread(thread)
    loop = QEventLoop()
    state: dict = {}

    def on_progress(i: int, n: int, name: str) -> None:
        dlg.setMaximum(max(n, 1))
        dlg.setValue(i)
        if name:
            dlg.setLabelText(f"Transcrevendo e alinhando “{name}” ({i + 1}/{n})…{note}")

    worker.progress.connect(on_progress)
    worker.finished.connect(lambda o: (state.__setitem__("out", o), loop.quit()))
    worker.failed.connect(lambda m: (state.__setitem__("err", m), loop.quit()))
    dlg.canceled.connect(worker.cancel)
    thread.started.connect(worker.run)
    thread.start()
    dlg.show()
    loop.exec()
    thread.quit()
    thread.wait()
    dlg.canceled.disconnect(worker.cancel)
    dlg.close()
    return state.get("out"), state.get("err")

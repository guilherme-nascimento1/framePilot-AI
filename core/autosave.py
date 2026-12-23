"""Salvamento automático periódico. Só grava se houver alterações pendentes."""
from __future__ import annotations

from typing import Callable

from PySide6.QtCore import QObject, QTimer, Signal


class AutoSaver(QObject):
    saved = Signal()
    failed = Signal(str)

    def __init__(self, is_dirty: Callable[[], bool], save: Callable[[], None],
                 interval_seconds: int = 60, parent=None) -> None:
        super().__init__(parent)
        self._is_dirty = is_dirty
        self._save = save
        self._timer = QTimer(self)
        self._timer.timeout.connect(self.tick)
        self.set_interval(interval_seconds)

    def set_interval(self, seconds: int) -> None:
        seconds = int(seconds)
        if seconds <= 0:
            self._timer.stop()
            return
        self._timer.start(seconds * 1000)

    @property
    def active(self) -> bool:
        return self._timer.isActive()

    def tick(self) -> bool:
        """Salva se houver alterações. Devolve True se salvou."""
        if not self._is_dirty():
            return False
        try:
            self._save()
        except Exception as e:  # noqa: BLE001 — qualquer falha vira mensagem, nunca derruba o app
            self.failed.emit(str(e))
            return False
        self.saved.emit()
        return True

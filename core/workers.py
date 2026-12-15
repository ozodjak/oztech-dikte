"""Qt iş parçacığı yardımcıları."""
from __future__ import annotations

import logging
import traceback
from typing import Any, Callable

from PySide6.QtCore import QObject, QRunnable, Signal

log = logging.getLogger("dikte.workers")


class WorkerSignals(QObject):
    finished = Signal(object)
    error = Signal(str)
    progress = Signal(str)


class FunctionWorker(QRunnable):
    """Bir fonksiyonu QThreadPool içinde çalıştırır; sonucu sinyalle ana iş parçacığına yollar.

    `with_progress=True` ise fonksiyona `progress` adlı bir çağrılabilir anahtar kelime olarak verilir.
    """

    def __init__(self, fn: Callable[..., Any], *args: Any, with_progress: bool = False, **kwargs: Any) -> None:
        super().__init__()
        self.fn = fn
        self.args = args
        self.kwargs = kwargs
        self.with_progress = with_progress
        self.signals = WorkerSignals()
        self.setAutoDelete(True)

    def run(self) -> None:  # noqa: D401
        try:
            if self.with_progress:
                result = self.fn(*self.args, progress=self.signals.progress.emit, **self.kwargs)
            else:
                result = self.fn(*self.args, **self.kwargs)
        except Exception as exc:
            log.error("Arka plan görevi hata verdi: %s\n%s", exc, traceback.format_exc())
            self.signals.error.emit(str(exc) or exc.__class__.__name__)
        else:
            self.signals.finished.emit(result)

"""PDF oluşturmayı arayüzü dondurmadan ayrı bir iş parçacığında yürütür."""

from __future__ import annotations

import threading
from pathlib import Path

from PySide6.QtCore import QThread, Signal

from ..core.converter import ConversionCancelled, ConversionError, PageSource, convert
from ..core.layout import PdfOptions


def describe_error(exc: BaseException) -> str:
    if isinstance(exc, ConversionError):
        cause = exc.cause
        if isinstance(cause, OSError) and cause.strerror:
            reason = cause.strerror
        else:
            reason = str(cause) or type(cause).__name__
        return f"“{exc.path.name}” PDF'e eklenemedi.\n\n{reason}"
    if isinstance(exc, PermissionError):
        return ("PDF kaydedilemedi: dosyaya yazma izni yok.\n\n"
                "Dosya başka bir uygulamada (ör. PDF görüntüleyicide) açıksa kapatıp yeniden deneyin "
                "ya da başka bir konum seçin.")
    if isinstance(exc, OSError):
        return f"PDF kaydedilemedi.\n\n{exc.strerror or exc}"
    return f"Beklenmeyen bir hata oluştu.\n\n{exc}"


class ConvertWorker(QThread):
    progressed = Signal(int, int)
    succeeded = Signal(str)
    failed = Signal(str)
    cancelled = Signal()

    def __init__(self, pages: list[PageSource], output: Path, options: PdfOptions, parent=None) -> None:
        super().__init__(parent)
        self.pages = pages
        self.output = Path(output)
        self.options = options
        self._cancel = threading.Event()

    def cancel(self) -> None:
        self._cancel.set()

    def run(self) -> None:
        try:
            convert(self.pages, self.output, self.options,
                    progress=lambda done, total: self.progressed.emit(done, total),
                    is_cancelled=self._cancel.is_set)
        except ConversionCancelled:
            self.cancelled.emit()
        except Exception as exc:  # noqa: BLE001 - kullanıcıya gösterilir
            self.failed.emit(describe_error(exc))
        else:
            self.succeeded.emit(str(self.output))

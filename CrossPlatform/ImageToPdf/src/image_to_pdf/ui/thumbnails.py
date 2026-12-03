"""Küçük resimleri arka plan iş parçacıklarında üretir; arayüz yüzlerce görselde bile donmaz."""

from __future__ import annotations

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal
from PySide6.QtGui import QImage

from ..core.images import thumbnail

THUMB_SIZE = 320


def pil_to_qimage(image) -> QImage:
    rgba = image if image.mode == "RGBA" else image.convert("RGBA")
    data = rgba.tobytes("raw", "RGBA")
    return QImage(data, rgba.width, rgba.height, rgba.width * 4, QImage.Format.Format_RGBA8888).copy()


class _Job(QRunnable):
    def __init__(self, loader: ThumbnailLoader, key: int, path, frame: int) -> None:
        super().__init__()
        self._loader = loader
        self._key = key
        self._path = path
        self._frame = frame

    def run(self) -> None:
        try:
            image = pil_to_qimage(thumbnail(self._path, self._frame, THUMB_SIZE))
        except Exception:  # bozuk dosya: sayfa yine listede kalır, dönüştürme sırasında hata bildirilir
            image = QImage()
        self._loader.loaded.emit(self._key, image)


class ThumbnailLoader(QObject):
    """``request`` ile iş kuyruğa alınır; sonuç ``loaded(key, QImage)`` sinyaliyle ana iş parçacığına gelir."""

    loaded = Signal(int, QImage)

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._pool = QThreadPool(self)
        self._pool.setMaxThreadCount(max(2, min(4, QThreadPool.globalInstance().maxThreadCount())))

    def request(self, key: int, path, frame: int = 0) -> None:
        self._pool.start(_Job(self, key, path, frame))

    def wait(self, msecs: int = -1) -> bool:
        return self._pool.waitForDone(msecs)

    def clear(self) -> None:
        self._pool.clear()

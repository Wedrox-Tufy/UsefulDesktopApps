"""Sıralı görsel listesini tek bir PDF dosyasına dönüştürür."""

from __future__ import annotations

import os
import uuid
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

from .. import APP_DISPLAY_NAME, __version__
from .images import encode
from .layout import PdfOptions, layout_page
from .orientation import display_size, normalize_rotation, pdf_matrix, transform_for
from .pdf_writer import PdfWriter


@dataclass(frozen=True)
class PageSource:
    """PDF'in bir sayfası: hangi dosyanın hangi karesi, saat yönünde kaç derece döndürülmüş."""

    path: Path
    frame: int = 0
    rotation: int = 0


class ConversionError(Exception):
    def __init__(self, path: Path, cause: BaseException) -> None:
        super().__init__(f"{Path(path).name}: {cause}")
        self.path = Path(path)
        self.cause = cause


class ConversionCancelled(Exception):
    pass


def convert(
    pages: Sequence[PageSource],
    output: str | Path,
    options: PdfOptions,
    progress: Callable[[int, int], None] | None = None,
    is_cancelled: Callable[[], bool] | None = None,
) -> Path:
    """Sayfaları verilen sırayla PDF'e yazar.

    Önce aynı klasörde geçici bir dosyaya yazılır, başarıyla bitince hedefin yerine konur; böylece iptal ya da
    hata durumunda yarım PDF kalmaz ve var olan dosya bozulmaz.
    """
    if not pages:
        raise ValueError("Dönüştürülecek görsel yok")
    output = Path(output)
    temporary = output.with_name(f".{output.name}.{uuid.uuid4().hex[:8]}.tmp")
    total = len(pages)
    try:
        with open(temporary, "wb") as stream:
            writer = PdfWriter(stream)
            for index, page in enumerate(pages):
                if is_cancelled and is_cancelled():
                    raise ConversionCancelled()
                try:
                    image = encode(page.path, page.frame, options.quality)
                except Exception as exc:
                    raise ConversionError(page.path, exc) from exc
                transform = transform_for(image.exif_orientation, normalize_rotation(page.rotation))
                shown_w, shown_h = display_size(image.source_width, image.source_height, transform)
                placement = layout_page(shown_w, shown_h, image.dpi, options)
                matrix = pdf_matrix(transform, placement.x, placement.y, placement.width, placement.height)
                writer.add_image_page(image, placement, matrix)
                if progress:
                    progress(index + 1, total)
            writer.close(title=options.title, producer=f"{APP_DISPLAY_NAME} {__version__}")
        os.replace(temporary, output)
    except BaseException:
        temporary.unlink(missing_ok=True)
        raise
    return output

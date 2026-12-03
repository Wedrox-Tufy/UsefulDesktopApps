"""PDF sayfa seçenekleri ve görselin sayfaya yerleşimi (birim: PDF noktası, 1 pt = 1/72 inç)."""

from __future__ import annotations

from dataclasses import dataclass

MM = 72 / 25.4

# Sayfa boyutu: "image" görselin kendi boyutundadır; diğerleri dikey (genişlik, yükseklik) milimetre.
PAGE_IMAGE = "image"
PAGE_SIZES_MM: dict[str, tuple[float, float]] = {
    "A3": (297, 420),
    "A4": (210, 297),
    "A5": (148, 210),
    "Letter": (215.9, 279.4),
    "Legal": (215.9, 355.6),
}

ORIENTATION_AUTO = "auto"
ORIENTATION_PORTRAIT = "portrait"
ORIENTATION_LANDSCAPE = "landscape"
ORIENTATIONS = (ORIENTATION_AUTO, ORIENTATION_PORTRAIT, ORIENTATION_LANDSCAPE)

QUALITY_ORIGINAL = "original"
QUALITY_HIGH = "high"
QUALITY_SMALL = "small"
QUALITIES = (QUALITY_ORIGINAL, QUALITY_HIGH, QUALITY_SMALL)

DEFAULT_DPI = 96.0
# Acrobat ve birçok görüntüleyici 200 inçten (14400 pt) büyük sayfaları açamaz.
MAX_PAGE_POINTS = 14400.0


@dataclass(frozen=True)
class PdfOptions:
    page_size: str = "A4"
    orientation: str = ORIENTATION_AUTO
    margin_mm: float = 0.0
    quality: str = QUALITY_ORIGINAL
    title: str | None = None

    def __post_init__(self) -> None:
        if self.page_size != PAGE_IMAGE and self.page_size not in PAGE_SIZES_MM:
            raise ValueError(f"Bilinmeyen sayfa boyutu: {self.page_size}")
        if self.orientation not in ORIENTATIONS:
            raise ValueError(f"Bilinmeyen sayfa yönü: {self.orientation}")
        if self.quality not in QUALITIES:
            raise ValueError(f"Bilinmeyen kalite: {self.quality}")
        if not 0 <= self.margin_mm <= 100:
            raise ValueError(f"Kenar boşluğu 0-100 mm olmalı: {self.margin_mm}")


@dataclass(frozen=True)
class Placement:
    """Sayfa boyutu ve görselin sayfadaki dikdörtgeni (x, y sol alt köşe)."""

    page_width: float
    page_height: float
    x: float
    y: float
    width: float
    height: float


def usable_dpi(dpi: float | None) -> float:
    """Dosyadaki çözünürlük bilgisi makul değilse varsayılanı kullan."""
    if dpi is None or not 20 <= dpi <= 2400:
        return DEFAULT_DPI
    return float(dpi)


def paper_size(options: PdfOptions, image_width: float, image_height: float) -> tuple[float, float]:
    """Seçili kağıdın, yöne göre çevrilmiş boyutu (pt)."""
    w, h = (v * MM for v in PAGE_SIZES_MM[options.page_size])
    if options.orientation == ORIENTATION_LANDSCAPE:
        landscape = True
    elif options.orientation == ORIENTATION_PORTRAIT:
        landscape = False
    else:
        landscape = image_width > image_height
    return (h, w) if landscape else (w, h)


def layout_page(image_width: float, image_height: float, dpi: float | None, options: PdfOptions) -> Placement:
    """Görünen boyutu image_width × image_height piksel olan görselin sayfadaki yerini hesaplar.

    Sabit kağıt boyutlarında görsel en-boy oranı korunarak kenar boşlukları içine sığdırılır ve ortalanır.
    "Görsel boyutu" seçeneğinde sayfa, görselin çözünürlüğüne göre fiziksel boyutu + kenar boşluğu kadardır.
    """
    if image_width <= 0 or image_height <= 0:
        raise ValueError("Görsel boyutu sıfırdan büyük olmalı")
    margin = options.margin_mm * MM

    if options.page_size == PAGE_IMAGE:
        scale = 72.0 / usable_dpi(dpi)
        width, height = image_width * scale, image_height * scale
        largest = max(width, height) + 2 * margin
        if largest > MAX_PAGE_POINTS:
            shrink = (MAX_PAGE_POINTS - 2 * margin) / max(width, height)
            width, height = width * shrink, height * shrink
        return Placement(width + 2 * margin, height + 2 * margin, margin, margin, width, height)

    page_w, page_h = paper_size(options, image_width, image_height)
    # Kenar boşluğu sayfanın yarısını yiyemez; en az 1/10'u görsele kalsın.
    margin = min(margin, min(page_w, page_h) * 0.45)
    avail_w, avail_h = page_w - 2 * margin, page_h - 2 * margin
    scale = min(avail_w / image_width, avail_h / image_height)
    width, height = image_width * scale, image_height * scale
    return Placement(page_w, page_h, (page_w - width) / 2, (page_h - height) / 2, width, height)

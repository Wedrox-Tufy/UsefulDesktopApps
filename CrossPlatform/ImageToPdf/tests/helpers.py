"""Testler için görsel üretme ve PDF'i render edip karşılaştırma yardımcıları."""

from __future__ import annotations

from pathlib import Path

import pypdfium2 as pdfium
from PIL import Image

RED, GREEN, BLUE, YELLOW = (255, 0, 0), (0, 200, 0), (0, 0, 255), (255, 255, 0)
QUADRANTS = (RED, GREEN, BLUE, YELLOW)  # sol üst, sağ üst, sol alt, sağ alt


def quadrant_image(width: int = 200, height: int = 100, mode: str = "RGB") -> Image.Image:
    """Dört çeyreği farklı renkte görsel: yön/ayna hatalarını kolayca yakalar."""
    image = Image.new("RGB", (width, height))
    for i, color in enumerate(QUADRANTS):
        x, y = (i % 2) * width // 2, (i // 2) * height // 2
        image.paste(color, (x, y, x + width // 2, y + height // 2))
    return image.convert(mode) if mode != "RGB" else image


def corners(image: Image.Image) -> list[tuple[int, int, int]]:
    """Dört çeyreğin ortasındaki renkler."""
    image = image.convert("RGB")
    w, h = image.size
    return [image.getpixel((int(w * fx), int(h * fy))) for fx, fy in ((.25, .25), (.75, .25), (.25, .75), (.75, .75))]


def close(a, b, tolerance: int = 40) -> bool:
    return all(abs(x - y) <= tolerance for x, y in zip(a, b))


def same_corners(a: Image.Image, b: Image.Image, tolerance: int = 40) -> bool:
    return all(close(x, y, tolerance) for x, y in zip(corners(a), corners(b)))


def render_pages(pdf: Path, scale: float = 1.0) -> list[Image.Image]:
    document = pdfium.PdfDocument(str(pdf))
    try:
        return [document[i].render(scale=scale).to_pil().convert("RGB") for i in range(len(document))]
    finally:
        document.close()


def page_sizes(pdf: Path) -> list[tuple[float, float]]:
    document = pdfium.PdfDocument(str(pdf))
    try:
        return [tuple(round(v, 2) for v in document[i].get_size()) for i in range(len(document))]
    finally:
        document.close()


def crop_to_content(image: Image.Image) -> Image.Image:
    """Beyaz kenar boşluklarını kırpar."""
    background = Image.new("RGB", image.size, (255, 255, 255))
    from PIL import ImageChops

    diff = ImageChops.difference(image, background).convert("L").point(lambda v: 255 if v > 30 else 0)
    box = diff.getbbox()
    return image.crop(box) if box else image


def save_with_orientation(image: Image.Image, path: Path, orientation: int, **kwargs) -> Path:
    exif = Image.Exif()
    exif[0x0112] = orientation
    image.save(path, exif=exif.tobytes(), **kwargs)
    return path

"""Görsel dosyalarını okuma ve PDF'e gömülecek biçime dönüştürme (Pillow)."""

from __future__ import annotations

import io
import struct
import warnings
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageOps, features

from .layout import QUALITY_HIGH, QUALITY_ORIGINAL, QUALITY_SMALL

try:  # iPhone fotoğrafları (HEIC/HEIF). Paket yoksa bu biçimler desteklenmez.
    from pillow_heif import register_heif_opener

    register_heif_opener()
    HEIF_SUPPORTED = True
except Exception:  # pragma: no cover - isteğe bağlı bağımlılık
    HEIF_SUPPORTED = False

# Taranmış büyük belgeler için Pillow'un "decompression bomb" sınırını yükselt (~600 MP).
Image.MAX_IMAGE_PIXELS = 600_000_000
warnings.simplefilter("ignore", Image.DecompressionBombWarning)

EXIF_ORIENTATION = 0x0112

# Sıkıştırma seçenekleri: (en uzun kenar sınırı, JPEG kalitesi)
QUALITY_SETTINGS = {
    QUALITY_HIGH: (3000, 88),
    QUALITY_SMALL: (1600, 72),
}
# "Orijinal" kalitede zaten kayıplı olan ama PDF'e doğrudan gömülemeyen biçimler bu kaliteyle JPEG'e çevrilir.
LOSSY_REENCODE_QUALITY = 95
LOSSY_FORMATS = {"HEIF", "AVIF", "MPO"}

_BASE_EXTENSIONS = {".jpg", ".jpeg", ".jpe", ".jfif", ".png", ".bmp", ".dib", ".gif", ".tif", ".tiff", ".webp"}


def supported_extensions() -> frozenset[str]:
    extensions = set(_BASE_EXTENSIONS)
    if HEIF_SUPPORTED:
        extensions |= {".heic", ".heif"}
    if features.check("avif"):
        extensions.add(".avif")
    return frozenset(extensions)


SUPPORTED_EXTENSIONS = supported_extensions()


@dataclass(frozen=True)
class PageInfo:
    """Bir PDF sayfasına dönüşecek görsel (çok sayfalı TIFF'te her sayfa ayrı bir ``PageInfo``)."""

    path: Path
    frame: int
    width: int          # dosyada saklanan piksel boyutu (EXIF yönü uygulanmadan)
    height: int
    exif_orientation: int
    dpi: float | None
    format: str
    frame_count: int = 1


@dataclass(frozen=True)
class EncodedImage:
    """PDF görsel nesnesi olarak yazılmaya hazır veri."""

    width: int                   # gömülen pikseller
    height: int
    color_space: str             # DeviceGray / DeviceRGB / DeviceCMYK
    bits_per_component: int
    filter: str                  # DCTDecode / FlateDecode
    data: bytes
    decode: tuple[int, ...] | None = None
    decode_parms: dict | None = None
    source_width: int = 0        # küçültmeden önceki boyut (sayfa yerleşimi buna göre yapılır)
    source_height: int = 0
    exif_orientation: int = 1
    dpi: float | None = None


class UnsupportedImageError(Exception):
    pass


def _exif_orientation(im: Image.Image) -> int:
    try:
        value = int(im.getexif().get(EXIF_ORIENTATION, 1))
    except Exception:
        return 1
    return value if 1 <= value <= 8 else 1


def _dpi(im: Image.Image) -> float | None:
    dpi = im.info.get("dpi")
    try:
        if dpi and float(dpi[0]) > 0:
            return float(dpi[0])
    except (TypeError, ValueError, IndexError):
        pass
    return None


def _frame_count(im: Image.Image) -> int:
    # Yalnızca TIFF'in sayfaları ayrı sayfa olur; animasyonlu GIF/WebP'de ilk kare kullanılır.
    if im.format == "TIFF":
        return max(1, int(getattr(im, "n_frames", 1)))
    return 1


def open_image(path: Path) -> Image.Image:
    try:
        return Image.open(path)
    except (Image.UnidentifiedImageError, Image.DecompressionBombError) as exc:
        raise UnsupportedImageError(f"Görsel okunamadı: {path.name}") from exc


def probe(path: str | Path) -> list[PageInfo]:
    """Dosyanın başlığını okuyup her sayfası için bilgi döndürür (pikselleri çözmez)."""
    path = Path(path)
    with open_image(path) as im:
        count = _frame_count(im)
        pages = []
        for frame in range(count):
            if frame:
                im.seek(frame)
            pages.append(PageInfo(path, frame, im.width, im.height, _exif_orientation(im), _dpi(im),
                                  im.format or "", count))
        return pages


def _webp_is_lossless(path: Path) -> bool:
    with open(path, "rb") as fh:
        head = fh.read(4096)
    return b"VP8L" in head and b"VP8 " not in head


def _flatten(im: Image.Image) -> Image.Image:
    """Görseli PDF'in doğrudan desteklediği bir moda ('1', 'L', 'RGB') çevirir; saydamlık beyaz zemine oturur."""
    if im.mode in ("1", "L", "RGB"):
        return im
    if im.mode.startswith("I;16") or im.mode in ("I", "F"):
        return im.convert("I").point(lambda v: v / 256).convert("L")
    if im.mode == "P" and "transparency" in im.info:
        im = im.convert("RGBA")
    if im.mode in ("LA", "La"):
        im = im.convert("RGBA")
    if im.mode in ("RGBA", "RGBa", "PA"):
        rgba = im.convert("RGBA")
        background = Image.new("RGB", rgba.size, (255, 255, 255))
        background.paste(rgba, mask=rgba.getchannel("A"))
        return background
    return im.convert("RGB")


def _png_idat(im: Image.Image) -> tuple[bytes, int]:
    """Pillow'a PNG yazdırıp sıkıştırılmış piksel verisini (IDAT) alır; PDF'te PNG öngörücüsüyle çözülür."""
    buffer = io.BytesIO()
    im.save(buffer, "PNG", compress_level=6)
    raw = buffer.getvalue()
    pos, idat, bits = 8, [], 8
    while pos < len(raw):
        length, kind = struct.unpack(">I4s", raw[pos:pos + 8])
        chunk = raw[pos + 8:pos + 8 + length]
        if kind == b"IHDR":
            bits = chunk[8]
            if chunk[12] != 0:  # pragma: no cover - Pillow varsayılanı taramasızdır
                raise ValueError("Taramalı (interlaced) PNG beklenmiyordu")
        elif kind == b"IDAT":
            idat.append(chunk)
        pos += 12 + length
    return b"".join(idat), bits


def _encode_flate(im: Image.Image) -> tuple[str, int, str, bytes, dict]:
    data, bits = _png_idat(im)
    colors = 3 if im.mode == "RGB" else 1
    parms = {"Predictor": 15, "Colors": colors, "BitsPerComponent": bits, "Columns": im.width}
    return ("DeviceRGB" if colors == 3 else "DeviceGray"), bits, "FlateDecode", data, parms


def _encode_jpeg(im: Image.Image, quality: int) -> tuple[str, int, str, bytes, None]:
    if im.mode == "1":
        im = im.convert("L")
    buffer = io.BytesIO()
    im.save(buffer, "JPEG", quality=quality, optimize=True, subsampling=0 if quality >= 90 else 2)
    return ("DeviceRGB" if im.mode == "RGB" else "DeviceGray"), 8, "DCTDecode", buffer.getvalue(), None


def encode(path: str | Path, frame: int = 0, quality: str = QUALITY_ORIGINAL) -> EncodedImage:
    """Görseli okuyup PDF'e gömülecek veriyi üretir.

    * Orijinal kalite: JPEG dosyaları hiç değiştirilmeden (kayıpsız) gömülür; PNG/TIFF/BMP/GIF gibi kayıpsız
      biçimler kayıpsız (Flate) sıkıştırılır; HEIC gibi kayıplı ama gömülemeyen biçimler yüksek kaliteli JPEG olur.
    * Yüksek / Küçük dosya: Görsel en uzun kenar sınırına küçültülür ve JPEG olarak yeniden sıkıştırılır.

    EXIF yönü uygulanmaz; döndürme PDF dönüşüm matrisiyle yapılır (bkz. ``orientation``).
    """
    path = Path(path)
    with open_image(path) as im:
        if frame:
            im.seek(frame)
        orientation = _exif_orientation(im)
        dpi = _dpi(im)
        fmt = im.format or ""
        source_size = im.size
        common = dict(source_width=source_size[0], source_height=source_size[1],
                      exif_orientation=orientation, dpi=dpi)

        if quality == QUALITY_ORIGINAL and fmt == "JPEG" and im.mode in ("L", "RGB", "CMYK"):
            color_space = {"L": "DeviceGray", "RGB": "DeviceRGB", "CMYK": "DeviceCMYK"}[im.mode]
            # Adobe uygulamalarının CMYK JPEG'leri ters (negatif) saklanır.
            decode = (1, 0, 1, 0, 1, 0, 1, 0) if im.mode == "CMYK" and "adobe" in im.info else None
            return EncodedImage(im.width, im.height, color_space, 8, "DCTDecode", path.read_bytes(),
                                decode=decode, **common)

        if quality in QUALITY_SETTINGS:
            max_side, jpeg_quality = QUALITY_SETTINGS[quality]
            if fmt == "JPEG" and max(im.size) > max_side:
                im.draft(im.mode if im.mode in ("L", "RGB") else "RGB", (max_side, max_side))
            pixels = _flatten(im)
            if max(pixels.size) > max_side:
                pixels.thumbnail((max_side, max_side), Image.Resampling.LANCZOS)
            if pixels.mode == "1":
                encoded = _encode_flate(pixels)
            else:
                encoded = _encode_jpeg(pixels, jpeg_quality)
        else:
            pixels = _flatten(im)
            lossy = fmt in LOSSY_FORMATS or (fmt == "WEBP" and not _webp_is_lossless(path)) or fmt == "JPEG"
            if lossy and pixels.mode != "1":
                encoded = _encode_jpeg(pixels, LOSSY_REENCODE_QUALITY)
            else:
                encoded = _encode_flate(pixels)

        color_space, bits, filter_name, data, parms = encoded
        return EncodedImage(pixels.width, pixels.height, color_space, bits, filter_name, data,
                            decode_parms=parms, **common)


def thumbnail(path: str | Path, frame: int = 0, size: int = 320) -> Image.Image:
    """Önizleme için EXIF yönü uygulanmış, RGBA küçük görsel."""
    with open_image(Path(path)) as im:
        if frame:
            im.seek(frame)
        if im.format == "JPEG":
            im.draft("RGB", (size * 2, size * 2))
        oriented = ImageOps.exif_transpose(im)
        if oriented.mode.startswith("I;16") or oriented.mode in ("I", "F"):
            oriented = _flatten(oriented)
        small = oriented.convert("RGBA") if oriented.mode != "RGBA" else oriented.copy()
        small.thumbnail((size, size), Image.Resampling.LANCZOS)
        return small

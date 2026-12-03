from pathlib import Path

import pytest
from PIL import Image

from image_to_pdf.core import images
from image_to_pdf.core.files import expand_paths, natural_key, probe_all
from image_to_pdf.core.images import (
    HEIF_SUPPORTED,
    SUPPORTED_EXTENSIONS,
    UnsupportedImageError,
    encode,
    probe,
    thumbnail,
)

from ..helpers import save_with_orientation


def test_probe_reads_size_orientation_and_dpi(tmp_path, quad):
    path = save_with_orientation(quad(200, 100), tmp_path / "a.jpg", 6, dpi=(300, 300))
    [info] = probe(path)
    assert (info.width, info.height, info.exif_orientation, info.format) == (200, 100, 6, "JPEG")
    assert info.dpi == pytest.approx(300)
    assert info.frame_count == 1


def test_probe_expands_multipage_tiff(tmp_path, quad):
    path = tmp_path / "scan.tiff"
    first = quad(100, 50)
    first.save(path, save_all=True, append_images=[quad(60, 80), quad(30, 30)])
    pages = probe(path)
    assert [(p.frame, p.width, p.height, p.frame_count) for p in pages] == [
        (0, 100, 50, 3), (1, 60, 80, 3), (2, 30, 30, 3)]


def test_animated_gif_is_a_single_page(tmp_path, quad):
    path = tmp_path / "anim.gif"
    quad().save(path, save_all=True, append_images=[quad(), quad()])
    assert len(probe(path)) == 1


def test_probe_rejects_non_images(tmp_path):
    path = tmp_path / "fake.jpg"
    path.write_text("bu bir görsel değil", encoding="utf-8")
    with pytest.raises(UnsupportedImageError):
        probe(path)


def test_original_jpeg_is_embedded_byte_for_byte(tmp_path, quad):
    path = tmp_path / "a.jpg"
    quad().save(path, quality=90)
    encoded = encode(path)
    assert encoded.filter == "DCTDecode"
    assert encoded.data == path.read_bytes()
    assert encoded.color_space == "DeviceRGB"


def test_grayscale_and_cmyk_jpeg_passthrough(tmp_path, quad):
    gray = tmp_path / "g.jpg"
    quad(mode="L").save(gray)
    assert encode(gray).color_space == "DeviceGray"
    cmyk = tmp_path / "c.jpg"
    quad(mode="CMYK").save(cmyk)
    assert encode(cmyk).color_space == "DeviceCMYK"


def test_png_is_lossless_with_png_predictor(tmp_path, quad):
    path = tmp_path / "a.png"
    quad().save(path)
    encoded = encode(path)
    assert encoded.filter == "FlateDecode"
    assert encoded.decode_parms == {"Predictor": 15, "Colors": 3, "BitsPerComponent": 8, "Columns": 200}


def test_bilevel_image_stays_one_bit(tmp_path):
    path = tmp_path / "scan.png"
    Image.new("1", (64, 32), 1).save(path)
    encoded = encode(path)
    assert (encoded.color_space, encoded.bits_per_component) == ("DeviceGray", 1)


@pytest.mark.parametrize("quality, limit", [("high", 3000), ("small", 1600)])
def test_compressed_qualities_downscale_and_use_jpeg(tmp_path, quality, limit):
    path = tmp_path / "big.png"
    Image.new("RGB", (4000, 2000), (10, 120, 200)).save(path)
    encoded = encode(path, quality=quality)
    assert encoded.filter == "DCTDecode"
    assert max(encoded.width, encoded.height) == limit
    # Sayfa yerleşimi orijinal boyuta göre yapılır
    assert (encoded.source_width, encoded.source_height) == (4000, 2000)


def test_compressed_quality_never_upscales(tmp_path, quad):
    path = tmp_path / "small.jpg"
    quad(300, 200).save(path)
    encoded = encode(path, quality="small")
    assert (encoded.width, encoded.height) == (300, 200)


def test_lossy_webp_becomes_jpeg_and_lossless_webp_stays_lossless(tmp_path, quad):
    lossy = tmp_path / "lossy.webp"
    quad().save(lossy, quality=80)
    assert encode(lossy).filter == "DCTDecode"
    lossless = tmp_path / "lossless.webp"
    quad().save(lossless, lossless=True)
    assert encode(lossless).filter == "FlateDecode"


@pytest.mark.parametrize("mode", ["RGBA", "LA", "P", "I;16", "I", "CMYK", "1"])
def test_unusual_modes_are_encoded(tmp_path, quad, mode):
    path = tmp_path / f"m.{'tiff' if mode in ('CMYK', 'I') else 'png'}"
    image = quad()
    if mode == "I;16":
        image = image.convert("L").point(lambda v: v * 256, "I").convert("I;16")
    else:
        image = image.convert(mode)
    image.save(path)
    encoded = encode(path)
    assert encoded.width == 200
    assert encoded.color_space in ("DeviceGray", "DeviceRGB")


@pytest.mark.skipif(not HEIF_SUPPORTED, reason="pillow-heif kurulu değil")
def test_heic_is_supported(tmp_path, quad):
    path = tmp_path / "photo.heic"
    quad().save(path, quality=90)
    [info] = probe(path)
    assert info.format == "HEIF"
    assert encode(path).filter == "DCTDecode"
    assert ".heic" in SUPPORTED_EXTENSIONS


def test_thumbnail_applies_exif_orientation(tmp_path, quad):
    path = save_with_orientation(quad(200, 100), tmp_path / "a.jpg", 6)
    thumb = thumbnail(path, size=64)
    assert thumb.size == (32, 64)
    assert thumb.mode == "RGBA"


# --- Dosya listeleri ---

def test_natural_key_orders_numbers_numerically():
    names = ["img10.jpg", "IMG2.jpg", "img1.jpg", "b.jpg", "img2b.jpg"]
    assert sorted(names, key=natural_key) == ["b.jpg", "img1.jpg", "IMG2.jpg", "img2b.jpg", "img10.jpg"]


def test_expand_paths_keeps_file_order_and_expands_folders(tmp_path, quad):
    folder = tmp_path / "klasör"
    folder.mkdir()
    for name in ("s10.png", "s2.png", "s1.png", "not.txt", ".hidden.png"):
        (folder / name).write_bytes(b"")
    (folder / "alt").mkdir()
    single = tmp_path / "z.jpg"
    single.write_bytes(b"")
    result = expand_paths([single, folder, tmp_path / "yok.jpg"])
    assert [p.name for p in result] == ["z.jpg", "s1.png", "s2.png", "s10.png"]


def test_probe_all_reports_failures(tmp_path, quad):
    good = tmp_path / "good.png"
    quad().save(good)
    bad = tmp_path / "bad.png"
    bad.write_bytes(b"\x89PNG broken")
    result = probe_all([good, bad])
    assert [p.path for p in result.pages] == [good]
    assert result.failed == [bad]


def test_supported_extensions_cover_common_formats():
    assert {".jpg", ".jpeg", ".png", ".bmp", ".gif", ".tif", ".tiff", ".webp"} <= SUPPORTED_EXTENSIONS
    assert all(ext.startswith(".") and ext == ext.lower() for ext in SUPPORTED_EXTENSIONS)


def test_module_raises_pixel_limit_for_large_scans():
    assert images.Image.MAX_IMAGE_PIXELS >= 500_000_000
    assert Path(images.__file__).exists()

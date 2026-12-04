import io
import re

import pytest
from PIL import Image, ImageOps

from image_to_pdf.app import main
from image_to_pdf.core.converter import ConversionCancelled, ConversionError, PageSource, convert
from image_to_pdf.core.layout import MM, PdfOptions
from image_to_pdf.core.pdf_writer import Name, PdfWriter, Ref, pdf_date, serialize

from ..helpers import (
    BLUE,
    GREEN,
    RED,
    close,
    corners,
    crop_to_content,
    page_sizes,
    render_pages,
    same_corners,
    save_with_orientation,
)

# --- PDF yazıcı ---

def test_serialize_values():
    assert serialize({"Type": Name("Page"), "Kids": [Ref(3), 1.5, 2]}) == b"<< /Type /Page /Kids [3 0 R 1.5 2] >>"
    assert serialize("a(b)\\") == b"(a\\(b\\)\\\\)"
    assert serialize("Görseller") == b"<FEFF" + "Görseller".encode("utf-16-be").hex().upper().encode() + b">"
    assert serialize(0.1234567) == b"0.1235"
    assert serialize(-0.00001) == b"0"


def test_pdf_date_format():
    from datetime import datetime, timedelta, timezone

    stamp = pdf_date(datetime(2026, 1, 2, 3, 4, 5, tzinfo=timezone(timedelta(hours=3))))
    assert re.fullmatch(r"D:\d{14}[+-]\d\d'\d\d'", stamp)


def test_writer_requires_a_page():
    with pytest.raises(ValueError):
        PdfWriter(io.BytesIO()).close()


def test_xref_offsets_point_at_objects(tmp_path, quad):
    path = tmp_path / "a.png"
    quad().save(path)
    out = convert([PageSource(path), PageSource(path)], tmp_path / "x.pdf", PdfOptions(title="Başlık"))
    data = out.read_bytes()
    xref_at = int(data.rsplit(b"startxref\n", 1)[1].split(b"\n")[0])
    lines = data[xref_at:].split(b"\n")
    count = int(lines[1].split()[1])
    for number in range(1, count):
        offset = int(lines[2 + number].split()[0])
        assert data[offset:].startswith(f"{number} 0 obj".encode())


# --- Dönüştürme (render ederek doğrulama) ---

@pytest.mark.parametrize("quality", ["original", "small"])
@pytest.mark.parametrize("orientation", range(1, 9))
@pytest.mark.parametrize("rotation", [0, 90, 180, 270])
def test_orientation_matches_what_photo_viewers_show(tmp_path, quad, quality, orientation, rotation):
    path = save_with_orientation(quad(200, 100), tmp_path / "a.jpg", orientation, quality=95)
    out = convert([PageSource(path, 0, rotation)], tmp_path / "o.pdf", PdfOptions(page_size="image", quality=quality))
    [page] = render_pages(out)
    expected = ImageOps.exif_transpose(Image.open(path)).rotate(-rotation, expand=True)
    assert same_corners(page, expected)
    assert page.width / page.height == pytest.approx(expected.width / expected.height, rel=0.05)


def test_pages_follow_the_given_order(tmp_path):
    paths = []
    for name, color in (("1.png", RED), ("2.jpg", GREEN), ("3.bmp", BLUE)):
        path = tmp_path / name
        Image.new("RGB", (40, 60), color).save(path)
        paths.append(path)
    order = [paths[2], paths[0], paths[1], paths[0]]
    out = convert([PageSource(p) for p in order], tmp_path / "o.pdf", PdfOptions(page_size="A4"))
    colors = [corners(page)[0] for page in render_pages(out, scale=0.2)]
    assert all(close(c, e) for c, e in zip(colors, (BLUE, RED, GREEN, RED)))
    assert len(colors) == 4


def test_png_content_is_pixel_exact(tmp_path, quad):
    path = tmp_path / "a.png"
    quad(200, 100).save(path)
    out = convert([PageSource(path)], tmp_path / "o.pdf", PdfOptions(page_size="image"))
    # 96 dpi → 200 px = 150 pt; 4/3 ölçekle render etmek 1:1 piksel verir
    [page] = render_pages(out, scale=96 / 72)
    assert page.size == (200, 100)
    assert corners(page) == corners(quad(200, 100))


def test_transparency_is_composited_onto_white(tmp_path):
    path = tmp_path / "t.png"
    Image.new("RGBA", (50, 50), (255, 0, 0, 0)).save(path)
    out = convert([PageSource(path)], tmp_path / "o.pdf", PdfOptions(page_size="image"))
    [page] = render_pages(out)
    assert corners(page)[0] == (255, 255, 255)


def test_cmyk_jpeg_colors_are_preserved(tmp_path):
    path = tmp_path / "c.jpg"
    Image.new("RGB", (40, 40), RED).convert("CMYK").save(path)
    out = convert([PageSource(path)], tmp_path / "o.pdf", PdfOptions(page_size="image"))
    assert close(corners(render_pages(out)[0])[0], RED, 60)


def test_paper_size_margins_and_auto_orientation(tmp_path, quad):
    tall, wide = tmp_path / "tall.png", tmp_path / "wide.png"
    quad(100, 200).save(tall)
    quad(300, 100).save(wide)
    out = convert([PageSource(tall), PageSource(wide)], tmp_path / "o.pdf",
                  PdfOptions(page_size="A4", margin_mm=20))
    portrait, landscape = page_sizes(out)
    assert portrait == pytest.approx((210 * MM, 297 * MM), abs=0.1)
    assert landscape == pytest.approx((297 * MM, 210 * MM), abs=0.1)
    pages = render_pages(out, scale=0.5)
    content = crop_to_content(pages[1])
    # 20 mm kenar boşluğu: görsel sayfa genişliğinin (297 - 40) / 297'si kadar
    assert content.width / pages[1].width == pytest.approx(257 / 297, abs=0.02)


def test_multipage_tiff_frames(tmp_path):
    path = tmp_path / "scan.tif"
    Image.new("RGB", (30, 30), RED).save(path, save_all=True, append_images=[Image.new("RGB", (30, 30), BLUE)])
    out = convert([PageSource(path, 1), PageSource(path, 0)], tmp_path / "o.pdf", PdfOptions(page_size="image"))
    first, second = render_pages(out)
    assert close(corners(first)[0], BLUE) and close(corners(second)[0], RED)


def test_metadata(tmp_path, quad):
    import pypdfium2 as pdfium

    path = tmp_path / "a.png"
    quad().save(path)
    out = convert([PageSource(path)], tmp_path / "o.pdf", PdfOptions(title="Kimlik kartı"))
    meta = pdfium.PdfDocument(str(out)).get_metadata_dict()
    assert meta["Title"] == "Kimlik kartı"
    assert meta["Producer"].startswith("Image to PDF")


def test_progress_is_reported(tmp_path, quad):
    path = tmp_path / "a.png"
    quad().save(path)
    calls = []
    convert([PageSource(path)] * 3, tmp_path / "o.pdf", PdfOptions(), progress=lambda d, t: calls.append((d, t)))
    assert calls == [(1, 3), (2, 3), (3, 3)]


def test_cancel_keeps_existing_file_and_leaves_no_temp(tmp_path, quad):
    path = tmp_path / "a.png"
    quad().save(path)
    target = tmp_path / "o.pdf"
    target.write_bytes(b"eski")
    seen = []

    def cancelled() -> bool:
        seen.append(1)
        return len(seen) > 1

    with pytest.raises(ConversionCancelled):
        convert([PageSource(path)] * 3, target, PdfOptions(), is_cancelled=cancelled)
    assert target.read_bytes() == b"eski"
    assert sorted(p.name for p in tmp_path.iterdir()) == ["a.png", "o.pdf"]


def test_broken_file_names_the_culprit(tmp_path, quad):
    good = tmp_path / "a.png"
    quad().save(good)
    bad = tmp_path / "bozuk.jpg"
    bad.write_bytes(b"\xff\xd8\xff garbage")
    with pytest.raises(ConversionError) as info:
        convert([PageSource(good), PageSource(bad)], tmp_path / "o.pdf", PdfOptions())
    assert info.value.path == bad
    assert not (tmp_path / "o.pdf").exists()
    assert sorted(p.name for p in tmp_path.iterdir()) == ["a.png", "bozuk.jpg"]


def test_empty_page_list_is_rejected(tmp_path):
    with pytest.raises(ValueError):
        convert([], tmp_path / "o.pdf", PdfOptions())


# --- Komut satırı ---

def test_cli_converts_in_given_order(tmp_path, capsys):
    paths = []
    for name, color in (("b.png", RED), ("a.png", BLUE)):
        Image.new("RGB", (20, 20), color).save(tmp_path / name)
        paths.append(str(tmp_path / name))
    (tmp_path / "not.png").write_text("x")
    out = tmp_path / "çıktı.pdf"
    code = main([*paths, str(tmp_path / "not.png"), "-o", str(out), "--page-size", "A5", "--margin", "5"])
    assert code == 0
    assert "Atlandı" in capsys.readouterr().err
    colors = [corners(p)[0] for p in render_pages(out, scale=0.2)]
    assert close(colors[0], RED) and close(colors[1], BLUE)


def test_cli_without_images_fails(tmp_path):
    assert main([str(tmp_path), "-o", str(tmp_path / "o.pdf")]) == 2


# --- Açılış dosyaları (macOS çift ekleme) ve çıktı kodlaması ---

def test_launch_filter_swallows_one_open_event_per_argument(tmp_path):
    import os

    from image_to_pdf.app import LaunchFileFilter

    real = tmp_path / "gerçek"
    real.mkdir()
    image = real / "a.jpg"
    image.write_bytes(b"")
    link = tmp_path / "bağlantı"  # macOS'ta /var → /private/var gibi
    try:
        os.symlink(real, link, target_is_directory=True)
    except (OSError, NotImplementedError):
        link = real
    filt = LaunchFileFilter([str(link / "a.jpg"), str(image)], now=0)
    assert filt.accept(str(image), now=1) is False
    assert filt.accept(str(link / "a.jpg"), now=1) is False
    assert filt.accept(str(image), now=1) is True  # üçüncü açma gerçek bir istek
    assert filt.accept(str(tmp_path / "b.jpg"), now=1) is True


def test_launch_filter_expires():
    from image_to_pdf.app import LaunchFileFilter

    filt = LaunchFileFilter(["x.jpg"], now=0, window=10)
    assert filt.accept("x.jpg", now=11) is True


def test_cli_survives_non_utf8_output(tmp_path):
    import os
    import subprocess
    import sys
    from pathlib import Path

    Image.new("RGB", (20, 20), RED).save(tmp_path / "ğ.png")
    env = {**os.environ, "PYTHONIOENCODING": "cp1252",
           "PYTHONPATH": str(Path(__file__).resolve().parents[2] / "src")}
    result = subprocess.run([sys.executable, "-m", "image_to_pdf", str(tmp_path / "ğ.png"), "-o",
                             str(tmp_path / "çıktı.pdf")], env=env, capture_output=True, timeout=60)
    assert result.returncode == 0, result.stderr
    assert (tmp_path / "çıktı.pdf").exists()

"""Paketlenmiş uygulamayı gerçek görsellerle çalıştırıp ürettiği PDF'leri doğrular (CI).

Kullanım: python scripts/smoke_test.py <uygulama çalıştırılabilir dosyası>
"""

from __future__ import annotations

import subprocess
import sys
import tempfile
from pathlib import Path

import pypdfium2 as pdfium
from PIL import Image


def make_images(folder: Path) -> list[Path]:
    paths = []
    photo = Image.new("RGB", (1200, 800), (220, 40, 40))
    exif = Image.Exif()
    exif[0x0112] = 6  # telefon fotoğrafı gibi: 90° döndürülerek gösterilmeli
    path = folder / "1 foto.jpg"
    photo.save(path, exif=exif.tobytes(), quality=90)
    paths.append(path)
    path = folder / "2 ekran.png"
    Image.new("RGBA", (640, 480), (40, 40, 220, 200)).save(path)
    paths.append(path)
    try:
        from pillow_heif import register_heif_opener

        register_heif_opener()
        path = folder / "3 iphone.heic"
        Image.new("RGB", (400, 600), (40, 180, 40)).save(path)
        paths.append(path)
    except ImportError:
        print("! pillow-heif yok; HEIC denenmedi")
    path = folder / "4 tarama.tiff"
    Image.new("L", (300, 400), 128).save(path, save_all=True, append_images=[Image.new("L", (300, 400), 30)])
    paths.append(path)
    return paths


def check_pdf(pdf: Path, expected_pages: int) -> None:
    document = pdfium.PdfDocument(str(pdf))
    pages = len(document)
    assert pages == expected_pages, f"{pdf.name}: {pages} sayfa, beklenen {expected_pages}"
    width, height = document[0].get_size()
    assert height > width, "EXIF yönü uygulanmadı: ilk sayfa dikey olmalıydı"
    pixel = document[0].render(scale=0.2).to_pil().convert("RGB").getpixel((60, 84))
    assert pixel[0] > 150 and pixel[1] < 100, f"ilk sayfanın rengi beklenmedik: {pixel}"
    document.close()
    print(f"✓ {pdf.name}: {pages} sayfa")


def run(cmd: list[str]) -> None:
    print("+", " ".join(cmd), flush=True)
    completed = subprocess.run(cmd, timeout=120, capture_output=True, encoding="utf-8", errors="replace")
    print(completed.stdout, completed.stderr, sep="\n")
    if completed.returncode != 0:
        raise SystemExit(f"Uygulama {completed.returncode} koduyla çıktı")


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="replace")  # Windows CI'da çıktı cp1252 olabilir
    executable = str(Path(sys.argv[1]).resolve())
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        images = make_images(folder)
        expected = len(images) + 1  # TIFF iki sayfalı
        cli_pdf = folder / "komut satırı.pdf"
        run([executable, *map(str, images), "-o", str(cli_pdf), "--page-size", "A4", "--quality", "high"])
        check_pdf(cli_pdf, expected)
        gui_pdf = folder / "arayüz.pdf"
        run([executable, "--smoke-test", "-o", str(gui_pdf), *map(str, images)])
        check_pdf(gui_pdf, expected)
    print("Duman testi başarılı")
    return 0


if __name__ == "__main__":
    sys.exit(main())

"""Uygulama giriş noktası: arayüz ya da (``--output`` verilirse) komut satırından dönüştürme."""

from __future__ import annotations

import argparse
import os
import sys
import time
from collections import Counter
from pathlib import Path

from . import APP_DISPLAY_NAME, APP_NAME, ORGANIZATION, __version__
from .core.layout import (
    ORIENTATIONS,
    PAGE_IMAGE,
    PAGE_SIZES_MM,
    QUALITIES,
    PdfOptions,
)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog=APP_NAME,
        description="Görselleri verilen sırayla tek bir PDF dosyasında birleştirir. "
                    "--output verilmezse arayüz açılır ve verilen dosyalar listeye eklenir.",
    )
    parser.add_argument("files", nargs="*", help="görsel dosyaları ya da klasörler (verilen sırayla)")
    parser.add_argument("-o", "--output", help="arayüz açmadan bu PDF dosyasını oluştur")
    parser.add_argument("--page-size", default="A4", choices=[*PAGE_SIZES_MM, PAGE_IMAGE],
                        help="sayfa boyutu (varsayılan: A4; 'image' = görselin kendi boyutu)")
    parser.add_argument("--orientation", default="auto", choices=ORIENTATIONS, help="sayfa yönü")
    parser.add_argument("--margin", type=float, default=0.0, help="kenar boşluğu, mm (varsayılan: 0)")
    parser.add_argument("--quality", default="original", choices=QUALITIES, help="görsel kalitesi")
    parser.add_argument("--title", help="PDF başlığı (varsayılan: dosya adı)")
    parser.add_argument("--smoke-test", action="store_true",
                        help="(CI) arayüzü açıp dosyaları ekle, --output'a PDF oluştur ve çık")
    parser.add_argument("--version", action="version", version=f"{APP_DISPLAY_NAME} {__version__}")
    return parser


def _clean_argv(argv: list[str]) -> list[str]:
    # Eski macOS sürümleri Finder'dan açılışta "-psn_0_12345" ekler.
    return [arg for arg in argv if not arg.startswith("-psn_")]


def _tolerant_streams() -> None:
    """Windows'ta yönlendirilmiş çıktı cp1252 olabilir; Türkçe karakter/ok işareti yüzünden çökmesin."""
    for stream in (sys.stdout, sys.stderr):
        if stream is not None and hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(errors="replace")
            except (OSError, ValueError):
                pass


def _real(path: str | Path) -> str:
    return os.path.normcase(os.path.realpath(os.path.abspath(path)))


class LaunchFileFilter:
    """macOS, komut satırı argümanlarındaki dosyaları ayrıca "dosya aç" olayı olarak da gönderir.

    Açılışta argümanla verilen her dosya için ilk eşleşen olay yutulur; böylece dosyalar iki kez eklenmez.
    Süre dolunca (ör. kullanıcı aynı dosyayı daha sonra Finder'dan açarsa) filtre devre dışı kalır.
    """

    def __init__(self, paths, now: float | None = None, window: float = 10.0) -> None:
        self._remaining = Counter(_real(p) for p in paths)
        self._deadline = (time.monotonic() if now is None else now) + window

    def accept(self, path: str, now: float | None = None) -> bool:
        if (time.monotonic() if now is None else now) > self._deadline:
            return True
        key = _real(path)
        if self._remaining[key] > 0:
            self._remaining[key] -= 1
            return False
        return True


def run_cli(args: argparse.Namespace) -> int:
    from .core.converter import ConversionError, PageSource, convert
    from .core.files import probe_all

    result = probe_all(args.files)
    for path in result.failed:
        print(f"Atlandı (görsel değil ya da okunamadı): {path}", file=sys.stderr)
    if not result.pages:
        print("Dönüştürülecek görsel bulunamadı.", file=sys.stderr)
        return 2
    output = Path(args.output)
    try:
        options = PdfOptions(page_size=args.page_size, orientation=args.orientation, margin_mm=args.margin,
                             quality=args.quality, title=args.title or output.stem)
        convert([PageSource(p.path, p.frame) for p in result.pages], output, options)
    except (ConversionError, OSError, ValueError) as exc:
        print(f"Hata: {exc}", file=sys.stderr)
        return 1
    print(f"{len(result.pages)} sayfa → {output}")
    return 0


def run_gui(args: argparse.Namespace) -> int:
    from PySide6.QtCore import QEvent, QTimer, Signal
    from PySide6.QtWidgets import QApplication

    from .ui.icons import app_icon
    from .ui.main_window import MainWindow

    class Application(QApplication):
        """macOS'ta Finder'dan "Birlikte Aç" / Dock'a bırakılan dosyaları ``files_opened`` ile iletir."""

        files_opened = Signal(list)

        def __init__(self, argv, launch_files) -> None:
            super().__init__(argv)
            self._launch_filter = LaunchFileFilter(launch_files)
            self._pending: list[str] = []
            self._flush = QTimer(self, singleShot=True, interval=150, timeout=self._emit_pending)

        def event(self, event) -> bool:
            if event.type() == QEvent.Type.FileOpen and event.file():
                if self._launch_filter.accept(event.file()):
                    self._pending.append(event.file())
                    self._flush.start()
                return True
            return super().event(event)

        def _emit_pending(self) -> None:
            files, self._pending = self._pending, []
            self.files_opened.emit(files)

    app = Application(sys.argv[:1], args.files)
    app.setOrganizationName(ORGANIZATION)
    app.setApplicationName(APP_NAME)
    app.setApplicationDisplayName(APP_DISPLAY_NAME)
    app.setApplicationVersion(__version__)
    app.setWindowIcon(app_icon())

    window = MainWindow()
    app.files_opened.connect(window.add_paths)

    if args.smoke_test:
        return _smoke_test(app, window, args)

    from .update_controller import UpdateController

    updates = UpdateController.create(window, window.settings)
    window.show()
    if args.files:
        window.add_paths(args.files)
    if updates is not None:
        updates.start()
    code = app.exec()
    if updates is not None:
        updates.finish()  # hazır güncelleme varsa uygulama kapanırken kurulur
    return code


def _smoke_test(app, window, args) -> int:
    """Paketlenmiş uygulamanın (Qt eklentileri, Pillow, HEIF) gerçekten çalıştığını CI'da doğrular."""
    from PySide6.QtCore import QTimer

    if not args.output:
        print("--smoke-test için --output gerekli", file=sys.stderr)
        return 2
    window.interactive = False
    window.show()
    entries = window.add_paths(args.files)
    if not entries:
        print("Duman testi: eklenecek görsel yok", file=sys.stderr)
        return 2
    outcome = {"code": 3}

    def created(path: str) -> None:
        print(f"Duman testi tamam: {len(entries)} sayfa → {path}")
        outcome["code"] = 0
        app.quit()

    def failed(message: str) -> None:
        print(f"Duman testi başarısız: {message}", file=sys.stderr)
        outcome["code"] = 1
        app.quit()

    window.pdf_created.connect(created)
    window.conversion_failed.connect(failed)
    QTimer.singleShot(500, lambda: window.create_pdf(Path(args.output)))
    QTimer.singleShot(60_000, app.quit)  # takılırsa
    app.exec()
    window.close()
    return outcome["code"]


def main(argv: list[str] | None = None) -> int:
    _tolerant_streams()
    args = build_parser().parse_args(_clean_argv(sys.argv[1:] if argv is None else argv))
    if args.output and not args.smoke_test:
        return run_cli(args)
    return run_gui(args)

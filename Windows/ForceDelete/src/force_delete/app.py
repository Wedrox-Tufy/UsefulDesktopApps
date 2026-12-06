"""Giriş noktası: arayüz, komut satırı modu, sağ tık menüsü kaydı."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import APP_DISPLAY_NAME, __version__
from .core import context_menu
from .core.models import LockerKind, Result, Status


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="ForceDelete",
        description=f"{APP_DISPLAY_NAME}: Gezgin'de silinemeyen dosya ve klasörleri güvenli yoldan siler.",
    )
    parser.add_argument("paths", nargs="*", help="silinecek dosya ve klasörler")
    parser.add_argument("--permanent", action="store_true",
                        help="Geri Dönüşüm Kutusu yerine kalıcı olarak sil")
    parser.add_argument("--cli", action="store_true", help="pencere açmadan sil ve sonucu JSON olarak yaz")
    parser.add_argument("--close-lockers", action="store_true",
                        help="(--cli) dosyayı kullanan programları kapat; kapanmazsa sonlandır")
    parser.add_argument("--on-reboot", action="store_true",
                        help="(--cli) silinemeyenleri yeniden başlatınca silinmek üzere işaretle (yönetici)")
    parser.add_argument("--report", metavar="DOSYA", help="sonuçları bu JSON dosyasına da yaz")
    parser.add_argument("--register", action="store_true", help="sağ tık menüsüne ekle")
    parser.add_argument("--unregister", action="store_true", help="sağ tık menüsünden kaldır")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    # Dahili seçenekler
    parser.add_argument("--no-single-instance", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--classes-key", default=context_menu.DEFAULT_CLASSES_KEY, help=argparse.SUPPRESS)
    parser.add_argument("--smoke-test", action="store_true", help=argparse.SUPPRESS)
    return parser


def _emit(data: object, report: str | None) -> None:
    text = json.dumps(data, ensure_ascii=False, indent=2)
    if report:
        Path(report).write_text(text, encoding="utf-8")
    if sys.stdout is not None:  # --noconsole ile paketlenince stdout yoktur
        try:
            print(text)
        except (OSError, UnicodeEncodeError):
            pass


def run_cli(args: argparse.Namespace) -> int:
    from .core import deleter, processes

    results: list[Result] = []
    for path in args.paths:
        result = deleter.delete(path, args.permanent)
        if result.status == Status.LOCKED and args.close_lockers and result.lockers:
            for locker in result.lockers:
                if processes.can_close(locker) is not None or locker.kind == LockerKind.EXPLORER:
                    continue
                outcome = processes.CloseOutcome(False, "")
                if processes.top_level_windows(locker.pid):
                    outcome = processes.close_gracefully(locker, timeout=5)
                if not outcome.closed:
                    processes.terminate(locker)
            result = deleter.delete(path, args.permanent)
        if args.on_reboot and not result.status.ok and result.status not in (Status.PROTECTED,
                                                                             Status.NEEDS_PERMANENT):
            result = deleter.schedule_on_reboot(path)
        results.append(result)
    _emit([r.to_dict() for r in results], args.report)
    return 0 if all(r.status.ok for r in results) else 1


def run_menu(args: argparse.Namespace) -> int:
    from .core import backend

    try:
        if args.register:
            backend.Backend(args.classes_key).register_menu()
        else:
            backend.Backend(args.classes_key).unregister_menu()
    except OSError as exc:
        _emit({"error": str(exc)}, args.report)
        return 1
    return 0


def _enable_dpi_awareness() -> None:
    if sys.platform != "win32":
        return
    import ctypes

    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)  # sistem DPI farkındalığı: bulanık yazıları önler
    except (AttributeError, OSError):
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except (AttributeError, OSError):
            pass


def run_gui(args: argparse.Namespace) -> int:
    from .core.backend import Backend
    from .single_instance import InstanceServer, send_to_running

    server = None
    if not args.no_single_instance and not args.smoke_test:
        server = InstanceServer.try_start()
        if server is None and send_to_running(args.paths):
            return 0  # yollar zaten açık olan pencereye eklendi
    _enable_dpi_awareness()
    from .ui.main_window import run

    report = args.report if args.smoke_test else None
    updates = None
    if not args.smoke_test:
        from .update_controller import UpdateController

        updates = UpdateController.create()  # paketlenmemişse ya da kapatılmışsa None
    return run(Backend(args.classes_key), args.paths, args.permanent, server, report, updates=updates)


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.register or args.unregister:
        return run_menu(args)
    if args.cli:
        return run_cli(args)
    return run_gui(args)

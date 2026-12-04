"""Arayüzün kullandığı tek giriş noktası. Testlerde sahte bir backend ile değiştirilebilir."""

from __future__ import annotations

import sys

from . import context_menu, deleter, elevation, paths, processes
from .models import Inspection, Locker, Result


class Backend:
    def __init__(self, classes_key: str = context_menu.DEFAULT_CLASSES_KEY):
        self.classes_key = classes_key

    # Silme
    def inspect(self, path: str) -> Inspection:
        return deleter.inspect(path)

    def delete(self, path: str, permanent: bool) -> Result:
        return deleter.delete(path, permanent)

    def schedule_on_reboot(self, path: str) -> Result:
        return deleter.schedule_on_reboot(path)

    # Kilitleyen programlar
    def can_close(self, locker: Locker) -> str | None:
        return processes.can_close(locker)

    def has_windows(self, locker: Locker) -> bool:
        return bool(processes.top_level_windows(locker.pid))

    def close_locker(self, locker: Locker, timeout: float = 10.0) -> processes.CloseOutcome:
        return processes.close_gracefully(locker, timeout)

    def terminate_locker(self, locker: Locker) -> processes.CloseOutcome:
        return processes.terminate(locker)

    # Yönetici
    def is_admin(self) -> bool:
        return elevation.is_admin()

    def relaunch_as_admin(self, args: list[str]) -> bool:
        return elevation.relaunch_as_admin(args)

    # Sağ tık menüsü
    def menu_supported(self) -> bool:
        return paths.IS_WINDOWS

    def menu_registered(self) -> bool:
        return context_menu.is_registered(elevation.self_command(), self.classes_key)

    def register_menu(self) -> None:
        context_menu.register(elevation.self_command(), menu_icon(), self.classes_key)

    def unregister_menu(self) -> None:
        context_menu.unregister(self.classes_key)


def menu_icon() -> str | None:
    return f"{sys.executable},0" if getattr(sys, "frozen", False) else None

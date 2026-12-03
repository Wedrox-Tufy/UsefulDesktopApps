"""Çalışılan işletim sistemine uygun platform servislerini oluşturur."""

from __future__ import annotations

from typing import Sequence

from ..core.osinfo import MACOS, WINDOWS, current_os
from .base import PlatformServices


def create_platform_services(launch_command: Sequence[str], os_name: str | None = None) -> PlatformServices:
    """``launch_command``: oturum açılışında uygulamayı başlatacak komut satırı."""
    os_name = os_name or current_os()
    if os_name == WINDOWS:
        from .windows import create_services
    elif os_name == MACOS:
        from .macos import create_services
    else:
        from .generic import create_services
    return create_services(list(launch_command))

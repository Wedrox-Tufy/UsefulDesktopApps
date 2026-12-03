"""Çalışılan işletim sistemini tek bir yerden belirler."""

import sys

WINDOWS = "windows"
MACOS = "macos"
OTHER = "other"


def current_os(platform: str = sys.platform) -> str:
    if platform.startswith("win"):
        return WINDOWS
    if platform == "darwin":
        return MACOS
    return OTHER

"""Açık/koyu/sistem teması."""

from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication, QPalette

LIGHT = "light"
DARK = "dark"


@dataclass(frozen=True)
class Palette:
    name: str
    window: str
    surface: str
    border: str
    text: str
    muted: str
    accent: str
    selection: str
    hover: str
    danger: str


LIGHT_PALETTE = Palette(
    name=LIGHT, window="#FFFFFF", surface="#F4F4F6", border="#DCDCE1", text="#1D1D1F",
    muted="#6E6E73", accent="#2563EB", selection="#E3ECFD", hover="#F1F1F4", danger="#D93025",
)
DARK_PALETTE = Palette(
    name=DARK, window="#1F1F22", surface="#2A2A2E", border="#3A3A3F", text="#F2F2F4",
    muted="#A1A1A8", accent="#5B9BFF", selection="#2C3A55", hover="#29292D", danger="#FF6B5E",
)


def system_is_dark() -> bool:
    app = QGuiApplication.instance()
    if app is None:
        return False
    scheme = QGuiApplication.styleHints().colorScheme()
    if scheme == Qt.ColorScheme.Dark:
        return True
    if scheme == Qt.ColorScheme.Light:
        return False
    return QGuiApplication.palette().color(QPalette.ColorRole.Window).lightness() < 128


def resolve_scheme(theme: str, system_dark: bool) -> str:
    if theme == LIGHT:
        return LIGHT
    if theme == DARK:
        return DARK
    return DARK if system_dark else LIGHT


def palette_for(theme: str) -> Palette:
    return DARK_PALETTE if resolve_scheme(theme, system_is_dark()) == DARK else LIGHT_PALETTE


def apply_app_theme(theme: str) -> None:
    """Yerel pencerelerin (ayarlar, menüler) renk şemasını ayarlar (Qt 6.8+)."""
    hints = QGuiApplication.styleHints()
    if not hasattr(hints, "setColorScheme"):
        return
    scheme = {LIGHT: Qt.ColorScheme.Light, DARK: Qt.ColorScheme.Dark}.get(theme, Qt.ColorScheme.Unknown)
    hints.setColorScheme(scheme)


def popup_stylesheet(p: Palette) -> str:
    return f"""
    #card {{
        background: {p.window};
        border: 1px solid {p.border};
        border-radius: 10px;
    }}
    #search {{
        background: {p.surface};
        color: {p.text};
        border: 1px solid transparent;
        border-radius: 7px;
        padding: 7px 10px;
        font-size: 14px;
        selection-background-color: {p.accent};
    }}
    #search:focus {{ border: 1px solid {p.accent}; }}
    #filter, #clear {{
        color: {p.muted};
        background: transparent;
        border: none;
        padding: 2px 6px;
        font-size: 12px;
    }}
    #filter:checked {{ color: {p.accent}; font-weight: 600; }}
    #filter:hover, #clear:hover {{ color: {p.text}; }}
    #clear[armed="true"] {{ color: {p.danger}; font-weight: 600; }}
    #list {{
        background: transparent;
        border: none;
        outline: none;
    }}
    #hint, #empty {{ color: {p.muted}; font-size: 11px; }}
    #empty {{ font-size: 13px; padding: 24px; }}
    #status {{ color: {p.danger}; font-size: 11px; }}
    QScrollBar:vertical {{ background: transparent; width: 8px; margin: 2px; }}
    QScrollBar::handle:vertical {{ background: {p.border}; border-radius: 3px; min-height: 24px; }}
    QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page {{
        background: none; height: 0;
    }}
    QMenu {{ background: {p.window}; color: {p.text}; border: 1px solid {p.border}; padding: 4px; }}
    QMenu::item {{ padding: 5px 18px; border-radius: 4px; }}
    QMenu::item:selected {{ background: {p.selection}; }}
    """

"""Arayüzde gösterilen metinlerin biçimlendirilmesi (Qt'den bağımsız, test edilebilir)."""

from __future__ import annotations

import time
from datetime import datetime
from typing import Optional

from ..core.models import ClipEntry, TextContent

_MONTHS = ("Oca", "Şub", "Mar", "Nis", "May", "Haz", "Tem", "Ağu", "Eyl", "Eki", "Kas", "Ara")


def relative_time(ts: float, now: Optional[float] = None) -> str:
    now = time.time() if now is None else now
    delta = max(0, now - ts)
    if delta < 60:
        return "az önce"
    if delta < 3600:
        return f"{int(delta // 60)} dk önce"
    if delta < 86_400:
        return f"{int(delta // 3600)} sa önce"
    days = int(delta // 86_400)
    if days == 1:
        return "dün"
    if days < 7:
        return f"{days} gün önce"
    dt = datetime.fromtimestamp(ts)
    if datetime.fromtimestamp(now).year == dt.year:
        return f"{dt.day} {_MONTHS[dt.month - 1]}"
    return f"{dt.day} {_MONTHS[dt.month - 1]} {dt.year}"


def human_size(n: int) -> str:
    if n < 1024:
        return f"{n} B"
    if n < 1024 * 1024:
        return f"{n / 1024:.1f} KB"
    return f"{n / (1024 * 1024):.1f} MB"


def entry_meta(entry: ClipEntry, now: Optional[float] = None) -> str:
    parts = []
    if entry.source is not None and entry.source.label:
        parts.append(entry.source.label)
    parts.append(relative_time(entry.last_used_at, now))
    content = entry.content
    if isinstance(content, TextContent):
        lines = content.line_count
        if lines > 1:
            parts.append(f"{lines} satır")
        elif len(content.text) > 200:
            parts.append(f"{len(content.text)} karakter")
    return " · ".join(parts)

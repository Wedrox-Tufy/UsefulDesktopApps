"""Geçmiş içinde arama.

Eşleştirme büyük/küçük harf ve aksan duyarsızdır; Türkçe ``ı/İ`` harfleri de doğru katlanır
(``istanbul`` araması ``İSTANBUL`` ve ``ıstanbul`` ile eşleşir, ``seker`` araması ``şeker``
ile eşleşir). Sorgudaki her kelime metinde geçmelidir (VE mantığı).
"""

from __future__ import annotations

import unicodedata
from typing import Iterable, Sequence

from .models import ClipEntry

# Çok büyük metinlerde arama maliyetini sınırlamak için yalnızca baştaki kısım taranır.
SEARCH_SCAN_LIMIT = 200_000


def fold(text: str) -> str:
    text = text.casefold().replace("ı", "i")
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch))


def parse_query(query: str) -> list[str]:
    return [term for term in fold(query).split() if term]


def folded_text(entry: ClipEntry) -> str:
    if entry._folded is None:
        entry._folded = fold(entry.content.search_text()[:SEARCH_SCAN_LIMIT])
    return entry._folded


def matches(entry: ClipEntry, terms: Sequence[str]) -> bool:
    if not terms:
        return True
    haystack = folded_text(entry)
    return all(term in haystack for term in terms)


def filter_entries(
    entries: Iterable[ClipEntry], query: str = "", pinned_only: bool = False
) -> list[ClipEntry]:
    terms = parse_query(query)
    return [e for e in entries if (not pinned_only or e.pinned) and matches(e, terms)]

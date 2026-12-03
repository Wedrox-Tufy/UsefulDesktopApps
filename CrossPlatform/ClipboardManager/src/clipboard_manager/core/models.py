"""Pano içeriği ve geçmiş kaydı modelleri.

İçerik türleri ``ClipContent`` alt sınıfları olarak tanımlanır ve ``CONTENT_TYPES`` kayıt
defterine eklenir. İlk sürümde yalnızca metin desteklenir; görsel/dosya desteği eklemek için
yeni bir ``ClipContent`` alt sınıfı yazıp kaydetmek, ardından platform arka uçlarında okuma/yazma
desteği eklemek yeterlidir. Depolama, arama ve arayüz katmanları türden bağımsız çalışır.
"""

from __future__ import annotations

import enum
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import ClassVar, Optional


class ContentKind(str, enum.Enum):
    TEXT = "text"
    # Gelecek sürümler için ayrılmış türler:
    # IMAGE = "image"
    # FILES = "files"


class ClipContent(ABC):
    """Panodaki tek bir içerik biçimi."""

    kind: ClassVar[ContentKind]

    @abstractmethod
    def to_bytes(self) -> bytes:
        """Depolama için kayıpsız ikili gösterim."""

    @classmethod
    @abstractmethod
    def from_bytes(cls, data: bytes) -> "ClipContent":
        """``to_bytes`` çıktısından içeriği geri üretir."""

    @abstractmethod
    def preview(self, max_chars: int = 200) -> str:
        """Listede gösterilecek tek satırlık özet."""

    @abstractmethod
    def search_text(self) -> str:
        """Aramada eşleştirilecek metin."""

    @abstractmethod
    def is_empty(self) -> bool:
        """Kaydedilmeye değmeyecek kadar boş mu?"""

    @property
    def size_bytes(self) -> int:
        return len(self.to_bytes())


@dataclass(frozen=True)
class TextContent(ClipContent):
    text: str
    kind: ClassVar[ContentKind] = ContentKind.TEXT

    def to_bytes(self) -> bytes:
        return self.text.encode("utf-8")

    @classmethod
    def from_bytes(cls, data: bytes) -> "TextContent":
        return cls(data.decode("utf-8"))

    def preview(self, max_chars: int = 200) -> str:
        # Baştaki boş satırları atla, boşlukları sadeleştir.
        collapsed = " ".join(self.text[: max_chars * 4].split())
        if len(collapsed) > max_chars:
            return collapsed[: max_chars - 1] + "…"
        return collapsed

    def search_text(self) -> str:
        return self.text

    def is_empty(self) -> bool:
        return not self.text.strip()

    @property
    def line_count(self) -> int:
        return self.text.count("\n") + 1


CONTENT_TYPES: dict[ContentKind, type[ClipContent]] = {ContentKind.TEXT: TextContent}


def decode_content(kind: ContentKind | str, data: bytes) -> ClipContent:
    return CONTENT_TYPES[ContentKind(kind)].from_bytes(data)


@dataclass(frozen=True)
class SourceApp:
    """İçeriğin kopyalandığı uygulama.

    ``identifier`` Windows'ta çalıştırılabilir dosya adı (``chrome.exe``), macOS'ta paket
    kimliğidir (``com.google.Chrome``). ``name`` kullanıcıya gösterilen addır.
    """

    identifier: str
    name: str = ""

    @property
    def label(self) -> str:
        return self.name or self.identifier

    def matches(self, rule: str) -> bool:
        """Hariç tutma kuralı bu uygulamayı kapsıyor mu? (büyük/küçük harf duyarsız)"""
        rule = rule.strip().casefold()
        if not rule:
            return False
        candidates = {self.identifier.casefold(), self.name.casefold()}
        # "chrome" kuralı "chrome.exe" ile de eşleşsin.
        candidates |= {c[:-4] for c in candidates if c.endswith(".exe")}
        return rule in candidates or (rule.endswith(".exe") and rule[:-4] in candidates)


@dataclass(frozen=True)
class ClipboardSnapshot:
    """Platform arka ucunun panodan okuduğu ham durum."""

    contents: tuple[ClipContent, ...] = ()
    source: Optional[SourceApp] = None
    sensitive: bool = False  # OS veya kaynak uygulama "hassas/gizli" olarak işaretledi
    transient: bool = False  # Geçici/otomatik üretilmiş içerik (geçmişe alınmamalı)

    def primary(self) -> Optional[ClipContent]:
        """Desteklenen ilk içerik (şimdilik metin)."""
        for content in self.contents:
            if content.kind in CONTENT_TYPES:
                return content
        return None


@dataclass
class ClipEntry:
    """Geçmişteki tek bir kayıt."""

    content: ClipContent
    digest: bytes
    created_at: float
    last_used_at: float
    id: Optional[int] = None
    pinned: bool = False
    copy_count: int = 1
    source: Optional[SourceApp] = None
    _folded: Optional[str] = field(default=None, repr=False, compare=False)

    @property
    def kind(self) -> ContentKind:
        return self.content.kind

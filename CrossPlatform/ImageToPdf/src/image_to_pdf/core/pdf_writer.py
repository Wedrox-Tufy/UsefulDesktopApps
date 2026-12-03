"""Görsellerden oluşan PDF'leri akış halinde yazan küçük, bağımlılıksız PDF yazıcısı.

Her sayfa yazıldığı anda dosyaya aktarılır; böylece yüzlerce fotoğraf bile belleği doldurmaz.
"""

from __future__ import annotations

from datetime import datetime
from typing import BinaryIO

from .images import EncodedImage
from .layout import Placement


class Name(str):
    """PDF ad nesnesi (/Ad)."""


class Ref:
    def __init__(self, number: int) -> None:
        self.number = number

    def __repr__(self) -> str:  # pragma: no cover - hata ayıklama
        return f"Ref({self.number})"


def _number(value: float) -> str:
    if isinstance(value, bool):  # pragma: no cover - savunma
        raise TypeError("PDF'te bool sayı değildir")
    if isinstance(value, int):
        return str(value)
    text = f"{value:.4f}".rstrip("0").rstrip(".")
    return "0" if text in ("-0", "") else text


def _text(value: str) -> bytes:
    """PDF metin dizesi: ASCII ise düz, değilse UTF-16BE (BOM ile) onaltılık."""
    if value.isascii():
        escaped = value.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)").replace("\r", "\\r")
        escaped = escaped.replace("\n", "\\n")
        return f"({escaped})".encode("ascii")
    return b"<FEFF" + value.encode("utf-16-be").hex().upper().encode("ascii") + b">"


def serialize(value) -> bytes:
    if isinstance(value, Name):
        return b"/" + value.encode("ascii")
    if isinstance(value, Ref):
        return f"{value.number} 0 R".encode("ascii")
    if isinstance(value, bool):
        return b"true" if value else b"false"
    if isinstance(value, (int, float)):
        return _number(value).encode("ascii")
    if isinstance(value, str):
        return _text(value)
    if isinstance(value, (list, tuple)):
        return b"[" + b" ".join(serialize(v) for v in value) + b"]"
    if isinstance(value, dict):
        parts = [b"/" + key.encode("ascii") + b" " + serialize(v) for key, v in value.items()]
        return b"<< " + b" ".join(parts) + b" >>"
    if value is None:
        return b"null"
    raise TypeError(f"PDF'e yazılamayan değer: {value!r}")


def pdf_date(moment: datetime) -> str:
    moment = moment.astimezone()
    offset = moment.utcoffset()
    minutes = int(offset.total_seconds() // 60) if offset else 0
    sign = "+" if minutes >= 0 else "-"
    minutes = abs(minutes)
    return f"D:{moment:%Y%m%d%H%M%S}{sign}{minutes // 60:02d}'{minutes % 60:02d}'"


class PdfWriter:
    CATALOG = 1
    PAGES = 2

    def __init__(self, stream: BinaryIO) -> None:
        self._out = stream
        self._offsets: dict[int, int] = {}
        self._next = 3
        self._pages: list[int] = []
        self._closed = False
        self._write(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")

    @property
    def page_count(self) -> int:
        return len(self._pages)

    def _write(self, data: bytes) -> None:
        self._out.write(data)

    def _tell(self) -> int:
        return self._out.tell()

    def _allocate(self) -> int:
        number = self._next
        self._next += 1
        return number

    def _object(self, number: int, value: dict, stream: bytes | None = None) -> None:
        self._offsets[number] = self._tell()
        if stream is not None:
            value = {**value, "Length": len(stream)}
        self._write(f"{number} 0 obj\n".encode("ascii") + serialize(value))
        if stream is not None:
            self._write(b"\nstream\n")
            self._write(stream)
            self._write(b"\nendstream")
        self._write(b"\nendobj\n")

    def add_image_page(self, image: EncodedImage, placement: Placement, matrix: tuple[float, ...]) -> None:
        """Tek görsellik bir sayfa ekler. ``matrix`` görseli birim kareden sayfaya taşıyan ``cm`` matrisidir."""
        if self._closed:
            raise RuntimeError("PDF zaten kapatıldı")
        image_number = self._allocate()
        content_number = self._allocate()
        page_number = self._allocate()

        info = {
            "Type": Name("XObject"),
            "Subtype": Name("Image"),
            "Width": image.width,
            "Height": image.height,
            "ColorSpace": Name(image.color_space),
            "BitsPerComponent": image.bits_per_component,
            "Filter": Name(image.filter),
        }
        if image.decode:
            info["Decode"] = list(image.decode)
        if image.decode_parms:
            info["DecodeParms"] = image.decode_parms
        self._object(image_number, info, image.data)

        content = b"q " + b" ".join(_number(v).encode("ascii") for v in matrix) + b" cm /Im0 Do Q"
        self._object(content_number, {}, content)

        self._object(page_number, {
            "Type": Name("Page"),
            "Parent": Ref(self.PAGES),
            "MediaBox": [0, 0, placement.page_width, placement.page_height],
            "Resources": {"XObject": {"Im0": Ref(image_number)}},
            "Contents": Ref(content_number),
        })
        self._pages.append(page_number)

    def close(self, title: str | None = None, producer: str | None = None,
              created: datetime | None = None) -> None:
        if self._closed:
            return
        if not self._pages:
            raise ValueError("PDF'te en az bir sayfa olmalı")
        self._object(self.PAGES, {
            "Type": Name("Pages"),
            "Kids": [Ref(n) for n in self._pages],
            "Count": len(self._pages),
        })
        self._object(self.CATALOG, {"Type": Name("Catalog"), "Pages": Ref(self.PAGES)})

        info_number = self._allocate()
        stamp = pdf_date(created or datetime.now())
        info: dict = {"CreationDate": stamp, "ModDate": stamp}
        if title:
            info["Title"] = title
        if producer:
            info["Producer"] = producer
        self._object(info_number, info)

        xref = self._tell()
        size = self._next
        lines = [f"xref\n0 {size}\n".encode("ascii"), b"0000000000 65535 f \n"]
        for number in range(1, size):
            lines.append(f"{self._offsets[number]:010d} 00000 n \n".encode("ascii"))
        self._write(b"".join(lines))
        trailer = {"Size": size, "Root": Ref(self.CATALOG), "Info": Ref(info_number)}
        self._write(b"trailer\n" + serialize(trailer) + f"\nstartxref\n{xref}\n%%EOF\n".encode("ascii"))
        self._closed = True

"""Görsel yönü (EXIF yönü + kullanıcının döndürmesi) için 2B dönüşümler.

Bir dönüşüm, kaynak görseldeki normalleştirilmiş bir noktayı (u, v) görüntülenecek görseldeki noktaya (x, y)
eşler. Her iki koordinat sistemi de sol üstten başlar, sağa ve aşağı doğru artar ve [0, 1] aralığındadır:

    x = a*u + b*v + c
    y = d*u + e*v + f

Bu sayede görsel piksellerine dokunmadan (JPEG'i yeniden sıkıştırmadan) PDF dönüşüm matrisiyle döndürülebilir.
"""

from __future__ import annotations

Transform = tuple[int, int, int, int, int, int]

IDENTITY: Transform = (1, 0, 0, 0, 1, 0)
ROTATE_CW: Transform = (0, -1, 1, 1, 0, 0)

# EXIF "Orientation" (0x0112) değerleri: kaydedilmiş görseli doğru görünüme çeviren dönüşüm.
EXIF_TRANSFORMS: dict[int, Transform] = {
    1: IDENTITY,
    2: (-1, 0, 1, 0, 1, 0),   # yatay ayna
    3: (-1, 0, 1, 0, -1, 1),  # 180°
    4: (1, 0, 0, 0, -1, 1),   # dikey ayna
    5: (0, 1, 0, 1, 0, 0),    # transpoz
    6: (0, -1, 1, 1, 0, 0),   # saat yönünde 90°
    7: (0, -1, 1, -1, 0, 1),  # ters transpoz
    8: (0, 1, 0, -1, 0, 1),   # saat yönünde 270°
}


def compose(outer: Transform, inner: Transform) -> Transform:
    """Önce ``inner``, ardından ``outer`` uygulayan dönüşüm."""
    a1, b1, c1, d1, e1, f1 = inner
    a2, b2, c2, d2, e2, f2 = outer
    return (
        a2 * a1 + b2 * d1,
        a2 * b1 + b2 * e1,
        a2 * c1 + b2 * f1 + c2,
        d2 * a1 + e2 * d1,
        d2 * b1 + e2 * e1,
        d2 * c1 + e2 * f1 + f2,
    )


def normalize_rotation(degrees: int) -> int:
    """Döndürmeyi 0, 90, 180 veya 270'e indirger (saat yönünde)."""
    if degrees % 90:
        raise ValueError(f"Döndürme 90'ın katı olmalı: {degrees}")
    return degrees % 360


def transform_for(exif_orientation: int | None, rotation: int = 0) -> Transform:
    """EXIF yönünü uygulayıp ardından görseli saat yönünde ``rotation`` derece döndüren dönüşüm."""
    transform = EXIF_TRANSFORMS.get(exif_orientation or 1, IDENTITY)
    for _ in range(normalize_rotation(rotation) // 90):
        transform = compose(ROTATE_CW, transform)
    return transform


def swaps_axes(transform: Transform) -> bool:
    """Dönüşüm genişlik ve yüksekliği yer değiştiriyor mu (90°/270° döndürme, transpoz)."""
    return transform[0] == 0


def display_size(width: float, height: float, transform: Transform) -> tuple[float, float]:
    return (height, width) if swaps_axes(transform) else (width, height)


def pdf_matrix(transform: Transform, x: float, y: float, width: float, height: float) -> tuple[float, ...]:
    """Görseli, sol alt köşesi (x, y) ve görünen boyutu width × height olacak şekilde yerleştiren PDF ``cm`` matrisi.

    PDF'te bir görsel birim karede çizilir: (s, t) noktası kaynak görseldeki (u = s, v = 1 - t) pikseline denk
    gelir (ilk satır üstte). Sayfa koordinatlarında y yukarı doğru artar.
    """
    a, b, c, d, e, f = transform
    return (
        width * a,                       # A
        -height * d,                     # B
        -width * b,                      # C
        height * e,                      # D
        x + width * (b + c),             # E
        y + height * (1 - e - f),        # F
    )

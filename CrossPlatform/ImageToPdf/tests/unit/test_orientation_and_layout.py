import pytest

from image_to_pdf.core.layout import (
    MAX_PAGE_POINTS,
    MM,
    PAGE_IMAGE,
    PdfOptions,
    layout_page,
    usable_dpi,
)
from image_to_pdf.core.orientation import (
    EXIF_TRANSFORMS,
    IDENTITY,
    ROTATE_CW,
    compose,
    display_size,
    normalize_rotation,
    pdf_matrix,
    swaps_axes,
    transform_for,
)

A4 = (210 * MM, 297 * MM)


def apply(t, u, v):
    a, b, c, d, e, f = t
    return (a * u + b * v + c, d * u + e * v + f)


@pytest.mark.parametrize("orientation", range(1, 9))
def test_exif_transforms_map_unit_square_onto_itself(orientation):
    t = EXIF_TRANSFORMS[orientation]
    corners = {apply(t, u, v) for u in (0, 1) for v in (0, 1)}
    assert corners == {(0, 0), (0, 1), (1, 0), (1, 1)}


def test_four_clockwise_rotations_are_identity():
    t = IDENTITY
    for _ in range(4):
        t = compose(ROTATE_CW, t)
    assert t == IDENTITY


def test_rotate_cw_moves_top_left_to_top_right():
    assert apply(ROTATE_CW, 0, 0) == (1, 0)
    assert apply(ROTATE_CW, 1, 0) == (1, 1)


def test_transform_for_combines_exif_and_user_rotation():
    # EXIF 6 (90° saat yönü) + kullanıcı 270° = tam tur
    assert transform_for(6, 270) == IDENTITY
    assert transform_for(None, 0) == IDENTITY
    assert transform_for(99, 90) == ROTATE_CW  # geçersiz EXIF yok sayılır
    assert swaps_axes(transform_for(1, 90))
    assert not swaps_axes(transform_for(3, 0))


def test_display_size_swaps_for_quarter_turns():
    assert display_size(400, 300, transform_for(1, 90)) == (300, 400)
    assert display_size(400, 300, transform_for(6, 90)) == (400, 300)


@pytest.mark.parametrize("value, expected", [(0, 0), (90, 90), (-90, 270), (450, 90), (720, 0)])
def test_normalize_rotation(value, expected):
    assert normalize_rotation(value) == expected


def test_normalize_rotation_rejects_non_right_angles():
    with pytest.raises(ValueError):
        normalize_rotation(45)


def test_identity_pdf_matrix_is_plain_placement():
    assert pdf_matrix(IDENTITY, 10, 20, 300, 400) == (300, 0, 0, 400, 10, 20)


# --- Yerleşim ---

def test_portrait_image_fills_a4_width():
    p = layout_page(1000, 1414, None, PdfOptions(page_size="A4"))
    assert (p.page_width, p.page_height) == pytest.approx(A4)
    assert p.width == pytest.approx(A4[0], rel=1e-3)
    assert p.x == pytest.approx(0, abs=0.5)


def test_auto_orientation_turns_page_for_landscape_image():
    p = layout_page(1600, 900, None, PdfOptions(page_size="A4"))
    assert p.page_width > p.page_height


@pytest.mark.parametrize("orientation, landscape", [("portrait", False), ("landscape", True)])
def test_forced_orientation(orientation, landscape):
    for size in ((1600, 900), (900, 1600)):
        p = layout_page(*size, None, PdfOptions(page_size="A4", orientation=orientation))
        assert (p.page_width > p.page_height) is landscape


def test_image_is_centered_and_keeps_aspect_ratio_inside_margins():
    options = PdfOptions(page_size="A4", orientation="portrait", margin_mm=10)
    p = layout_page(1000, 1000, None, options)
    margin = 10 * MM
    assert p.width == pytest.approx(A4[0] - 2 * margin)
    assert p.width == pytest.approx(p.height)
    assert p.x == pytest.approx(margin)
    assert p.y == pytest.approx((A4[1] - p.height) / 2)


def test_small_images_are_scaled_up_to_fit_the_page():
    p = layout_page(50, 50, None, PdfOptions(page_size="A5", orientation="portrait"))
    assert p.width == pytest.approx(148 * MM)


def test_huge_margin_is_clamped():
    p = layout_page(100, 100, None, PdfOptions(page_size="A5", margin_mm=100))
    assert p.width > 0 and p.height > 0


def test_image_page_uses_dpi_and_margin():
    p = layout_page(300, 150, 300, PdfOptions(page_size=PAGE_IMAGE, margin_mm=0))
    assert (p.page_width, p.page_height) == pytest.approx((72, 36))
    q = layout_page(300, 150, 300, PdfOptions(page_size=PAGE_IMAGE, margin_mm=10))
    assert q.page_width == pytest.approx(72 + 20 * MM)
    assert (q.x, q.y) == pytest.approx((10 * MM, 10 * MM))


def test_image_page_is_capped_to_what_viewers_support():
    p = layout_page(60000, 1000, 72, PdfOptions(page_size=PAGE_IMAGE))
    assert p.page_width <= MAX_PAGE_POINTS + 0.01
    assert p.width / p.height == pytest.approx(60)


@pytest.mark.parametrize("dpi, expected", [(None, 96), (0, 96), (5, 96), (72, 72), (300, 300), (99999, 96)])
def test_usable_dpi(dpi, expected):
    assert usable_dpi(dpi) == expected


@pytest.mark.parametrize("kwargs", [{"page_size": "B5"}, {"orientation": "diagonal"}, {"quality": "best"},
                                    {"margin_mm": -1}])
def test_invalid_options_are_rejected(kwargs):
    with pytest.raises(ValueError):
        PdfOptions(**kwargs)


def test_zero_sized_image_is_rejected():
    with pytest.raises(ValueError):
        layout_page(0, 10, None, PdfOptions())

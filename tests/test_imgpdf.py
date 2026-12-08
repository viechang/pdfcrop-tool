"""图片转 PDF 纯转换逻辑测试（不启动 GUI）。"""

from __future__ import annotations

import pymupdf
import pytest
from PIL import Image

from pdfcrop.imgpdf import (
    A4_H,
    A4_W,
    build_images_pdf,
    load_image,
    probe_image,
)


def _make_image(path, size=(400, 300), color=(220, 30, 30), mode="RGB"):
    image = Image.new(mode, size, color)
    image.save(path)
    return path


def _page_rect(pdf_path):
    with pymupdf.open(pdf_path) as doc:
        return doc[0].rect


def test_a4_auto_landscape_image_gets_landscape_page(tmp_path):
    image = _make_image(tmp_path / "wide.jpg", (400, 300))
    out = tmp_path / "out.pdf"
    assert build_images_pdf([image], out) == 1
    rect = _page_rect(out)
    assert rect.width == pytest.approx(A4_H, abs=0.01)
    assert rect.height == pytest.approx(A4_W, abs=0.01)


def test_a4_auto_portrait_image_gets_portrait_page(tmp_path):
    image = _make_image(tmp_path / "tall.jpg", (300, 400))
    out = tmp_path / "out.pdf"
    build_images_pdf([image], out)
    rect = _page_rect(out)
    assert rect.width == pytest.approx(A4_W, abs=0.01)
    assert rect.height == pytest.approx(A4_H, abs=0.01)


def test_fixed_a4_portrait_ignores_image_orientation(tmp_path):
    image = _make_image(tmp_path / "wide.jpg", (400, 300))
    out = tmp_path / "out.pdf"
    build_images_pdf([image], out, page_mode="a4_portrait")
    rect = _page_rect(out)
    assert rect.width == pytest.approx(A4_W, abs=0.01)
    assert rect.height == pytest.approx(A4_H, abs=0.01)


def test_original_size_uses_96_dpi(tmp_path):
    image = _make_image(tmp_path / "wide.jpg", (400, 300))
    out = tmp_path / "out.pdf"
    build_images_pdf([image], out, page_mode="image")
    rect = _page_rect(out)
    assert rect.width == pytest.approx(300, abs=0.01)
    assert rect.height == pytest.approx(225, abs=0.01)


def test_original_size_caps_long_edge(tmp_path):
    image = _make_image(tmp_path / "huge.jpg", (3000, 1000))
    out = tmp_path / "out.pdf"
    build_images_pdf([image], out, page_mode="image")
    rect = _page_rect(out)
    assert max(rect.width, rect.height) == pytest.approx(1600, abs=0.01)


def test_margin_leaves_white_border(tmp_path):
    image = _make_image(tmp_path / "wide.jpg", (400, 300))
    out = tmp_path / "out.pdf"
    build_images_pdf([image], out, margin=40)
    with pymupdf.open(out) as doc:
        pix = doc[0].get_pixmap(alpha=False)
        corner = pix.pixel(2, 2)
        center = pix.pixel(pix.width // 2, pix.height // 2)
    assert corner == (255, 255, 255)
    assert center[0] > 150 and center[1] < 120


def test_exif_orientation_is_applied(tmp_path):
    path = tmp_path / "rotated.jpg"
    image = Image.new("RGB", (400, 300), (10, 120, 200))
    exif = Image.Exif()
    exif[274] = 6  # 顺时针旋转 90° 后才是正确方向
    image.save(path, exif=exif)
    assert probe_image(path)[:2] == (300, 400)

    out = tmp_path / "out.pdf"
    build_images_pdf([path], out, page_mode="image")
    rect = _page_rect(out)
    assert rect.width == pytest.approx(225, abs=0.01)
    assert rect.height == pytest.approx(300, abs=0.01)


def test_manual_rotation_swaps_dimensions(tmp_path):
    image = _make_image(tmp_path / "wide.jpg", (400, 300))
    assert probe_image(image, rotation=90)[:2] == (300, 400)
    out = tmp_path / "out.pdf"
    build_images_pdf([image], out, page_mode="image", rotations={str(image): 90})
    rect = _page_rect(out)
    assert rect.width == pytest.approx(225, abs=0.01)
    assert rect.height == pytest.approx(300, abs=0.01)


def test_transparent_png_is_flattened_to_white(tmp_path):
    path = tmp_path / "alpha.png"
    image = Image.new("RGBA", (40, 40), (255, 0, 0, 0))
    for x in range(20, 40):
        for y in range(20, 40):
            image.putpixel((x, y), (255, 0, 0, 255))
    image.save(path)
    loaded = load_image(path)
    try:
        assert loaded.mode == "RGB"
        assert loaded.getpixel((0, 0)) == (255, 255, 255)
        assert loaded.getpixel((30, 30)) == (255, 0, 0)
    finally:
        loaded.close()


def test_multiple_images_produce_one_page_each(tmp_path):
    first = _make_image(tmp_path / "a.jpg", (400, 300))
    second = _make_image(tmp_path / "b.jpg", (300, 400))
    out = tmp_path / "out.pdf"
    assert build_images_pdf([first, second], out) == 2
    with pymupdf.open(out) as doc:
        assert doc.page_count == 2


def test_corrupt_image_reports_file_name(tmp_path):
    bad = tmp_path / "broken.jpg"
    bad.write_bytes(b"not a real image")
    with pytest.raises(RuntimeError, match=r"broken\.jpg"):
        build_images_pdf([bad], tmp_path / "out.pdf")


def test_empty_list_is_rejected(tmp_path):
    with pytest.raises(ValueError):
        build_images_pdf([], tmp_path / "out.pdf")

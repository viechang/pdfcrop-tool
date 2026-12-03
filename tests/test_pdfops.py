"""PDF 核心操作测试：拼版顺序、改写/擦除、续页、旋转页、布局导出。"""

from __future__ import annotations

import pymupdf
import pytest

from pdfcrop.models import Card, Rect, Selection, TextEdit
from pdfcrop.pdfops import (
    compose_pdf,
    compose_pdf_bytes,
    create_sample_pdf,
    export_layout,
    render_selection_image,
)


@pytest.fixture()
def source_doc():
    doc = pymupdf.open()
    for i in range(3):
        page = doc.new_page(width=595, height=842)
        page.draw_rect(pymupdf.Rect(40, 40, 555, 802), color=(0, 0, 0), width=1)
        for j in range(20):
            page.insert_text((55, 75 + j * 36), f"Page {i + 1} Line {j + 1} sample text", fontsize=11, fontname="helv")
        page.insert_text((100, 150), f"MARKER_PAGE_{i + 1}", fontsize=12, fontname="helv", color=(0, 0, 1))
        page.draw_rect(pymupdf.Rect(80, 120 + i * 10, 500, 220 + i * 10), color=(1, 0, 0), fill=(1, 0.9, 0.9), width=1)
    yield doc
    doc.close()


def _sel(page: int, x0: float, y0: float, x1: float, y1: float, edits=None) -> Selection:
    return Selection(page, Rect(x0, y0, x1, y1), edits or [])


def _text_of(path) -> str:
    with pymupdf.open(str(path)) as doc:
        return "".join(page.get_text() for page in doc)


def test_compose_groups_short_selections_on_one_page(source_doc, tmp_path):
    out = tmp_path / "out.pdf"
    selections = []
    for pno in range(3):
        selections.append(_sel(pno, 80, 100, 500, 200))
        selections.append(_sel(pno, 80, 250, 500, 350))
    pages, total = compose_pdf(source_doc, selections, out)
    assert total == 6
    assert pages == 1

    with pymupdf.open(str(out)) as doc:
        assert doc.page_count == 1
        assert abs(doc[0].rect.width - 595) < 0.1
        assert abs(doc[0].rect.height - 842) < 0.1
        text = doc[0].get_text()
        assert "sample text" in text
        assert all(f"MARKER_PAGE_{i + 1}" in text for i in range(3))
        blocks = [b for b in doc[0].get_text("blocks") if b[4].strip()]
        assert min(b[0] for b in blocks) < 10  # 左对齐


def test_compose_respects_list_order(source_doc, tmp_path):
    out = tmp_path / "order.pdf"
    compose_pdf(source_doc, [_sel(2, 80, 100, 500, 200), _sel(0, 80, 100, 500, 200)], out)
    text = _text_of(out)
    assert text.find("MARKER_PAGE_3") < text.find("MARKER_PAGE_1")


def test_text_edit_replaces_original(source_doc, tmp_path):
    out = tmp_path / "edit.pdf"
    edit = TextEdit(Rect(18, 40, 180, 66), "NEW_NO_1", 14)
    compose_pdf(source_doc, [_sel(0, 80, 100, 500, 200, [edit])], out)
    text = _text_of(out)
    assert "NEW_NO_1" in text
    assert "MARKER_PAGE_1" not in text


def test_erase_removes_only_target_area(source_doc, tmp_path):
    out = tmp_path / "erase.pdf"
    edit = TextEdit(Rect(18, 40, 180, 66), "", 0)
    compose_pdf(source_doc, [_sel(0, 80, 100, 500, 200, [edit])], out)
    text = _text_of(out)
    assert "MARKER_PAGE_1" not in text
    assert "sample text" in text


def test_chinese_edit_roundtrip(source_doc, tmp_path):
    out = tmp_path / "cn.pdf"
    edit = TextEdit(Rect(18, 40, 180, 66), "第1题", 14)
    compose_pdf(source_doc, [_sel(0, 80, 100, 500, 200, [edit])], out)
    assert "第1题" in _text_of(out)


def test_tall_selections_paginate(source_doc, tmp_path):
    out = tmp_path / "big.pdf"
    selections = [_sel(pno, 80, 20, 500, 520) for pno in range(3)]
    pages, total = compose_pdf(source_doc, selections, out)
    assert (total, pages) == (3, 3)
    with pymupdf.open(str(out)) as doc:
        assert doc.page_count == 3
        assert all(abs(doc[i].rect.width - 595) < 0.1 for i in range(3))


def test_compose_merges_multiple_documents(tmp_path):
    d1 = pymupdf.open()
    d1.new_page(width=300, height=400).insert_text((20, 50), "DOC_ONE_MARK", fontsize=14, fontname="helv")
    d2 = pymupdf.open()
    d2.new_page(width=300, height=400).insert_text((20, 50), "DOC_TWO_MARK", fontsize=14, fontname="helv")
    merged = pymupdf.open()
    merged.insert_pdf(d1)
    merged.insert_pdf(d2)
    out = tmp_path / "multi.pdf"
    compose_pdf(merged, [_sel(0, 0, 0, 300, 100), _sel(1, 0, 0, 300, 100)], out)
    text = _text_of(out)
    assert "DOC_ONE_MARK" in text and "DOC_TWO_MARK" in text
    d1.close()
    d2.close()
    merged.close()


def test_compose_handles_rotated_page(tmp_path):
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    page.insert_text((100, 300), "ROTATED PAGE TEXT", fontsize=20, fontname="helv")
    page.set_rotation(90)
    rw, rh = page.rect.width, page.rect.height
    out = tmp_path / "rot.pdf"
    compose_pdf(doc, [_sel(0, 50, 50, min(700, rw - 20), min(400, rh - 20))], out)
    with pymupdf.open(str(out)) as result:
        assert abs(result[0].rect.width - rw) < 0.1
        assert abs(result[0].rect.height - rh) < 0.1
    doc.close()


def test_compose_with_no_selections_writes_nothing(source_doc, tmp_path):
    out = tmp_path / "empty.pdf"
    assert compose_pdf(source_doc, [], out) == (0, 0)
    assert not out.exists()


def test_compose_pdf_bytes_roundtrip(source_doc):
    data, pages, total = compose_pdf_bytes(source_doc, [_sel(0, 80, 100, 500, 200)])
    assert data.startswith(b"%PDF")
    assert (pages, total) == (1, 1)
    with pymupdf.open(stream=data, filetype="pdf") as doc:
        assert "sample text" in doc[0].get_text()


def test_compose_pdf_bytes_with_no_selections(source_doc):
    assert compose_pdf_bytes(source_doc, []) == (b"", 0, 0)


def test_export_layout_places_cards(source_doc, tmp_path):
    out = tmp_path / "layout.pdf"
    selections = [_sel(0, 80, 100, 500, 200), _sel(1, 80, 100, 500, 200)]
    pages = [[Card(0, 30, 40, 250, 50), Card(1, 300, 120, 250, 50)]]
    assert export_layout(source_doc, selections, pages, out) == 1
    with pymupdf.open(str(out)) as doc:
        assert abs(doc[0].rect.width - 595) < 0.1
        assert abs(doc[0].rect.height - 842) < 0.1
        blocks = doc[0].get_text("blocks")
        assert any(b[0] < 200 and "MARKER_PAGE_1" in b[4] for b in blocks)
        assert any(b[0] > 250 and "MARKER_PAGE_2" in b[4] for b in blocks)


def test_export_layout_with_base_document(source_doc, tmp_path):
    base = pymupdf.open()
    base_page = base.new_page(width=400, height=600)
    base_page.insert_text((30, 40), "BASE_SHEET_TEXT", fontsize=12, fontname="helv")
    out = tmp_path / "layout_base.pdf"
    pages = [[Card(0, 20, 20, 200, 80)]]
    assert export_layout(source_doc, [_sel(0, 80, 100, 500, 200)], pages, out, base_doc=base) == 1
    with pymupdf.open(str(out)) as doc:
        assert doc.page_count == 1
        text = doc[0].get_text()
        assert "BASE_SHEET_TEXT" in text
        assert "MARKER_PAGE_1" in text
    base.close()


def test_export_layout_empty_canvas_returns_zero(source_doc, tmp_path):
    out = tmp_path / "none.pdf"
    assert export_layout(source_doc, [_sel(0, 80, 100, 500, 200)], [[]], out) == 0


def test_render_selection_image_contains_edit(source_doc):
    edit = TextEdit(Rect(18, 40, 180, 66), "NEW_NO_1", 14)
    image = render_selection_image(source_doc, _sel(0, 80, 100, 500, 200, [edit]))
    assert image.width == pytest.approx(420 * 2, abs=2)
    assert image.height == pytest.approx(100 * 2, abs=2)


def test_create_sample_pdf(tmp_path):
    path = create_sample_pdf(tmp_path / "sample.pdf")
    with pymupdf.open(str(path)) as doc:
        assert doc.page_count == 2
        assert "示例作业" in doc[0].get_text()

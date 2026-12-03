"""PDF 核心操作：文字改写/擦除、按序拼版、布局导出与页面渲染。

所有函数都只依赖 PyMuPDF 与 Pillow，不依赖 tkinter，可脱离 GUI 测试。
"""

from __future__ import annotations

import os
from collections.abc import Sequence
from pathlib import Path

import pymupdf
from PIL import Image

from .models import Card, Selection, TextEdit

CJK_FONT = "china-s"  # PyMuPDF 内置简体中文字体
LATIN_FONT = "helv"  # 内置 Helvetica
PAGE_GAP = 6.0  # 按序拼版时相邻选区之间的垂直留白（pt）


def _font_for(text: str) -> str:
    return CJK_FONT if any(ord(ch) > 127 for ch in text) else LATIN_FONT


def apply_edits(
    page: pymupdf.Page,
    edits: Sequence[TextEdit],
    offset_x: float = 0.0,
    offset_y: float = 0.0,
    scale_x: float = 1.0,
    scale_y: float | None = None,
) -> None:
    """在目标页上应用文字修改 / 擦除。

    edits 的坐标相对选区左上角（单位 pt，未缩放）。
    offset_x/y 为选区在目标页上的左上角位置；scale_x/scale_y 为选区缩放比。
    先对所有区域做白底 redaction，再写入新文字，保证「擦掉重写」真实生效。
    """
    if scale_y is None:
        scale_y = scale_x
    placed: list[tuple[pymupdf.Rect, TextEdit]] = []
    for edit in edits:
        r = edit.rect
        rect = pymupdf.Rect(
            offset_x + r.x0 * scale_x,
            offset_y + r.y0 * scale_y,
            offset_x + r.x1 * scale_x,
            offset_y + r.y1 * scale_y,
        )
        if not rect.is_empty:
            placed.append((rect, edit))
    if not placed:
        return

    for rect, _edit in placed:
        page.add_redact_annot(rect, fill=(1, 1, 1))
    page.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_NONE)

    for rect, edit in placed:
        if edit.is_erase:
            continue
        size = max(6.0, edit.font_size * min(scale_x, scale_y))
        baseline = min(rect.y1 - 1.0, rect.y0 + size * 0.85)
        page.insert_text(
            (rect.x0, baseline),
            edit.text,
            fontsize=size,
            fontname=_font_for(edit.text),
            color=(0, 0, 0),
            overlay=True,
        )


def _compose_document(
    doc: pymupdf.Document,
    selections: Sequence[Selection],
) -> tuple[pymupdf.Document | None, int]:
    """构建拼版结果文档（内存中），返回 (文档, 选区总数)；无选区时返回 (None, 0)。"""
    out = pymupdf.open()
    if not selections:
        out.close()
        return None, 0

    base = doc[selections[0].page].rect
    page_w, page_h = base.width, base.height
    out_page = out.new_page(width=page_w, height=page_h)
    cursor_y = 0.0
    total = 0

    for sel in selections:
        clip = pymupdf.Rect(*sel.rect.to_list())
        if clip.is_empty or clip.width <= 0 or clip.height <= 0:
            continue

        # 选区超出纸张时等比缩小，避免内容被裁掉
        scale = 1.0
        if clip.width > page_w:
            scale = page_w / clip.width
        if clip.height * scale > page_h:
            scale = min(scale, page_h / clip.height)
        w, h = clip.width * scale, clip.height * scale

        # 当前页放不下就另起一页
        if cursor_y > 0 and cursor_y + h > page_h:
            out_page = out.new_page(width=page_w, height=page_h)
            cursor_y = 0.0

        dest = pymupdf.Rect(0.0, cursor_y, w, cursor_y + h)
        out_page.show_pdf_page(dest, doc, sel.page, clip=clip)
        if sel.edits:
            apply_edits(out_page, sel.edits, 0.0, cursor_y, scale)
        cursor_y += h + PAGE_GAP
        total += 1
    return out, total


def compose_pdf(
    doc: pymupdf.Document,
    selections: Sequence[Selection],
    out_path: str | os.PathLike[str],
) -> tuple[int, int]:
    """按 selections 顺序把所有选区自上而下、左对齐拼版导出为新 PDF。

    以第一个选区所在页的尺寸作为输出纸张尺寸（保持 pt 单位）；
    当前页放不下时另起一页。返回 (输出页数, 选区总数)；
    无选区时不写文件，返回 (0, 0)。
    """
    out, total = _compose_document(doc, selections)
    if out is None:
        return 0, 0
    pages = out.page_count
    out.save(os.fspath(out_path), garbage=4, deflate=True)
    out.close()
    return pages, total


def compose_pdf_bytes(
    doc: pymupdf.Document,
    selections: Sequence[Selection],
) -> tuple[bytes, int, int]:
    """同 compose_pdf，但把结果留在内存里（PyMuPDF 2.x 流式文档）。

    返回 (PDF 字节, 输出页数, 选区总数)；无选区时返回 (b"", 0, 0)。
    导出预览与最终保存复用同一份字节，无需临时文件。
    """
    out, total = _compose_document(doc, selections)
    if out is None:
        return b"", 0, 0
    pages = out.page_count
    data = out.tobytes(garbage=4, deflate=True)
    out.close()
    return data, pages, total


def export_layout(
    doc: pymupdf.Document,
    selections: Sequence[Selection],
    pages: Sequence[Sequence[Card]],
    out_path: str | os.PathLike[str],
    base_doc: pymupdf.Document | None = None,
) -> int:
    """按工作台画布布局导出 PDF，返回输出页数。

    - 有底稿：先复制底稿全部页面，再把卡片按比例叠加到对应页；
    - 无底稿：以第一个有效选区所在页的尺寸新建空白页，只放卡片。
    """
    out = pymupdf.open()

    if base_doc is not None:
        if base_doc.page_count == 0:
            out.close()
            return 0
        out.insert_pdf(base_doc)
        ref = base_doc[0].rect
        ref_w, ref_h = ref.width, ref.height
        for pi, cards in enumerate(pages):
            if pi >= out.page_count:
                break
            page = out[pi]
            pr = page.rect
            # 底稿页尺寸可能与参考页不同，按比例换算卡片坐标
            sx = pr.width / ref_w if ref_w else 1.0
            sy = pr.height / ref_h if ref_h else 1.0
            for card in cards:
                if not 0 <= card.item < len(selections):
                    continue
                sel = selections[card.item]
                clip = pymupdf.Rect(*sel.rect.to_list())
                x, y = card.x * sx, card.y * sy
                w, h = card.w * sx, card.h * sy
                if w <= 0 or h <= 0:
                    continue
                page.show_pdf_page(pymupdf.Rect(x, y, x + w, y + h), doc, sel.page, clip=clip)
                if sel.edits:
                    apply_edits(page, sel.edits, x, y, w / clip.width, h / clip.height)
        count = out.page_count
        out.save(os.fspath(out_path), garbage=4, deflate=True)
        out.close()
        return count

    # 无底稿：找第一个有效卡片来确定纸张尺寸
    base_rect = None
    for cards in pages:
        for card in cards:
            if 0 <= card.item < len(selections):
                base_rect = doc[selections[card.item].page].rect
                break
        if base_rect is not None:
            break
    if base_rect is None:
        out.close()
        return 0

    page_w, page_h = base_rect.width, base_rect.height
    for cards in pages:
        page = out.new_page(width=page_w, height=page_h)
        for card in cards:
            if not 0 <= card.item < len(selections):
                continue
            sel = selections[card.item]
            clip = pymupdf.Rect(*sel.rect.to_list())
            if card.w <= 0 or card.h <= 0:
                continue
            page.show_pdf_page(pymupdf.Rect(card.x, card.y, card.right, card.bottom), doc, sel.page, clip=clip)
            if sel.edits:
                apply_edits(page, sel.edits, card.x, card.y, card.w / clip.width, card.h / clip.height)
    count = out.page_count
    out.save(os.fspath(out_path), garbage=4, deflate=True)
    out.close()
    return count


def render_page_image(doc: pymupdf.Document, page_no: int, zoom: float = 1.0) -> Image.Image:
    """把整页渲染成 PIL 图像。"""
    pix = doc[page_no].get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), alpha=False)
    return Image.frombytes("RGB", (pix.width, pix.height), pix.samples)


def render_selection_image(doc: pymupdf.Document, sel: Selection, zoom: float = 2.0) -> Image.Image:
    """把单个选区（含改写/擦除效果）渲染成 PIL 图像。"""
    clip = pymupdf.Rect(*sel.rect.to_list())
    with pymupdf.open() as tmp:
        page = tmp.new_page(width=clip.width, height=clip.height)
        page.show_pdf_page(page.rect, doc, sel.page, clip=clip)
        if sel.edits:
            apply_edits(page, sel.edits)
        pix = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), alpha=False)
        return Image.frombytes("RGB", (pix.width, pix.height), pix.samples)


def create_sample_pdf(path: str | os.PathLike[str]) -> Path:
    """生成一份 2 页示例作业，供新用户练习框选与导出。"""
    doc = pymupdf.open()
    for i in range(2):
        page = doc.new_page(width=595, height=842)
        page.insert_text((60, 62), f"示例作业 · 第 {i + 1} 页", fontsize=18, fontname=CJK_FONT, color=(0, 0, 0))
        for j in range(4):
            y = 110 + j * 165
            page.draw_rect(pymupdf.Rect(50, y, 545, y + 135), color=(0.75, 0.75, 0.75), width=0.8)
            page.insert_text(
                (66, y + 30),
                f"第 {j + 1 + i * 4} 题  试着把这一块框选出来",
                fontsize=13,
                fontname=CJK_FONT,
                color=(0, 0, 0),
            )
            page.insert_text(
                (66, y + 62),
                "可以改题号、擦掉不要的字，或拖进拼版工作台自由排版。",
                fontsize=10,
                fontname=CJK_FONT,
                color=(0.2, 0.2, 0.2),
            )
        page.insert_text((60, 805), f"第 {i + 1} 页", fontsize=10, fontname=CJK_FONT, color=(0.4, 0.4, 0.4))
    doc.save(os.fspath(path))
    doc.close()
    return Path(path)

"""工程文件（.pdfcrop）读写与「最近打开」记录。

工程格式与 1.x 版完全兼容：仍是 JSON，`format`/`version` 字段不变，
旧版保存的工程可以直接打开。
"""

from __future__ import annotations

import contextlib
import json
import os
import tempfile
import time
from collections.abc import Sequence
from pathlib import Path

from .models import Card, Rect, Selection, TextEdit, WorkbenchState

FORMAT = "PDFCropTool Project"
VERSION = 1
EXT = ".pdfcrop"
MAX_RECENT = 5
RECENT_FILE = Path(tempfile.gettempdir()) / "PDFCropTool_recent.json"


# ── 工程文件读写 ─────────────────────────────────────────────


def build_project(
    doc_paths: Sequence[str],
    selections: Sequence[Selection],
    workbench: WorkbenchState | None = None,
    view: dict | None = None,
) -> dict:
    """把内存状态组装成可序列化的 dict。"""
    items = [[int(sel.page), sel.rect.to_list(), [edit.to_list() for edit in sel.edits]] for sel in selections]
    wb = None
    if workbench is not None:
        wb = {
            "pages": [[card.to_dict() for card in cards] for cards in workbench.pages],
            "base_path": workbench.base_path or "",
        }
    return {
        "format": FORMAT,
        "version": VERSION,
        "saved_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "pdf_paths": [os.path.abspath(p) for p in doc_paths],
        "items": items,
        "workbench": wb,
        "view": view or {},
    }


def save_project(path: str | os.PathLike[str], data: dict) -> str:
    Path(path).write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return os.fspath(path)


def load_project(path: str | os.PathLike[str]) -> dict:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(data, dict) or data.get("format") != FORMAT:
        raise ValueError("这不是 PDFCropTool 工程文件。")
    if int(data.get("version", 0)) > VERSION:
        raise ValueError("工程文件由更新版本保存，请升级软件后再打开。")
    return data


def restore(data: dict, page_count: int) -> tuple[list[Selection], WorkbenchState | None, int]:
    """校验并还原选区与工作台布局。

    返回 (selections, workbench_state, dropped)；
    页码越界、尺寸非法或结构损坏的选区会被丢弃并计数。
    """
    selections: list[Selection] = []
    dropped = 0
    for raw in data.get("items", []):
        try:
            page = int(raw[0])
            coords = [float(v) for v in raw[1]]
            rect = Rect(coords[0], coords[1], coords[2], coords[3])
        except TypeError, ValueError, IndexError:
            dropped += 1
            continue
        if page < 0 or page >= page_count or not rect.is_valid():
            dropped += 1
            continue
        edits: list[TextEdit] = []
        for entry in raw[2] if len(raw) > 2 else []:
            try:
                edits.append(TextEdit.from_sequence(entry))
            except TypeError, ValueError, IndexError:
                continue
        selections.append(Selection(page, rect, edits))

    workbench = None
    raw_wb = data.get("workbench")
    if raw_wb:
        pages: list[list[Card]] = []
        for row in raw_wb.get("pages") or []:
            cards = []
            for entry in row or []:
                try:
                    card = Card.from_dict(entry)
                except KeyError, TypeError, ValueError:
                    continue
                # 丢弃指向已失效选区的卡片，避免布局引用越界索引
                if 0 <= card.item < len(selections):
                    cards.append(card)
            pages.append(cards)
        workbench = WorkbenchState(pages=pages or [[]], base_path=str(raw_wb.get("base_path") or ""))
    return selections, workbench, dropped


# ── 最近打开工程列表 ─────────────────────────────────────────


def load_recent() -> list[str]:
    try:
        items = json.loads(RECENT_FILE.read_text(encoding="utf-8"))
    except OSError, ValueError:
        return []
    if not isinstance(items, list):
        return []
    return [p for p in items if isinstance(p, str) and os.path.isfile(p)][:MAX_RECENT]


def add_recent(path: str | os.PathLike[str]) -> None:
    path = os.path.abspath(os.fspath(path))
    items = [p for p in load_recent() if p != path]
    items.insert(0, path)
    with contextlib.suppress(OSError):
        RECENT_FILE.write_text(json.dumps(items[:MAX_RECENT], ensure_ascii=False, indent=2), encoding="utf-8")


def clear_recent() -> None:
    with contextlib.suppress(OSError):
        RECENT_FILE.unlink(missing_ok=True)

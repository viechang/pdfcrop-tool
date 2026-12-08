"""开发辅助：启动应用并截取主窗口/工作台截图，便于核对界面布局。

用法：
    .venv/Scripts/python.exe tools/capture_screens.py [输出目录]
"""

from __future__ import annotations

import ctypes
import ctypes.wintypes
import sys
import tempfile
import time
import tkinter as tk
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import pymupdf
from PIL import Image, ImageDraw, ImageGrab

from pdfcrop import dpi, pdfops
from pdfcrop.app import App
from pdfcrop.imgpdf import ImageToPdfDialog
from pdfcrop.models import Card, Rect, Selection, TextEdit
from pdfcrop.widgets import PreviewDialog, build_text_dialog


def _top_level_hwnd(window: tk.Misc) -> int:
    """找到该 Tk 窗口自己的顶层 HWND（对话框的 owner 是主窗口，不能用 GetParent 链）。"""
    user32 = ctypes.windll.user32  # type: ignore[attr-defined]
    hwnd = int(window.winfo_id())
    root_hwnd = user32.GetAncestor(hwnd, 2)  # GA_ROOT：同一窗口树的根，不含 owner
    return int(root_hwnd) if root_hwnd else hwnd


def grab_window(window: tk.Misc, path: Path) -> None:
    window.update_idletasks()
    window.lift()
    window.wm_attributes("-topmost", True)
    window.update()
    time.sleep(0.8)
    window.update()  # 让 after() 里的防抖重绘/布局在截图前完成
    try:
        # 置顶后按屏幕区域截整窗（含标题栏/菜单栏）
        hwnd = _top_level_hwnd(window)
        rect = ctypes.wintypes.RECT()
        ctypes.windll.user32.GetWindowRect(hwnd, ctypes.byref(rect))  # type: ignore[attr-defined]
        image = ImageGrab.grab(bbox=(rect.left, rect.top, rect.right, rect.bottom), all_screens=True)
    except Exception:
        x, y = window.winfo_rootx(), window.winfo_rooty()
        w, h = window.winfo_width(), window.winfo_height()
        image = ImageGrab.grab(bbox=(x, y, x + w, y + h), all_screens=True)
    window.wm_attributes("-topmost", False)
    image.save(path)
    print(f"saved {path}  ({image.width}x{image.height})")


def _make_worksheet(path: Path) -> None:
    """画一张示意图充当“手机拍的试卷”，供图片转 PDF 截图使用。"""
    image = Image.new("RGB", (1200, 1600), (255, 255, 255))
    draw = ImageDraw.Draw(image)
    draw.rectangle((60, 60, 1140, 160), outline=(120, 120, 120), width=3)
    for i in range(4):
        top = 210 + i * 330
        draw.rectangle((60, top, 1140, top + 280), outline=(170, 170, 170), width=3)
        for line in range(3):
            y = top + 50 + line * 72
            draw.line((100, y, 900, y), fill=(200, 200, 200), width=4)
    image.save(path, quality=88)


def main() -> None:
    dpi.enable_dpi_awareness()
    out = Path(sys.argv[1] if len(sys.argv) > 1 else "screenshots")
    out.mkdir(parents=True, exist_ok=True)

    root = tk.Tk()
    app = App(root)
    root.update()

    # 主窗口：载入示例 + 两个选区 + 一条改写记录
    app.load_sample()
    app.selections.append(Selection(0, Rect(60, 110, 530, 230)))
    app.selections.append(Selection(0, Rect(60, 275, 530, 395)))
    app.selections[0].edits.append(TextEdit(Rect(6, 16, 120, 40), "第1题", 13))
    app.selected = 0
    app.refresh_list()
    app.render_page()
    app.render_preview(0)
    root.update()
    grab_window(root, out / "main_window.png")

    # 关于对话框（自绘，与界面同字体）
    about = build_text_dialog(
        root,
        "调整截图用·关于",
        "创意来源：叶腾飞（原版 1.1.0）\n作者：张悦\n邮箱：viechang@foxmail.com\n"
        "版本：2.1.0（Python 3.14 重构版）\n"
        "许可：PolyForm Noncommercial 1.0.0\n　　　源码开放 · 免费使用 · 禁止商用",
        heading="PDF 选区裁剪合并工具",
    )
    about.title("关于")
    grab_window(about, out / "about.png")
    about.destroy()

    # 导出预览：多选区左对齐、自动续页
    data, _pages, nrects = pdfops.compose_pdf_bytes(app.doc, app.selections)
    preview = PreviewDialog(root, data, nrects, nedits=1)
    root.update()
    grab_window(preview, out / "export_preview.png")
    preview.destroy()

    # 图片转 PDF 对话框
    shot_dir = Path(tempfile.mkdtemp(prefix="pdfcrop-screen-"))
    first, second = shot_dir / "试卷正面.jpg", shot_dir / "试卷背面.jpg"
    _make_worksheet(first)
    _make_worksheet(second)
    img_dialog = ImageToPdfDialog(app)
    img_dialog.paths = [str(first), str(second)]
    img_dialog._refresh(select=0)
    root.update()
    grab_window(img_dialog, out / "image_to_pdf.png")
    img_dialog.close()

    # 工作台：两张卡片摆到画布上
    app.open_workbench()
    workbench = app.workbench
    workbench.update_idletasks()
    workbench.pages[0].append(Card(0, 40, 60, 420, 130))
    workbench.pages[0].append(Card(1, 60, 240, 420, 130))
    workbench.selected = 0
    workbench.redraw()
    root.update()
    grab_window(workbench, out / "workbench.png")
    workbench.destroy()

    # 工作台底稿模式：把示例作业当背景，选区叠在试卷页上
    app.open_workbench()
    base = app.workbench
    base.update_idletasks()
    base.apply_base_document(pymupdf.open(app.sample_path), app.sample_path)
    base.pages[0].append(Card(0, 75, 430, 470, 120))
    base.selected = 0
    base.redraw()
    root.update()
    grab_window(base, out / "workbench_base.png")
    base.destroy()

    root.destroy()


if __name__ == "__main__":
    main()

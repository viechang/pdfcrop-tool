"""开发辅助：启动应用并截取主窗口/工作台截图，便于核对界面布局。

用法：
    .venv/Scripts/python.exe tools/capture_screens.py [输出目录]
"""

from __future__ import annotations

import contextlib
import ctypes
import ctypes.wintypes
import sys
import time
import tkinter as tk
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from PIL import ImageGrab

from pdfcrop.app import App
from pdfcrop.models import Card, Rect, Selection, TextEdit
from pdfcrop.widgets import build_text_dialog


def _top_level_hwnd(window: tk.Misc) -> int:
    """沿父窗口链找到 Tk toplevel 的顶层 HWND。"""
    user32 = ctypes.windll.user32  # type: ignore[attr-defined]
    hwnd = int(window.winfo_id())
    while True:
        parent = user32.GetParent(hwnd)
        if not parent:
            return hwnd
        hwnd = parent


def grab_window(window: tk.Misc, path: Path) -> None:
    window.update_idletasks()
    window.lift()
    window.wm_attributes("-topmost", True)
    window.update()
    time.sleep(0.8)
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


def _enable_dpi_awareness() -> None:
    """让 ctypes/Tk/ImageGrab 使用同一套物理像素坐标。"""
    with contextlib.suppress(Exception):
        ctypes.windll.shcore.SetProcessDpiAwareness(2)  # type: ignore[attr-defined]
        return
    with contextlib.suppress(Exception):
        ctypes.windll.user32.SetProcessDPIAware()  # type: ignore[attr-defined]


def main() -> None:
    _enable_dpi_awareness()
    out = Path(sys.argv[1] if len(sys.argv) > 1 else "screenshots")
    out.mkdir(parents=True, exist_ok=True)

    root = tk.Tk()
    app = App(root)
    root.geometry("1320x980")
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
        "关于",
        "创意来源：叶腾飞（原版 1.1.0）\n作者：张悦\n邮箱：viechang@foxmail.com\n"
        "版本：2.0.0（Python 3.14 重构版）\n"
        "许可：PolyForm Noncommercial 1.0.0\n　　　源码开放 · 免费使用 · 禁止商用",
        heading="PDF 选区裁剪合并工具",
    )
    grab_window(about, out / "about.png")
    about.destroy()

    # 工作台：两张卡片摆到画布上
    app.open_workbench()
    workbench = app.workbench
    workbench.geometry("1360x940")
    workbench.update_idletasks()
    workbench.pages[0].append(Card(0, 40, 60, 420, 130))
    workbench.pages[0].append(Card(1, 60, 240, 420, 130))
    workbench.selected = 0
    workbench.redraw()
    root.update()
    grab_window(workbench, out / "workbench.png")

    workbench.destroy()
    root.destroy()


if __name__ == "__main__":
    main()

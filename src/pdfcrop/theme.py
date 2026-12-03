"""统一配色、字体与 ttk 样式，保证两个窗口观感一致。"""

from __future__ import annotations

import contextlib
import tkinter as tk
from tkinter import font as tkfont
from tkinter import ttk

FONT_FAMILY = "Microsoft YaHei UI"
FONT_SIZE = 10
FONT = (FONT_FAMILY, FONT_SIZE)
FONT_SMALL = (FONT_FAMILY, 9)
FONT_LIST = (FONT_FAMILY, 9)
FONT_HEADING = (FONT_FAMILY, 12, "bold")
FONT_TITLE = (FONT_FAMILY, 16)

# 这些命名字体决定原生菜单、messagebox 等标准对话框的字号
_NAMED_FONTS = (
    "TkDefaultFont",
    "TkTextFont",
    "TkMenuFont",
    "TkHeadingFont",
    "TkTooltipFont",
    "TkIconFont",
    "TkCaptionFont",
    "TkSmallCaptionFont",
)

BG = "#f4f6f9"  # 窗口背景
PANEL = "#ffffff"  # 列表/预览底色
BORDER = "#d5dae2"
TEXT = "#1f2937"
MUTED = "#66707d"
ACCENT = "#2563eb"
ACCENT_HOVER = "#1d4ed8"
ACCENT_PRESSED = "#1e40af"
SUCCESS = "#2e7d32"
SUCCESS_HOVER = "#256428"
SUCCESS_PRESSED = "#1f5222"
DANGER = "#d32f2f"
DANGER_HOVER = "#b71c1c"
DANGER_PRESSED = "#991414"
CANVAS_BG = "#cfd3d9"
SELECT_RECT = "#e63946"
SELECT_ACTIVE = "#e63946"
SELECT_NORMAL = "#2a9d8f"


def _colored_button(style: ttk.Style, name: str, base: str, hover: str, pressed: str) -> None:
    style.configure(
        name,
        padding=(12, 5),
        background=base,
        foreground="#ffffff",
        bordercolor=base,
        lightcolor=base,
        darkcolor=base,
        focusthickness=0,
    )
    style.map(
        name,
        background=[("disabled", "#9aa6b5"), ("pressed", pressed), ("active", hover)],
        foreground=[("disabled", "#e5e7eb")],
        bordercolor=[("disabled", "#9aa6b5")],
    )


def apply_theme(root: tk.Misc) -> ttk.Style:
    """应用 clam 主题 + 自定义样式；可重复调用（无副作用）。"""
    style = ttk.Style(root)
    if "clam" in style.theme_names():
        style.theme_use("clam")
    with contextlib.suppress(tk.TclError):
        root.configure(bg=BG)  # type: ignore[union-attr]

    # 统一原生菜单与标准对话框（messagebox 等）的字体大小
    for name in _NAMED_FONTS:
        try:
            tkfont.nametofont(name, root=root).configure(family=FONT_FAMILY, size=FONT_SIZE)
        except tk.TclError:
            continue

    style.configure(".", font=FONT, background=BG, foreground=TEXT)
    style.configure("TFrame", background=BG)
    style.configure("Panel.TFrame", background=PANEL)
    style.configure("TLabel", background=BG, foreground=TEXT)
    style.configure("Muted.TLabel", background=BG, foreground=MUTED, font=FONT_SMALL)
    style.configure("Status.TLabel", background=BG, foreground=MUTED)

    style.configure(
        "TButton",
        padding=(10, 4),
        background="#f7f8fa",
        bordercolor=BORDER,
        lightcolor="#f7f8fa",
        darkcolor="#e3e7ee",
        focusthickness=0,
    )
    style.map(
        "TButton",
        background=[("disabled", "#f1f2f4"), ("pressed", "#dfe4ea"), ("active", "#e9edf3")],
        foreground=[("disabled", "#a8adb5")],
    )
    _colored_button(style, "Accent.TButton", ACCENT, ACCENT_HOVER, ACCENT_PRESSED)
    _colored_button(style, "Success.TButton", SUCCESS, SUCCESS_HOVER, SUCCESS_PRESSED)
    _colored_button(style, "Danger.TButton", DANGER, DANGER_HOVER, DANGER_PRESSED)
    _colored_button(style, "ReplaceOn.TButton", ACCENT, ACCENT_HOVER, ACCENT_PRESSED)
    _colored_button(style, "EraseOn.TButton", DANGER, DANGER_HOVER, DANGER_PRESSED)
    style.configure("Compact.TButton", padding=(6, 4))
    style.configure("ReplaceOn.TButton", padding=(6, 4))
    style.configure("EraseOn.TButton", padding=(6, 4))

    style.configure("TLabelframe", background=BG, bordercolor=BORDER, relief="solid", borderwidth=1)
    style.configure("TLabelframe.Label", background=BG, foreground=MUTED, font=FONT_SMALL)
    style.configure("TSeparator", background=BORDER)
    style.configure("TEntry", fieldbackground=PANEL, bordercolor=BORDER, padding=(6, 3))
    return style

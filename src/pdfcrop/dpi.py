"""Windows 高分屏 / 缩放适配。

必须在创建 ``tk.Tk()`` 之前调用 :func:`enable_dpi_awareness`：
声明「每显示器 DPI 感知」后，Tk 9 会把 ``tk scaling`` 设为真实 DPI
（本机 175% 缩放 → 168 DPI / scaling 2.34），字体按点值正确渲染，
不会先按 96 DPI 排版再被 Windows 位图拉伸（发虚、比例失真）。

窗口与固定像素尺寸统一用 :func:`apply_window_size` / :func:`px` 按
``ui_scale`` 放大，保证 100% / 125% / 150% / 175% 等默认缩放下都能完整显示。
"""

from __future__ import annotations

import contextlib
import sys


def enable_dpi_awareness() -> None:
    """在创建 Tk 根窗口之前调用；非 Windows 平台无操作。"""
    if sys.platform != "win32":
        return
    import ctypes

    with contextlib.suppress(Exception):
        ctypes.windll.shcore.SetProcessDpiAwareness(2)  # PROCESS_PER_MONITOR_DPI_AWARE
        return
    with contextlib.suppress(Exception):
        ctypes.windll.user32.SetProcessDPIAware()  # 旧系统回退


def ui_scale(root) -> float:
    """当前显示缩放相对 96 DPI 的倍率（100% = 1.0，低 DPI 不缩小）。"""
    with contextlib.suppress(Exception):
        return max(1.0, root.winfo_fpixels("1i") / 96.0)
    return 1.0


def px(root, value: float) -> int:
    """把 96 DPI 下的设计像素值换算成当前 DPI 下的像素值。"""
    return max(1, round(value * ui_scale(root)))


def apply_window_size(root, width: int, height: int, min_width: int, min_height: int) -> None:
    """按 DPI 与屏幕可用区域设置初始窗口大小。

    参数为 96 DPI 下的设计尺寸；结果同时受屏幕宽高 94% / 92% 约束，
    避免在小屏或高缩放下窗口超出屏幕。
    """
    scale = ui_scale(root)
    screen_w = root.winfo_screenwidth()
    screen_h = root.winfo_screenheight()
    w = min(int(width * scale), int(screen_w * 0.94))
    h = min(int(height * scale), int(screen_h * 0.92))
    root.geometry(f"{w}x{h}")
    root.minsize(min(int(min_width * scale), w), min(int(min_height * scale), h))

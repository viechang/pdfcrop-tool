"""Windows 高分屏 / 缩放适配。

必须在创建 ``tk.Tk()`` 之前调用 :func:`enable_dpi_awareness`：
声明「每显示器 DPI 感知」后，Tk 9 会把 ``tk scaling`` 设为真实 DPI
（本机 175% 缩放 → 168 DPI / scaling 2.34），字体按点值正确渲染，
不会先按 96 DPI 排版再被 Windows 位图拉伸（发虚、比例失真）。

窗口与固定像素尺寸统一用 :func:`apply_window_size` / :func:`px` 按
``ui_scale`` 放大，保证 100% / 125% / 150% / 175% 等默认缩放下都能完整显示。

子窗口位置统一用 :func:`restore_position` 初始化：优先恢复上次关闭时的位置
（越界或换屏后自动回退），否则在父窗口上居中，再次才用屏幕居中。
"""

from __future__ import annotations

import contextlib
import json
import sys
import tempfile
from pathlib import Path

PLACES_FILE = Path(tempfile.gettempdir()) / "PDFCropTool_windows.json"
MIN_VISIBLE = 120  # 恢复位置时至少要有这么多像素落在屏幕内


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


# ── 窗口位置：记忆 + 居中 ─────────────────────────────────────


def clamp_into_bounds(
    x: float, y: float, width: int, height: int, bounds: tuple[int, int, int, int]
) -> tuple[int, int]:
    """把窗口左上角夹进可用区域，保证整个窗口都在屏幕内（区域比窗口小就贴左上）。"""
    left, top, area_w, area_h = bounds
    x = max(left, min(int(x), left + area_w - width))
    y = max(top, min(int(y), top + area_h - height))
    return int(x), int(y)


def is_visible_on_bounds(x: float, y: float, width: int, height: int, bounds: tuple[int, int, int, int]) -> bool:
    """位置是否仍值得恢复：窗口与屏幕重叠部分要足够大（换屏/改缩放后不至于飘没了）。"""
    left, top, area_w, area_h = bounds
    overlap_w = min(x + width, left + area_w) - max(x, left)
    overlap_h = min(y + height, top + area_h) - max(y, top)
    return overlap_w >= min(MIN_VISIBLE, width) and overlap_h >= min(MIN_VISIBLE // 2, height)


def virtual_screen(win) -> tuple[int, int, int, int]:
    """虚拟屏幕（多显示器）可用区域的 ``(x, y, 宽, 高)``。"""
    with contextlib.suppress(Exception):
        return (
            win.winfo_vrootx(),
            win.winfo_vrooty(),
            win.winfo_vrootwidth(),
            win.winfo_vrootheight(),
        )
    return (0, 0, win.winfo_screenwidth(), win.winfo_screenheight())


def _load_places() -> dict[str, list[int]]:
    try:
        data = json.loads(PLACES_FILE.read_text(encoding="utf-8"))
    except OSError, ValueError:
        return {}
    if not isinstance(data, dict):
        return {}
    places: dict[str, list[int]] = {}
    for key, value in data.items():
        if isinstance(value, list) and len(value) == 2 and all(isinstance(v, int) for v in value):
            places[str(key)] = value
    return places


def _save_place(key: str, x: int, y: int) -> None:
    places = _load_places()
    places[key] = [int(x), int(y)]
    with contextlib.suppress(OSError):
        PLACES_FILE.write_text(json.dumps(places), encoding="utf-8")


def _parent_center(win) -> tuple[int, int] | None:
    """在父窗口（通常是主界面）上居中偏上；父窗口不可见时返回 None。"""
    parent = win.master
    if parent is None:
        return None
    with contextlib.suppress(Exception):
        parent = parent.winfo_toplevel()
        if parent is win or not parent.winfo_viewable():
            return None
        pw, ph = parent.winfo_width(), parent.winfo_height()
        ww, wh = win.winfo_width(), win.winfo_height()
        if pw < 200 or ph < 200:
            return None
        x = parent.winfo_rootx() + (pw - ww) // 2
        y = parent.winfo_rooty() + (ph - wh) // 3
        return clamp_into_bounds(x, y, ww, wh, virtual_screen(win))
    return None


def _window_size(win) -> tuple[int, int]:
    """取窗口尺寸：优先实际尺寸，布局还没算出来时退回 geometry() 里声明的尺寸。"""
    width, height = win.winfo_width(), win.winfo_height()
    if width >= 100 and height >= 100:
        return width, height
    with contextlib.suppress(Exception):
        declared = win.winfo_geometry().split("+")[0].split("x")
        if len(declared) == 2:
            width, height = int(declared[0]), int(declared[1])
    return width, height


def restore_position(win, key: str) -> None:
    """初始化窗口位置并记住它。

    顺序：上次关闭时的位置（仍在屏幕内）→ 父窗口居中 → 屏幕居中。
    之后窗口移动或关闭时把位置写回配置文件，下次打开原样恢复。
    """
    with contextlib.suppress(Exception):
        win.update_idletasks()
    with contextlib.suppress(Exception):
        width, height = _window_size(win)
        bounds = virtual_screen(win)
        saved = _load_places().get(key)
        if saved is not None and is_visible_on_bounds(*saved, width, height, bounds):
            win.geometry(f"+{saved[0]}+{saved[1]}")
        elif (center := _parent_center(win)) is not None:
            win.geometry(f"+{center[0]}+{center[1]}")
        else:
            x = bounds[0] + (bounds[2] - width) // 2
            y = bounds[1] + (bounds[3] - height) // 3
            x, y = clamp_into_bounds(x, y, width, height, bounds)
            win.geometry(f"+{x}+{y}")
        _track_position(win, key)


def _track_position(win, key: str) -> None:
    """窗口移动 / 关闭时记录位置（带防抖，避免拖动期间频繁写文件）。"""
    state: dict[str, str | None] = {"job": None}

    def save() -> None:
        state["job"] = None
        with contextlib.suppress(Exception):
            _save_place(key, win.winfo_x(), win.winfo_y())

    def on_configure(event) -> None:
        if event.widget is not win:
            return
        if state["job"]:
            with contextlib.suppress(Exception):
                win.after_cancel(state["job"])
        state["job"] = win.after(400, save)

    def on_destroy(event) -> None:
        if event.widget is win:
            save()

    win.bind("<Configure>", on_configure, add="+")
    win.bind("<Destroy>", on_destroy, add="+")

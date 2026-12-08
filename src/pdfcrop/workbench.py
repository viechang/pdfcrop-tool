"""拼版工作台：把选区拖到画布上自由排版，画布即最终 PDF。"""

from __future__ import annotations

import os
import tkinter as tk
from tkinter import filedialog, messagebox, simpledialog, ttk
from typing import TYPE_CHECKING

import pymupdf
from PIL import Image, ImageTk

from . import dpi, pdfops
from .log import logger
from .models import Card, WorkbenchState
from .theme import (
    BORDER,
    CANVAS_BG,
    FONT_LIST,
    PANEL,
    SELECT_ACTIVE,
    SELECT_NORMAL,
    apply_theme,
)
from .utils import open_folder
from .widgets import ImageViewer, ScrollableFrame, attach_tooltips

if TYPE_CHECKING:
    from .app import App

WORKBENCH_TIPS = {
    "◀": "上一页。",
    "▶": "下一页。",
    "＋ 添加页": "在末尾新增空白页（底稿模式下页数由底稿决定）。",
    "删除本页": "删除当前页上的全部卡片（底稿模式不可用）。",
    "−": "缩小画布。也可按住 Ctrl 滚动鼠标滚轮。",
    "+": "放大画布。也可按住 Ctrl 滚动鼠标滚轮。",
    "适应窗口": "让整页恰好铺满画布；窗口放大时纸张随之放大。",
    "刷新选区": "主窗口新增或调整选区后，点这里刷新左侧列表。",
    "打开底稿 PDF": "选择一份 PDF 作为画布底稿：选区叠加在它的页面上导出。",
    "隐藏选区栏": "收起左侧选区栏，把画布尽量放大；随时可以再展开。",
    "显示选区栏": "重新展开左侧选区栏。",
    "导出 PDF": "按当前画布布局导出（画布所见即所得）。",
    "返回主界面": "关闭工作台回到主窗口；布局会自动保存，不会丢失。",
}


def resize_ratio(ow: float, oh: float, dx: float, dy: float) -> float:
    """右下角等比缩放的缩放比例。

    以拖动位移更明显的那根轴计算相对变化，未拖动时返回 1.0。
    旧实现是 ``min(ow+dx, oh+dy) / max(ow, oh)``：非正方形卡片一按下
    （dx=dy≈0）比例就变成「短边/长边」，卡片会瞬间缩小，故改为按主导轴计算。
    """
    if ow <= 0 or oh <= 0:
        return 1.0
    ratio = (ow + dx) / ow if abs(dx) >= abs(dy) else (oh + dy) / oh
    return max(0.05, ratio)


class LayoutWorkbench(tk.Toplevel):
    """所见即所得拼版工作台。"""

    DEFAULT_ZOOM = 0.8
    ZOOM_MIN = 0.3
    ZOOM_MAX = 2.0

    def __init__(self, app: App):
        super().__init__(app.root)
        self.app = app
        self.doc = app.doc
        self.selections = app.selections
        self.title("拼版工作台（所见即所得）")
        dpi.apply_window_size(self, 1340, 900, 1100, 720)
        apply_theme(self)

        base_rect = self.doc[0].rect
        self.page_w, self.page_h = base_rect.width, base_rect.height
        self.zoom = self.DEFAULT_ZOOM
        self._fit_mode = True  # 默认适应窗口：窗口放大时纸张跟着放大
        self.cur_page = 0
        self.selected: int | None = None

        self.base_doc: pymupdf.Document | None = None
        self.base_path = ""
        self.pages: list[list[Card]] = [[]]
        self._restore_state(app.workbench_state)

        self.thumb_cache: dict[tuple[int, float], Image.Image] = {}
        self.base_thumb: dict[tuple[int, float], Image.Image] = {}
        self._photos: list[ImageTk.PhotoImage] = []
        self._src_photo: ImageTk.PhotoImage | None = None
        self._drag_list: tuple[int, int, int] | None = None
        self._float_win: tk.Toplevel | None = None
        self._float_photo: ImageTk.PhotoImage | None = None
        self._drag_card: tuple[str, int, tuple[float, float], tuple[float, float, float, float]] | None = None
        self._origin = (0.0, 0.0)  # 纸张左上角在画布坐标系中的位置
        self._resize_job: str | None = None

        self._build_ui()
        self._bind_events()
        if self.base_doc is not None:
            self._update_base_label()
        self.refresh_sources()
        self.redraw()

    # ── 初始化与状态恢复 ──────────────────────────────────────

    def _restore_state(self, state: WorkbenchState | None) -> None:
        """恢复上次的拼版布局与底稿。"""
        if state is None:
            return
        pages = [[Card(c.item, c.x, c.y, c.w, c.h) for c in row] for row in state.pages]
        if pages:
            self.pages = pages
        if state.base_path and os.path.isfile(state.base_path):
            try:
                base_doc = pymupdf.open(state.base_path)
            except Exception:
                logger.exception("恢复底稿失败：%s", state.base_path)
                return
            self.base_doc = base_doc
            self.base_path = state.base_path
            rect = base_doc[0].rect
            self.page_w, self.page_h = rect.width, rect.height
            while len(self.pages) < base_doc.page_count:
                self.pages.append([])
            self.pages = self.pages[: base_doc.page_count] or [[]]

    # ── 界面搭建 ──────────────────────────────────────────────

    def _build_ui(self) -> None:
        self._build_toolbar()
        self._build_statusbar()
        self._build_main()
        attach_tooltips(self, WORKBENCH_TIPS)

    def _build_toolbar(self) -> None:
        bar = ttk.Frame(self, padding=(10, 8, 10, 2))
        bar.pack(side="top", fill="x")

        ttk.Button(bar, text="◀", width=3, command=self.prev_page).pack(side="left")
        self.page_var = tk.StringVar(value="1 / 1")
        ttk.Label(bar, textvariable=self.page_var, width=8, anchor="center", style="Muted.TLabel").pack(
            side="left", padx=4
        )
        ttk.Button(bar, text="▶", width=3, command=self.next_page).pack(side="left")
        self._toolbar_separator(bar)

        ttk.Button(bar, text="＋ 添加页", command=self.add_page).pack(side="left")
        ttk.Button(bar, text="删除本页", command=self.delete_page).pack(side="left", padx=(4, 0))
        self._toolbar_separator(bar)

        ttk.Button(bar, text="−", width=3, command=lambda: self.zoom_step(-0.1)).pack(side="left")
        self.zoom_label = ttk.Label(bar, text="80%", width=6, anchor="center", style="Muted.TLabel")
        self.zoom_label.pack(side="left", padx=4)
        ttk.Button(bar, text="+", width=3, command=lambda: self.zoom_step(0.1)).pack(side="left")
        ttk.Button(bar, text="适应窗口", command=self.fit_to_window).pack(side="left", padx=(6, 0))
        self._toolbar_separator(bar)

        ttk.Button(bar, text="打开底稿 PDF", style="Accent.TButton", command=self.open_base_pdf).pack(side="left")

        # 想尽量扩大操作区时可一键收起左栏
        self.side_btn = ttk.Button(bar, text="隐藏选区栏", style="Compact.TButton", command=self.toggle_side)
        self.side_btn.pack(side="right")

    @staticmethod
    def _toolbar_separator(bar: ttk.Frame) -> None:
        ttk.Separator(bar, orient="vertical").pack(side="left", fill="y", padx=10, pady=2)

    def _build_statusbar(self) -> None:
        bar = ttk.Frame(self, padding=(10, 4, 10, 8))
        bar.pack(side="bottom", fill="x")
        self.status = tk.StringVar(value="把左侧选区拖到画布上开始排版")
        ttk.Label(bar, textvariable=self.status, style="Status.TLabel", anchor="w").pack(
            side="left", fill="x", expand=True
        )
        ttk.Button(bar, text="导出 PDF", style="Success.TButton", command=self.export).pack(side="right")
        ttk.Button(bar, text="返回主界面", command=self.close).pack(side="right", padx=(6, 0))
        self.base_label = ttk.Label(bar, text="底稿：无（白纸模式）", style="Muted.TLabel", anchor="e")
        self.base_label.pack(side="right", padx=(10, 0))

    def _build_main(self) -> None:
        main = ttk.Frame(self, padding=(10, 4, 10, 0))
        main.pack(side="top", fill="both", expand=True)
        self._main = main

        # 左栏可滚动：窗口较矮或高 DPI 时内容不会溢出被裁
        side = ScrollableFrame(main, width=dpi.px(self, 280))
        side.pack(side="left", fill="y")
        self.side = side
        left = side.body
        ttk.Label(left, text="可用选区（按住拖到右侧画布）", wraplength=dpi.px(self, 286)).pack(anchor="w", pady=(0, 4))
        self.src_list = tk.Listbox(
            left,
            height=11,
            exportselection=False,
            activestyle="none",
            font=FONT_LIST,
            bg=PANEL,
        )
        self.src_list.pack(fill="x")
        self.src_list.bind("<ButtonPress-1>", self.on_src_press)
        self.src_list.bind("<<ListboxSelect>>", self.on_src_select)
        self.src_list.bind("<Double-Button-1>", self.on_src_zoom)
        ttk.Button(left, text="刷新选区", command=self.refresh_sources).pack(fill="x", pady=(4, 6))

        ttk.Label(left, text="选区预览（点击列表查看，双击放大）", wraplength=dpi.px(self, 286)).pack(
            anchor="w", pady=(0, 4)
        )
        pv_box = tk.Frame(
            left,
            height=dpi.px(self, 230),
            bg=PANEL,
            highlightthickness=1,
            highlightbackground=BORDER,
        )
        pv_box.pack(fill="x")
        pv_box.pack_propagate(False)
        self.src_preview = tk.Label(pv_box, bg=PANEL)
        self.src_preview.pack(fill="both", expand=True)
        self.src_preview.bind("<Double-Button-1>", self.on_src_zoom)
        ttk.Label(
            left,
            text="拖动卡片：移动位置\n右下角方块：缩放大小\n选中后按 Delete：删除",
            style="Muted.TLabel",
            justify="left",
        ).pack(anchor="w", pady=6)

        mid = ttk.Frame(main)
        mid.pack(side="left", fill="both", expand=True, padx=(10, 0))
        self._mid = mid
        self.canvas = tk.Canvas(mid, bg=CANVAS_BG, highlightthickness=1, highlightbackground=BORDER)
        self.hbar = ttk.Scrollbar(mid, orient="horizontal", command=self.canvas.xview)
        self.vbar = ttk.Scrollbar(mid, orient="vertical", command=self.canvas.yview)
        self.canvas.configure(xscrollcommand=self.hbar.set, yscrollcommand=self.vbar.set)
        self.hbar.pack(side="bottom", fill="x")
        self.vbar.pack(side="right", fill="y")
        self.canvas.pack(side="left", fill="both", expand=True)
        self.canvas.bind("<ButtonPress-1>", self.on_canvas_press)
        self.canvas.bind("<B1-Motion>", self.on_canvas_motion)
        self.canvas.bind("<ButtonRelease-1>", self.on_canvas_release)
        self.canvas.bind("<Control-MouseWheel>", self.on_ctrl_wheel)
        self.canvas.bind("<Configure>", self._on_canvas_configure)

    def toggle_side(self) -> None:
        """收起/展开左侧选区栏，给画布腾出最大操作面积。"""
        if self.side.winfo_ismapped():
            self.side.pack_forget()
            self.side_btn.config(text="显示选区栏")
        else:
            self.side.pack(side="left", fill="y", before=self._mid)
            self.side_btn.config(text="隐藏选区栏")
        self.redraw()

    def _bind_events(self) -> None:
        self.protocol("WM_DELETE_WINDOW", self.close)
        self.bind("<Delete>", lambda _e: self.delete_card())
        self.bind("<B1-Motion>", self.on_global_motion)
        self.bind("<ButtonRelease-1>", self.on_global_release)
        self.bind("<Destroy>", self._on_destroy, add="+")
        dpi.restore_position(self, "workbench")

    # ── 生命周期 ──────────────────────────────────────────────

    def close(self) -> None:
        """关闭工作台回到主界面（选区数据在主界面里，不会丢失）。"""
        self.sync_state()
        self.destroy()

    def _on_destroy(self, event) -> None:
        if event.widget is not self:
            return
        if self._resize_job:
            self.after_cancel(self._resize_job)
            self._resize_job = None
        if self.base_doc is not None:
            self.base_doc.close()
            self.base_doc = None

    def sync_state(self) -> None:
        """把干净布局写回主界面，供保存工程使用。"""
        self.app.workbench_state = WorkbenchState(
            pages=[[Card(c.item, c.x, c.y, c.w, c.h) for c in row] for row in self.pages],
            base_path=self.base_path,
        )

    # ── 底稿 ──────────────────────────────────────────────────

    def open_base_pdf(self) -> None:
        """打开一份 PDF 作为画布底稿：页数与底稿一致，选区叠加在底稿页面上。"""
        path = filedialog.askopenfilename(
            title="选择底稿 PDF（选区将覆盖到它的页面上）",
            filetypes=[("PDF 文件", "*.pdf"), ("所有文件", "*.*")],
            parent=self,
        )
        if not path:
            return
        try:
            doc = pymupdf.open(path)
            if doc.needs_pass:
                pwd = simpledialog.askstring("加密 PDF", "请输入密码：", show="*", parent=self)
                if pwd is None or not doc.authenticate(pwd):
                    messagebox.showerror("错误", "密码错误或取消。", parent=self)
                    doc.close()
                    return
            if doc.page_count == 0:
                messagebox.showerror("错误", "该 PDF 没有页面。", parent=self)
                doc.close()
                return
        except Exception as exc:
            logger.exception("打开底稿失败")
            messagebox.showerror("打开底稿失败", str(exc), parent=self)
            return

        self.apply_base_document(doc, path)

    def apply_base_document(self, doc: pymupdf.Document, path: str) -> None:
        """把已打开的文档设为底稿：画布页数与底稿对齐，选区叠加在底稿页面上。"""
        if self.base_doc is not None:
            self.base_doc.close()
        self.base_doc = doc
        self.base_path = path
        self.base_thumb.clear()
        rect = doc[0].rect
        self.page_w, self.page_h = rect.width, rect.height
        # 画布页数与底稿对齐：不足补空页，超出截断
        while len(self.pages) < doc.page_count:
            self.pages.append([])
        if len(self.pages) > doc.page_count:
            self.pages = self.pages[: doc.page_count]
        self.cur_page = min(self.cur_page, doc.page_count - 1)
        self.selected = None
        self._update_base_label()
        self.redraw()
        self.status.set(f"已载入底稿「{os.path.basename(path)}」（{doc.page_count} 页），把选区拖到页面上覆盖")

    def _update_base_label(self) -> None:
        if self.base_doc is not None:
            name = os.path.basename(self.base_path)
            self.base_label.config(text=f"底稿：{name[:16]}（{self.base_doc.page_count}页）")
        else:
            self.base_label.config(text="底稿：无（白纸模式）")

    def fit_zoom(self) -> float:
        """让整页恰好放进画布的缩放倍率（以 96 DPI 的用户缩放为单位）。"""
        margin = dpi.px(self, 16)
        vw = max(self.canvas.winfo_width() - margin * 2, 1)
        vh = max(self.canvas.winfo_height() - margin * 2, 1)
        scale = dpi.ui_scale(self)
        z = min(vw / (self.page_w * scale), vh / (self.page_h * scale))
        return max(self.ZOOM_MIN, min(self.ZOOM_MAX, round(z, 2)))

    def effective_zoom(self) -> float:
        return self.fit_zoom() if self._fit_mode else self.zoom

    def display_zoom(self) -> float:
        """画布上 1 pt 对应的物理像素数（用户缩放 × 屏幕 DPI 倍率）。"""
        return self.effective_zoom() * dpi.ui_scale(self)

    def get_base_image(self, page_idx: int) -> Image.Image | None:
        """渲染底稿指定页为背景图（像素随当前显示缩放）。"""
        if self.base_doc is None or page_idx >= self.base_doc.page_count:
            return None
        zoom = self.display_zoom()
        key = (page_idx, zoom)
        cached = self.base_thumb.get(key)
        if cached is not None:
            return cached
        try:
            image = pdfops.render_page_image(self.base_doc, page_idx, zoom)
        except Exception:
            logger.exception("渲染底稿页失败")
            return None
        self.base_thumb[key] = image
        return image

    # ── 选区缩略图与左侧列表 ──────────────────────────────────

    def get_thumb(self, idx: int, zoom: float = 2.0) -> Image.Image | None:
        key = (idx, zoom)
        cached = self.thumb_cache.get(key)
        if cached is not None:
            return cached
        if not 0 <= idx < len(self.selections):
            return None
        try:
            image = pdfops.render_selection_image(self.doc, self.selections[idx], zoom)
        except Exception:
            logger.exception("渲染选区缩略图失败")
            return None
        self.thumb_cache[key] = image
        return image

    def refresh_sources(self) -> None:
        self.thumb_cache.clear()
        self.src_list.delete(0, "end")
        for i, sel in enumerate(self.selections):
            rep, era = sel.replace_count, sel.erase_count
            mark = (f" ✎{rep}" if rep else "") + (f" ⌫{era}" if era else "")
            self.src_list.insert(
                "end",
                f"{i + 1:02d}. {self.app.page_info(sel.page):<7s}"
                f" {sel.rect.width:3.0f}×{sel.rect.height:3.0f} pt{mark}",
            )

    def on_src_select(self, _event=None) -> None:
        sel = self.src_list.curselection()
        if not sel:
            return
        image = self.get_thumb(sel[0])
        if image is None:
            self.src_preview.config(image="")
            self._src_photo = None
            return
        disp = image.copy()
        disp.thumbnail((dpi.px(self, 280), dpi.px(self, 224)), Image.Resampling.LANCZOS)
        self._src_photo = ImageTk.PhotoImage(disp)
        self.src_preview.config(image=self._src_photo)

    def on_src_zoom(self, _event=None) -> None:
        """双击预览/列表项，弹出大窗口查看选区（高分辨率渲染 + 可缩放拖动）。"""
        sel = self.src_list.curselection()
        if not sel:
            return
        image = self.get_thumb(sel[0], zoom=5.0)
        if image is None:
            return
        ImageViewer(self, image, title="选区预览 · 放大（双击列表或预览图打开）")

    # ── 拖拽：左侧列表 → 画布 ────────────────────────────────

    def on_src_press(self, event) -> None:
        idx = self.src_list.nearest(event.y)
        if 0 <= idx < len(self.selections):
            self._drag_list = (idx, event.x_root, event.y_root)

    def on_global_motion(self, event) -> None:
        if self._drag_list is None:
            return
        idx, sx, sy = self._drag_list
        if abs(event.x_root - sx) + abs(event.y_root - sy) < 6:
            return
        if self._float_win is None:
            self._float_win = tk.Toplevel(self)
            self._float_win.overrideredirect(True)
            image = self.get_thumb(idx)
            if image is not None:
                disp = image.copy()
                disp.thumbnail((dpi.px(self, 160), dpi.px(self, 160)), Image.Resampling.LANCZOS)
                self._float_photo = ImageTk.PhotoImage(disp)
                tk.Label(self._float_win, image=self._float_photo, bg="white").pack()
        self._float_win.geometry(f"+{event.x_root + 10}+{event.y_root + 10}")

    def on_global_release(self, event) -> None:
        if self._drag_list is None:
            return
        idx, _sx, _sy = self._drag_list
        self._drag_list = None
        if self._float_win is not None:
            self._float_win.destroy()
            self._float_win = None
        widget = self.winfo_containing(event.x_root, event.y_root)
        if widget is None or str(self.canvas) not in str(widget):
            return

        cx = self.canvas.canvasx(event.x_root - self.canvas.winfo_rootx())
        cy = self.canvas.canvasy(event.y_root - self.canvas.winfo_rooty())
        dz = self.display_zoom()
        ox, oy = self._origin
        px, py = (cx - ox) / dz, (cy - oy) / dz
        sel = self.selections[idx]
        w = min(sel.rect.width, self.page_w)
        h = min(sel.rect.height, self.page_h)
        px = max(0.0, min(px, self.page_w - w))
        py = max(0.0, min(py, self.page_h - h))
        self.pages[self.cur_page].append(Card(idx, px, py, w, h))
        self.selected = len(self.pages[self.cur_page]) - 1
        self.redraw()
        self.status.set(f"已放置选区 {idx + 1}（第 {self.cur_page + 1} 页）")

    # ── 画布：渲染 / 选中 / 拖动 / 缩放 ──────────────────────

    def set_zoom(self, zoom: float) -> None:
        self._fit_mode = False
        self.zoom = max(self.ZOOM_MIN, min(self.ZOOM_MAX, round(zoom, 2)))
        self.zoom_label.config(text=f"{round(self.zoom * 100)}%")
        self.redraw()

    def zoom_step(self, delta: float) -> None:
        self.set_zoom(self.effective_zoom() + delta)

    def fit_to_window(self) -> None:
        """恢复「适应窗口」：纸张随视口大小自动等比缩放。"""
        self._fit_mode = True
        self.redraw()

    def on_ctrl_wheel(self, event) -> None:
        self.zoom_step(0.1 if event.delta > 0 else -0.1)

    def _on_canvas_configure(self, _event=None) -> None:
        """画布尺寸变化后重绘（拖动中不打断，做 60ms 防抖）。"""
        if self._drag_card is not None:
            return
        if self._resize_job:
            self.after_cancel(self._resize_job)
        self._resize_job = self.after(60, self._redraw_after_resize)

    def _redraw_after_resize(self) -> None:
        self._resize_job = None
        self.redraw()

    def redraw(self) -> None:
        self.canvas.delete("all")
        self._photos.clear()
        z = self.display_zoom()
        margin = dpi.px(self, 16)
        pw, ph = self.page_w * z, self.page_h * z
        # 画布比纸张大时居中显示，否则留出可滚动边距
        vw = max(self.canvas.winfo_width(), 1)
        vh = max(self.canvas.winfo_height(), 1)
        ox = max(margin, (vw - pw) / 2.0)
        oy = max(margin, (vh - ph) / 2.0)
        self._origin = (ox, oy)
        self.canvas.configure(
            scrollregion=(
                0,
                0,
                max(vw, pw + margin * 2),
                max(vh, ph + margin * 2),
            )
        )
        shadow = dpi.px(self, 5)
        self.canvas.create_rectangle(
            ox + shadow, oy + shadow, ox + pw + shadow, oy + ph + shadow, fill="#9aa0a6", outline=""
        )
        if self.base_doc is not None:
            image = self.get_base_image(self.cur_page)
            if image is not None:
                photo = ImageTk.PhotoImage(image)
                self._photos.append(photo)
                self.canvas.create_image(ox, oy, anchor="nw", image=photo)
            self.canvas.create_rectangle(ox, oy, ox + pw, oy + ph, outline="#888888", width=1)
        else:
            self.canvas.create_rectangle(ox, oy, ox + pw, oy + ph, fill="#ffffff", outline="#666666", width=1)

        self.page_var.set(f"{self.cur_page + 1} / {len(self.pages)}")
        self.zoom_label.config(text=f"{round(z / dpi.ui_scale(self) * 100)}%")
        thumb_zoom = max(2.0, z)
        for i, card in enumerate(self.pages[self.cur_page]):
            x, y, w, h = ox + card.x * z, oy + card.y * z, card.w * z, card.h * z
            image = self.get_thumb(card.item, zoom=thumb_zoom)
            if image is not None:
                disp = image.copy()
                disp.thumbnail((max(1, int(w)), max(1, int(h))), Image.Resampling.LANCZOS)
                photo = ImageTk.PhotoImage(disp)
                self._photos.append(photo)
                self.canvas.create_image(x, y, anchor="nw", image=photo)
            self.canvas.create_rectangle(
                x,
                y,
                x + w,
                y + h,
                outline=SELECT_ACTIVE if i == self.selected else SELECT_NORMAL,
                width=2 if i == self.selected else 1,
            )
            if i == self.selected:
                pad = dpi.px(self, 8)
                tip = dpi.px(self, 2)
                self.canvas.create_rectangle(
                    x + w - pad,
                    y + h - pad,
                    x + w + tip,
                    y + h + tip,
                    fill=SELECT_ACTIVE,
                    outline="white",
                    tags="handle",
                )
        self.sync_state()

    def _card_at(self, px: float, py: float) -> tuple[int | None, str | None]:
        """返回 (卡片序号, 'resize'|'move')；px/py 为 pt 坐标，从最上层卡片开始命中。"""
        cards = self.pages[self.cur_page]
        hit = dpi.px(self, 12) / self.display_zoom()
        for i in range(len(cards) - 1, -1, -1):
            card = cards[i]
            if card.x <= px <= card.right and card.y <= py <= card.bottom:
                # 右下角的小方块是缩放手柄（命中范围按 DPI 缩放）
                if px >= card.right - hit and py >= card.bottom - hit:
                    return i, "resize"
                return i, "move"
        return None, None

    def on_canvas_press(self, event) -> None:
        if self._drag_list is not None:
            return
        dz = self.display_zoom()
        ox, oy = self._origin
        px = (self.canvas.canvasx(event.x) - ox) / dz
        py = (self.canvas.canvasy(event.y) - oy) / dz
        index, mode = self._card_at(px, py)
        self.selected = index
        if index is not None:
            card = self.pages[self.cur_page][index]
            self._drag_card = (mode or "move", index, (px, py), (card.x, card.y, card.w, card.h))
        self.redraw()

    def on_canvas_motion(self, event) -> None:
        if self._drag_card is None:
            return
        mode, index, (sx, sy), (ox, oy, ow, oh) = self._drag_card
        dz = self.display_zoom()
        cx, cy = self._origin
        px = (self.canvas.canvasx(event.x) - cx) / dz
        py = (self.canvas.canvasy(event.y) - cy) / dz
        dx, dy = px - sx, py - sy
        card = self.pages[self.cur_page][index]
        if mode == "move":
            card.x = max(0.0, min(ox + dx, self.page_w - card.w))
            card.y = max(0.0, min(oy + dy, self.page_h - card.h))
        else:
            ratio = resize_ratio(ow, oh, dx, dy)
            # 等比缩放同时夹到页面剩余空间与最小尺寸
            ratio = min(ratio, (self.page_w - card.x) / ow, (self.page_h - card.y) / oh)
            ratio = max(ratio, 20.0 / ow, 20.0 / oh)
            card.w = ow * ratio
            card.h = oh * ratio
        self.redraw()

    def on_canvas_release(self, _event=None) -> None:
        if self._drag_card is not None:
            self._drag_card = None
            self.status.set("布局已更新（画布即最终 PDF）")

    def delete_card(self) -> None:
        if self.selected is None:
            return
        self.pages[self.cur_page].pop(self.selected)
        self.selected = None
        self.redraw()
        self.status.set("已删除卡片")

    # ── 翻页与增删页 ──────────────────────────────────────────

    def prev_page(self) -> None:
        if self.cur_page > 0:
            self.cur_page -= 1
            self.selected = None
            self.redraw()

    def next_page(self) -> None:
        if self.cur_page < len(self.pages) - 1:
            self.cur_page += 1
            self.selected = None
            self.redraw()

    def add_page(self) -> None:
        if self.base_doc is not None:
            messagebox.showinfo("提示", "底稿模式下页数由底稿决定，不能添加页。", parent=self)
            return
        self.pages.append([])
        self.cur_page = len(self.pages) - 1
        self.selected = None
        self.redraw()

    def delete_page(self) -> None:
        if self.base_doc is not None:
            messagebox.showinfo("提示", "底稿模式下页数由底稿决定，不能删除页。", parent=self)
            return
        if len(self.pages) <= 1:
            messagebox.showinfo("提示", "至少保留一页。", parent=self)
            return
        self.pages.pop(self.cur_page)
        self.cur_page = min(self.cur_page, len(self.pages) - 1)
        self.selected = None
        self.redraw()

    # ── 导出 ──────────────────────────────────────────────────

    def export(self) -> None:
        """导出拼版 PDF：画布所见即所得，可叠加底稿。"""
        if self.base_doc is None and not any(self.pages):
            messagebox.showinfo("提示", "画布还是空的，请先拖入选区。", parent=self)
            return
        path = filedialog.asksaveasfilename(
            title="保存拼版 PDF",
            defaultextension=".pdf",
            filetypes=[("PDF 文件", "*.pdf")],
            initialfile="拼版.pdf",
        )
        if not path:
            return
        try:
            count = pdfops.export_layout(self.doc, self.selections, self.pages, path, base_doc=self.base_doc)
        except Exception as exc:
            logger.exception("导出拼版失败")
            messagebox.showerror("导出失败", str(exc), parent=self)
            return
        suffix = "（含底稿，选区已叠加）" if self.base_doc else ""
        message = f"导出完成：{count} 页{suffix}\n\n{path}"
        if messagebox.askyesno("导出完成", message + "\n\n是否打开所在文件夹？", parent=self):
            open_folder(path)
        self.status.set(f"已导出：{os.path.basename(path)}（{count} 页）")

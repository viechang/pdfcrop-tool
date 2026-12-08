"""通用控件：悬停提示、导出前预览对话框、图片查看窗口。"""

from __future__ import annotations

import contextlib
import tkinter as tk
from tkinter import ttk

import pymupdf
from PIL import Image, ImageTk

from . import dpi, pdfops
from .theme import BG, BORDER, CANVAS_BG, FONT, FONT_HEADING, FONT_SMALL


def build_text_dialog(master: tk.Misc, title: str, text: str, heading: str | None = None) -> tk.Toplevel:
    """自绘文字对话框：与主界面同字体，避免原生 messagebox 字号偏小。"""
    dialog = tk.Toplevel(master)
    dialog.title(title)
    dialog.transient(master.winfo_toplevel())
    dialog.resizable(False, False)
    with contextlib.suppress(tk.TclError):
        dialog.configure(bg=BG)
    body = ttk.Frame(dialog, padding=18)
    body.pack(fill="both", expand=True)
    if heading:
        ttk.Label(body, text=heading, font=FONT_HEADING).pack(anchor="w", pady=(0, 8))
    ttk.Label(body, text=text, font=FONT, justify="left").pack(anchor="w")
    ttk.Button(body, text="确定", command=dialog.destroy).pack(anchor="e", pady=(14, 0))
    dialog.bind("<Escape>", lambda _e: dialog.destroy())
    dpi.restore_position(dialog, f"text_dialog:{title}")
    return dialog


def show_text_dialog(master: tk.Misc, title: str, text: str, heading: str | None = None) -> None:
    """以模态方式显示自绘文字对话框。"""
    dialog = build_text_dialog(master, title, text, heading)
    dialog.grab_set()
    dialog.wait_window()


class ScrollableFrame(ttk.Frame):
    """右侧面板容器：内容高于窗口时出现垂直滚动条。内部控件放在 ``.body``。"""

    def __init__(self, master: tk.Misc, width: int = 320):
        super().__init__(master)
        self._canvas = tk.Canvas(self, bg=BG, highlightthickness=0, width=width)
        self._vbar = ttk.Scrollbar(self, orient="vertical", command=self._canvas.yview)
        self._canvas.configure(yscrollcommand=self._vbar.set)
        self._vbar.pack(side="right", fill="y")
        self._canvas.pack(side="left", fill="both", expand=True)
        self.body = ttk.Frame(self._canvas)
        self._window = self._canvas.create_window((0, 0), anchor="nw", window=self.body)
        self.body.bind("<Configure>", self._on_content_configure)
        self._canvas.bind("<Configure>", self._on_canvas_configure)
        self._canvas.bind("<MouseWheel>", self._on_wheel)

    def _on_content_configure(self, _event=None) -> None:
        self._canvas.configure(scrollregion=self._canvas.bbox("all"))

    def _on_canvas_configure(self, event) -> None:
        self._canvas.itemconfigure(self._window, width=event.width)

    def _on_wheel(self, event) -> None:
        self._canvas.yview_scroll(-(event.delta // 120), "units")


class ToolTip:
    """鼠标悬停时显示一段说明，弥补按钮多、新用户不知道点哪的问题。"""

    def __init__(self, widget: tk.Widget, text: str, delay: int = 450):
        self.widget = widget
        self.text = text
        self.delay = delay
        self._job: str | None = None
        self._win: tk.Toplevel | None = None
        widget.bind("<Enter>", self._enter, add="+")
        widget.bind("<Leave>", self._leave, add="+")
        widget.bind("<ButtonPress>", self._leave, add="+")

    def _enter(self, _event) -> None:
        self._job = self.widget.after(self.delay, self._show)

    def _leave(self, _event=None) -> None:
        if self._job:
            self.widget.after_cancel(self._job)
            self._job = None
        self._hide()

    def _show(self) -> None:
        if self._win is not None:
            return
        x = self.widget.winfo_rootx() + 12
        y = self.widget.winfo_rooty() + self.widget.winfo_height() + 4
        win = tk.Toplevel(self.widget)
        win.wm_overrideredirect(True)
        win.wm_geometry(f"+{x}+{y}")
        tk.Label(
            win,
            text=self.text,
            bg="#fffbe6",
            fg="#333333",
            relief="solid",
            borderwidth=1,
            padx=8,
            pady=5,
            justify="left",
            wraplength=280,
            font=FONT_SMALL,
        ).pack()
        self._win = win

    def _hide(self) -> None:
        if self._win is not None:
            self._win.destroy()
            self._win = None


def attach_tooltips(widget: tk.Misc, tips: dict[str, str]) -> None:
    """按按钮文本给整棵控件树挂悬停提示。"""

    def walk(node: tk.Misc) -> None:
        for child in node.winfo_children():
            try:
                text = child.cget("text")
            except tk.TclError:
                text = ""
            if isinstance(child, (tk.Button, ttk.Button)) and text in tips:
                ToolTip(child, tips[text])
            walk(child)

    walk(widget)


class PreviewDialog(tk.Toplevel):
    """导出前预览：显示拼版结果各页缩略图，只有点「确认导出」才写文件。"""

    MAX_PAGES = 8
    COLS = 3

    def __init__(self, master: tk.Misc, pdf_data: bytes, nrects: int = 0, nedits: int = 0):
        super().__init__(master)
        self.title("导出预览 · 确认后才会写入文件")
        dpi.apply_window_size(self, 940, 640, 700, 500)
        self.result = False

        doc = pymupdf.open(stream=pdf_data, filetype="pdf")
        try:
            total = doc.page_count
            shown = min(total, self.MAX_PAGES)
            head = ttk.Frame(self, padding=(10, 8, 10, 4))
            head.pack(side="top", fill="x")
            ttk.Label(
                head,
                text=f"共 {total} 页 ｜ {nrects} 个选区 ｜ {nedits} 处改写/擦除 ｜ 下方预览前 {shown} 页",
            ).pack(side="left")

            body = ttk.Frame(self, padding=(10, 0, 10, 0))
            body.pack(side="top", fill="both", expand=True)
            canvas = tk.Canvas(body, bg=CANVAS_BG, highlightthickness=1, highlightbackground=BORDER)
            hbar = ttk.Scrollbar(body, orient="horizontal", command=canvas.xview)
            vbar = ttk.Scrollbar(body, orient="vertical", command=canvas.yview)
            canvas.configure(xscrollcommand=hbar.set, yscrollcommand=vbar.set)
            hbar.pack(side="bottom", fill="x")
            vbar.pack(side="right", fill="y")
            canvas.pack(side="left", fill="both", expand=True)

            # 页数少时放大缩略图并减少列数，避免一页缩在角落里看不清
            if shown == 1:
                cols, tw, th = 1, 600, 470
            elif shown == 2:
                cols, tw, th = 2, 400, 470
            else:
                cols, tw, th = self.COLS, 260, 350
            thumb_w, thumb_h = dpi.px(self, tw), dpi.px(self, th)
            cell_w, cell_h = dpi.px(self, tw + 30), dpi.px(self, th + 50)
            pad, label_h = dpi.px(self, 12), dpi.px(self, 22)
            for i in range(shown):
                img = pdfops.render_page_image(doc, i, zoom=thumb_w / doc[i].rect.width)
                img.thumbnail((thumb_w, thumb_h), Image.Resampling.LANCZOS)
                photo = ImageTk.PhotoImage(img)
                x = pad + i % cols * cell_w
                y = pad + i // cols * cell_h
                canvas.create_text(x, y, anchor="nw", text=f"第 {i + 1} 页", fill="#333333")
                canvas.create_rectangle(
                    x - 1,
                    y + label_h - 1,
                    x + 1 + img.width,
                    y + label_h + img.height,
                    outline="#888888",
                    width=1,
                )
                canvas.create_image(x, y + label_h, anchor="nw", image=photo)
                # 让 PhotoImage 存活到对话框关闭
                self._photos = getattr(self, "_photos", [])
                self._photos.append(photo)
            rows = (shown + cols - 1) // cols
            canvas.configure(scrollregion=(0, 0, cols * cell_w + 2 * pad, rows * cell_h + 2 * pad))
            if total > self.MAX_PAGES:
                canvas.create_text(
                    pad,
                    rows * cell_h,
                    anchor="nw",
                    text=f"仅预览前 {self.MAX_PAGES} 页，导出时仍会输出全部 {total} 页。",
                    fill="#555555",
                )
        finally:
            doc.close()

        foot = ttk.Frame(self, padding=(10, 8, 10, 10))
        foot.pack(side="bottom", fill="x")
        ttk.Label(foot, text="不满意可取消，回去调整选区顺序或位置再导出。", style="Muted.TLabel").pack(side="left")
        ttk.Button(foot, text="取消", width=10, command=self._cancel).pack(side="right")
        ttk.Button(foot, text="确认导出", width=12, style="Success.TButton", command=self._confirm).pack(
            side="right", padx=(0, 8)
        )
        self.bind("<Escape>", lambda _e: self._cancel())
        dpi.restore_position(self, "export_preview")

    def _confirm(self) -> None:
        self.result = True
        self.destroy()

    def _cancel(self) -> None:
        self.result = False
        self.destroy()


class ImageViewer(tk.Toplevel):
    """带缩放/适应窗口的图片查看窗口（用于选区放大预览）。"""

    MIN_SCALE = 0.2
    MAX_SCALE = 6.0

    def __init__(self, master: tk.Misc, image: Image.Image, title: str = "图片预览"):
        super().__init__(master)
        self.title(title)
        dpi.apply_window_size(self, 960, 720, 600, 420)
        self._image = image
        self._scale = 1.0
        self._photo: ImageTk.PhotoImage | None = None

        top = ttk.Frame(self, padding=(8, 6))
        top.pack(side="top", fill="x")
        ttk.Button(top, text="缩小 −", command=lambda: self.zoom_by(-0.2)).pack(side="left")
        self._zoom_label = ttk.Label(top, text="100%", width=7)
        self._zoom_label.pack(side="left", padx=4)
        ttk.Button(top, text="放大 +", command=lambda: self.zoom_by(0.2)).pack(side="left")
        ttk.Button(top, text="适应窗口", command=self.fit).pack(side="left", padx=(8, 0))
        ttk.Button(top, text="原尺寸", command=lambda: self.set_scale(1.0)).pack(side="left", padx=(4, 0))
        ttk.Button(top, text="关闭", command=self.destroy).pack(side="right")

        frame = ttk.Frame(self)
        frame.pack(side="top", fill="both", expand=True)
        self._canvas = tk.Canvas(frame, bg="#cccccc", highlightthickness=0)
        hbar = ttk.Scrollbar(frame, orient="horizontal", command=self._canvas.xview)
        vbar = ttk.Scrollbar(frame, orient="vertical", command=self._canvas.yview)
        self._canvas.configure(xscrollcommand=hbar.set, yscrollcommand=vbar.set)
        hbar.pack(side="bottom", fill="x")
        vbar.pack(side="right", fill="y")
        self._canvas.pack(side="left", fill="both", expand=True)
        self.bind("<Escape>", lambda _e: self.destroy())
        dpi.restore_position(self, "image_viewer")
        self.after_idle(self.fit)

    def zoom_by(self, delta: float) -> None:
        self.set_scale(self._scale + delta)

    def set_scale(self, scale: float) -> None:
        self._scale = max(self.MIN_SCALE, min(self.MAX_SCALE, round(scale, 2)))
        self._render()

    def fit(self) -> None:
        self.update_idletasks()
        width = max(200, self._canvas.winfo_width() - 4)
        height = max(200, self._canvas.winfo_height() - 4)
        self.set_scale(min(width / self._image.width, height / self._image.height))

    def _render(self) -> None:
        w = max(1, int(self._image.width * self._scale))
        h = max(1, int(self._image.height * self._scale))
        img = self._image if self._scale == 1.0 else self._image.resize((w, h), Image.Resampling.LANCZOS)
        self._photo = ImageTk.PhotoImage(img)
        self._canvas.delete("all")
        self._canvas.create_image(0, 0, anchor="nw", image=self._photo)
        self._canvas.configure(scrollregion=(0, 0, w, h))
        self._zoom_label.config(text=f"{int(self._scale * 100)}%")

"""图片转 PDF：把手机照片、截图合成一页一张的 PDF，供主界面继续框选。

纯转换逻辑（读取 → EXIF 摆正 → 页面排版 → 写入）不依赖 tkinter，可单独测试；
``ImageToPdfDialog`` 提供与主界面风格一致的转换窗口。
"""

from __future__ import annotations

import contextlib
import io
import os
import tempfile
import tkinter as tk
from collections.abc import Mapping, Sequence
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from typing import TYPE_CHECKING

import pymupdf
from PIL import Image, ImageOps, ImageTk

from . import dpi
from .log import logger
from .theme import BORDER, FONT_LIST, PANEL, apply_theme
from .utils import open_folder

if TYPE_CHECKING:
    from .app import App

A4_W, A4_H = 595.28, 841.89  # A4，单位 pt
POINTS_PER_PIXEL = 72.0 / 96.0  # 「原图尺寸」按 96 DPI 换算
MAX_ORIGINAL_PT = 1600.0  # 超大照片的页面边长上限，避免动辄上万 pt
PREVIEW_MIN_W, PREVIEW_MIN_H = 280, 320

SUPPORTED_SUFFIXES = frozenset({".jpg", ".jpeg", ".png", ".bmp", ".tif", ".tiff", ".webp", ".gif"})
HEIC_SUFFIXES = frozenset({".heic", ".heif"})

PAGE_MODES: tuple[tuple[str, str], ...] = (
    ("a4_auto", "A4 自适应方向（推荐）"),
    ("a4_portrait", "A4 竖版"),
    ("a4_landscape", "A4 横版"),
    ("image", "原图尺寸（不留白）"),
)
QUALITY_MODES: tuple[tuple[int, str], ...] = (
    (0, "无损 PNG（体积最大）"),
    (95, "高画质 JPEG"),
    (88, "标准 JPEG（推荐）"),
)
_PAGE_BY_LABEL = {label: key for key, label in PAGE_MODES}
_QUALITY_BY_LABEL = {label: value for value, label in QUALITY_MODES}


def probe_image(path: str | os.PathLike[str], rotation: int = 0) -> tuple[int, int, str]:
    """只读图片头信息，返回考虑 EXIF 方向与手动旋转后的 ``(宽, 高, 格式)``。"""
    with Image.open(path) as image:
        width, height = image.size
        fmt = image.format or ""
        try:
            orientation = image.getexif().get(274, 1)
        except Exception:
            orientation = 1
    if orientation in (5, 6, 7, 8):  # EXIF 5~8 表示需要转置宽高
        width, height = height, width
    if int(rotation) % 180:
        width, height = height, width
    return width, height, fmt


def load_image(path: str | os.PathLike[str], rotation: int = 0) -> Image.Image:
    """读取图片并按 EXIF 摆正、手动旋转，透明底填白后返回 RGB 图像。"""
    with Image.open(path) as image:
        with contextlib.suppress(EOFError, ValueError):
            image.seek(0)  # GIF / 多页 TIFF 只取第一帧
        with contextlib.suppress(Exception):
            image = ImageOps.exif_transpose(image)
        rotation = int(rotation) % 360
        if rotation:
            image = image.rotate(-rotation, expand=True)  # 顺时针为正
        has_alpha = image.mode in ("RGBA", "LA") or (image.mode == "P" and "transparency" in image.info)
        if has_alpha:
            rgba = image.convert("RGBA")
            canvas = Image.new("RGBA", rgba.size, (255, 255, 255, 255))
            canvas.alpha_composite(rgba)
            return canvas.convert("RGB")
        return image.convert("RGB")


def encode_image(image: Image.Image, quality: int) -> bytes:
    """把图像编码成 PDF 内嵌的字节流：``quality <= 0`` 用无损 PNG，否则 JPEG。"""
    buffer = io.BytesIO()
    if quality <= 0:
        image.save(buffer, format="PNG", optimize=True)
    else:
        # subsampling=0 保留 4:4:4，试卷上的小字不会糊
        image.save(buffer, format="JPEG", quality=quality, subsampling=0, optimize=True)
    return buffer.getvalue()


def build_images_pdf(
    paths: Sequence[str | os.PathLike[str]],
    out_path: str | os.PathLike[str],
    *,
    page_mode: str = "a4_auto",
    margin: float = 18.0,
    quality: int = 88,
    rotations: Mapping[str, int] | None = None,
) -> int:
    """按列表顺序把图片合成一页一张的 PDF，返回页数。

    ``page_mode``：``a4_auto`` / ``a4_portrait`` / ``a4_landscape`` / ``image``；
    ``margin`` 为 A4 页面四周留白（pt）；``rotations`` 记录每张图额外的顺时针旋转。
    任一张图片读取失败会抛出带文件名的异常，不会留下半个输出文件。
    """
    items = [os.fspath(path) for path in paths]
    if not items:
        raise ValueError("没有可转换的图片。")
    rotations = rotations or {}
    margin = max(0.0, float(margin))

    doc = pymupdf.open()
    try:
        for path in items:
            try:
                image = load_image(path, int(rotations.get(path, 0)))
            except Exception as exc:
                raise RuntimeError(f"无法读取图片「{os.path.basename(path)}」：{exc}") from exc
            try:
                width, height = image.size
                if width <= 0 or height <= 0:
                    raise RuntimeError(f"图片尺寸异常：「{os.path.basename(path)}」")
                stream = encode_image(image, quality)
            finally:
                image.close()

            if page_mode == "image":
                scale = min(POINTS_PER_PIXEL, MAX_ORIGINAL_PT / max(width, height))
                page_w, page_h = width * scale, height * scale
                rect = pymupdf.Rect(0, 0, page_w, page_h)
            else:
                if page_mode == "a4_portrait":
                    page_w, page_h = A4_W, A4_H
                elif page_mode == "a4_landscape":
                    page_w, page_h = A4_H, A4_W
                else:  # 默认按图片横竖自动选方向
                    page_w, page_h = (A4_W, A4_H) if height >= width else (A4_H, A4_W)
                avail_w = max(page_w - margin * 2, 1.0)
                avail_h = max(page_h - margin * 2, 1.0)
                ratio = min(avail_w / width, avail_h / height)
                draw_w, draw_h = width * ratio, height * ratio
                x0, y0 = (page_w - draw_w) / 2.0, (page_h - draw_h) / 2.0
                rect = pymupdf.Rect(x0, y0, x0 + draw_w, y0 + draw_h)

            page = doc.new_page(width=page_w, height=page_h)
            page.insert_image(rect, stream=stream)
        payload = doc.tobytes(garbage=4, deflate=True)
    finally:
        doc.close()

    _write_bytes_atomic(Path(out_path), payload)
    return len(items)


def _write_bytes_atomic(path: Path, data: bytes) -> None:
    """先写同目录临时文件再替换，避免目标被占用时留下半成品。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=".pdfcrop-", suffix=".pdf", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
        os.replace(tmp_name, path)
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(tmp_name)
        raise


class ImageToPdfDialog(tk.Toplevel):
    """图片转 PDF 窗口：添加 → 排序 / 旋转 → 选页面与画质 → 生成。"""

    def __init__(self, app: App):
        super().__init__(app.root)
        self.app = app
        self.paths: list[str] = []
        self.rotations: dict[str, int] = {}
        self._photo: ImageTk.PhotoImage | None = None

        self.title("图片转 PDF")
        self.transient(app.root)
        apply_theme(self)
        dpi.apply_window_size(self, 960, 680, 800, 580)
        self._build_ui()
        self._refresh()
        self._place_at_center()
        dpi.restore_position(self, "image_to_pdf")
        self.grab_set()
        self.protocol("WM_DELETE_WINDOW", self.close)
        self.bind("<Escape>", lambda _e: self.close())

    def _place_at_center(self) -> None:
        """首次打开时的位置：在主界面正中偏上（不依赖 update_idletasks 的偶然结果）。"""
        app_root = self.app.root
        width, height = dpi.px(self, 960), dpi.px(self, 680)
        x = app_root.winfo_rootx() + (app_root.winfo_width() - width) // 2
        y = app_root.winfo_rooty() + (app_root.winfo_height() - height) // 3
        x, y = dpi.clamp_into_bounds(x, y, width, height, dpi.virtual_screen(self))
        self.geometry(f"{width}x{height}+{x}+{y}")

    # ── 界面 ──────────────────────────────────────────────────

    def _build_ui(self) -> None:
        head = ttk.Frame(self, padding=(12, 10, 12, 2))
        head.pack(fill="x")
        ttk.Label(
            head,
            text="把手机拍的试卷照片合成 PDF：一页一张，生成后可直接框选题目。",
            style="Muted.TLabel",
        ).pack(side="left")

        body = ttk.Frame(self, padding=(12, 6))
        body.pack(fill="both", expand=True)

        left = ttk.Frame(body)
        left.pack(side="left", fill="both", expand=True)
        ttk.Label(left, text="图片列表（顺序 = PDF 页序）").pack(anchor="w", pady=(0, 4))
        list_wrap = ttk.Frame(left)
        list_wrap.pack(fill="both", expand=True)
        self.listbox = tk.Listbox(
            list_wrap,
            height=9,
            selectmode="single",
            exportselection=False,
            activestyle="none",
            font=FONT_LIST,
            bg=PANEL,
        )
        list_scroll = ttk.Scrollbar(list_wrap, orient="vertical", command=self.listbox.yview)
        self.listbox.configure(yscrollcommand=list_scroll.set)
        list_scroll.pack(side="right", fill="y")
        self.listbox.pack(side="left", fill="both", expand=True)
        self.listbox.bind("<MouseWheel>", self._on_wheel)
        self.listbox.bind("<<ListboxSelect>>", lambda _e: self._show_preview())

        buttons = ttk.Frame(left)
        buttons.pack(fill="x", pady=(6, 0))
        for column in range(3):
            buttons.columnconfigure(column, weight=1)
        ttk.Button(buttons, text="＋ 添加图片", style="Accent.TButton", command=self.add_images).grid(
            row=0, column=0, sticky="ew", padx=(0, 3), pady=(0, 3)
        )
        ttk.Button(buttons, text="↑ 上移", command=lambda: self._move(-1)).grid(
            row=0, column=1, sticky="ew", padx=3, pady=(0, 3)
        )
        ttk.Button(buttons, text="↓ 下移", command=lambda: self._move(1)).grid(
            row=0, column=2, sticky="ew", padx=(3, 0), pady=(0, 3)
        )
        ttk.Button(buttons, text="⟳ 旋转 90°", command=self._rotate).grid(row=1, column=0, sticky="ew", padx=(0, 3))
        ttk.Button(buttons, text="移除", command=self._remove).grid(row=1, column=1, sticky="ew", padx=3)
        ttk.Button(buttons, text="清空", command=self._clear).grid(row=1, column=2, sticky="ew", padx=(3, 0))

        right = ttk.Frame(body)
        right.pack(side="right", fill="y", padx=(12, 0))
        ttk.Label(right, text="预览（点击左侧图片切换）").pack(anchor="w", pady=(0, 4))
        pv_box = tk.Frame(
            right,
            width=dpi.px(self, 300),
            height=dpi.px(self, 340),
            bg=PANEL,
            highlightthickness=1,
            highlightbackground=BORDER,
        )
        pv_box.pack(fill="x")
        pv_box.pack_propagate(False)
        self.preview = tk.Canvas(pv_box, bg=PANEL, highlightthickness=0)
        self.preview.pack(fill="both", expand=True)
        self.pv_info = ttk.Label(right, text="尚未添加图片", style="Muted.TLabel", wraplength=dpi.px(self, 300))
        self.pv_info.pack(fill="x", pady=(6, 0))

        self._build_settings()

        foot = ttk.Frame(self, padding=(12, 4, 12, 10))
        foot.pack(fill="x")
        self.status_var = tk.StringVar(value="共 0 张图片 → 将生成 0 页")
        ttk.Label(foot, textvariable=self.status_var, style="Status.TLabel", anchor="w").pack(
            side="left", fill="x", expand=True
        )
        ttk.Button(foot, text="生成 PDF", style="Success.TButton", command=self.generate).pack(side="right")
        ttk.Button(foot, text="关闭", command=self.close).pack(side="right", padx=(0, 6))

    def _build_settings(self) -> None:
        options = ttk.LabelFrame(self, text=" 转换设置 ", padding=8)
        options.pack(fill="x", padx=12, pady=(2, 4))

        ttk.Label(options, text="页面：").grid(row=0, column=0, sticky="e")
        self.page_var = tk.StringVar(value=PAGE_MODES[0][1])
        page_box = ttk.Combobox(
            options,
            textvariable=self.page_var,
            state="readonly",
            width=24,
            values=[label for _key, label in PAGE_MODES],
        )
        page_box.grid(row=0, column=1, sticky="w", padx=(2, 14))
        page_box.bind("<<ComboboxSelected>>", lambda _e: self._update_status())

        ttk.Label(options, text="画质：").grid(row=0, column=2, sticky="e")
        self.quality_var = tk.StringVar(value=QUALITY_MODES[-1][1])
        quality_box = ttk.Combobox(
            options,
            textvariable=self.quality_var,
            state="readonly",
            width=21,
            values=[label for _value, label in QUALITY_MODES],
        )
        quality_box.grid(row=0, column=3, sticky="w", padx=(2, 14))

        ttk.Label(options, text="页边距：").grid(row=0, column=4, sticky="e")
        self.margin_var = tk.StringVar(value="18")
        ttk.Entry(options, textvariable=self.margin_var, width=6, justify="center").grid(row=0, column=5, sticky="w")
        ttk.Label(options, text="pt（约 6 mm）", style="Muted.TLabel").grid(row=0, column=6, sticky="w")

        self.autoload_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(
            options,
            variable=self.autoload_var,
            text="生成后自动加入主界面文件列表（可继续框选题目）",
        ).grid(row=1, column=0, columnspan=7, sticky="w", pady=(6, 0))

    # ── 列表操作 ──────────────────────────────────────────────

    def _on_wheel(self, event) -> None:
        self.listbox.yview_scroll(-(event.delta // 120), "units")

    def _selected(self) -> int | None:
        picked = self.listbox.curselection()
        return picked[0] if picked else None

    def add_images(self) -> None:
        chosen = filedialog.askopenfilenames(
            parent=self,
            title="选择图片（可多选）",
            filetypes=[
                ("常见图片", "*.jpg *.jpeg *.png *.bmp *.tif *.tiff *.webp *.gif"),
                ("JPEG", "*.jpg *.jpeg"),
                ("PNG", "*.png"),
                ("所有文件", "*.*"),
            ],
        )
        if not chosen:
            return
        skipped: list[str] = []
        for path in chosen:
            suffix = Path(path).suffix.lower()
            if suffix in HEIC_SUFFIXES:
                skipped.append(f"{os.path.basename(path)}（HEIC 请先导出为 JPEG）")
                continue
            if suffix not in SUPPORTED_SUFFIXES:
                skipped.append(f"{os.path.basename(path)}（不支持的格式）")
                continue
            if path in self.paths:
                continue
            try:
                probe_image(path)
            except Exception as exc:
                skipped.append(f"{os.path.basename(path)}（无法读取：{exc}）")
                continue
            self.paths.append(path)
        self._refresh(select=len(self.paths) - 1 if self.paths else None)
        if skipped:
            messagebox.showwarning(
                "部分图片未加入",
                "以下文件没有加入列表：\n\n· "
                + "\n· ".join(skipped)
                + "\n\n提示：iPhone 的 HEIC / HEIF 照片请先用系统「照片」导出为 JPEG。",
                parent=self,
            )

    def _move(self, delta: int) -> None:
        index = self._selected()
        if index is None:
            return
        target = index + delta
        if not 0 <= target < len(self.paths):
            return
        self.paths[index], self.paths[target] = self.paths[target], self.paths[index]
        self._refresh(select=target)

    def _rotate(self) -> None:
        index = self._selected()
        if index is None:
            return
        path = self.paths[index]
        self.rotations[path] = (self.rotations.get(path, 0) + 90) % 360
        self._refresh(select=index)

    def _remove(self) -> None:
        index = self._selected()
        if index is None:
            return
        self.rotations.pop(self.paths[index], None)
        self.paths.pop(index)
        self._refresh(select=min(index, len(self.paths) - 1) if self.paths else None)

    def _clear(self) -> None:
        self.paths.clear()
        self.rotations.clear()
        self._refresh()

    # ── 状态与预览 ────────────────────────────────────────────

    def _refresh(self, select: int | None = None) -> None:
        self.listbox.delete(0, "end")
        for i, path in enumerate(self.paths):
            rotation = self.rotations.get(path, 0)
            try:
                width, height, fmt = probe_image(path, rotation)
                size = f"{width}×{height}"
            except Exception:
                size, fmt = "读取失败", ""
            mark = f"  ⟳{rotation}°" if rotation else ""
            self.listbox.insert("end", f"{i + 1:02d}. {os.path.basename(path)}   {size} {fmt}{mark}")
        if select is not None and 0 <= select < len(self.paths):
            self.listbox.selection_clear(0, "end")
            self.listbox.selection_set(select)
            self.listbox.see(select)
        self._update_status()
        self._show_preview()

    def _update_status(self) -> None:
        mode_label = self.page_var.get()
        suffix = "（约 A4 大小）" if _PAGE_BY_LABEL.get(mode_label) != "image" else ""
        self.status_var.set(f"共 {len(self.paths)} 张图片 → 将生成 {len(self.paths)} 页{suffix}")

    def _show_preview(self) -> None:
        self.preview.delete("all")
        self._photo = None
        index = self._selected()
        if index is None or index >= len(self.paths):
            self.pv_info.config(text="尚未添加图片" if not self.paths else "点击左侧图片查看预览")
            return
        path = self.paths[index]
        try:
            image = load_image(path, self.rotations.get(path, 0))
        except Exception as exc:
            self.pv_info.config(text=f"预览失败：{exc}")
            return
        width, height = image.size
        try:
            canvas_w = max(self.preview.winfo_width(), dpi.px(self, PREVIEW_MIN_W))
            canvas_h = max(self.preview.winfo_height(), dpi.px(self, PREVIEW_MIN_H))
            image.thumbnail((max(canvas_w - 16, 1), max(canvas_h - 16, 1)), Image.Resampling.LANCZOS)
            self._photo = ImageTk.PhotoImage(image)
            self.preview.create_image(canvas_w / 2, canvas_h / 2, image=self._photo)
        finally:
            image.close()
        rotation = self.rotations.get(path, 0)
        note = f"　已旋转 {rotation}°" if rotation else ""
        self.pv_info.config(text=f"{os.path.basename(path)}\n原始尺寸 {width}×{height}{note}")

    # ── 生成 ──────────────────────────────────────────────────

    def generate(self) -> None:
        if not self.paths:
            messagebox.showinfo("提示", "请先添加至少一张图片。", parent=self)
            return
        mode = _PAGE_BY_LABEL.get(self.page_var.get(), "a4_auto")
        quality = _QUALITY_BY_LABEL.get(self.quality_var.get(), 88)
        try:
            margin = float(self.margin_var.get())
        except ValueError:
            messagebox.showwarning("输入有误", "页边距请填数字（例如 18）。", parent=self)
            return
        if not 0 <= margin <= 200:
            messagebox.showwarning("输入有误", "页边距请在 0 ~ 200 pt 之间。", parent=self)
            return

        stem = Path(self.paths[0]).stem[:24]
        default_name = stem + (f"_等{len(self.paths)}张" if len(self.paths) > 1 else "") + ".pdf"
        out = filedialog.asksaveasfilename(
            parent=self,
            title="保存图片合成的 PDF",
            defaultextension=".pdf",
            filetypes=[("PDF 文件", "*.pdf")],
            initialfile=default_name,
        )
        if not out:
            return
        if not out.lower().endswith(".pdf"):
            out += ".pdf"
        if self.autoload_var.get() and out in self.app.doc_paths:
            messagebox.showwarning(
                "请换个文件名",
                "这个 PDF 已在主界面的文件列表里，覆盖它会让已有选区的页码错乱。\n"
                "请另选文件名，或取消勾选「生成后自动加入主界面」。",
                parent=self,
            )
            return

        self.status_var.set(f"正在生成 {len(self.paths)} 页 PDF…")
        self.update_idletasks()
        try:
            pages = build_images_pdf(
                self.paths,
                out,
                page_mode=mode,
                margin=margin,
                quality=quality,
                rotations=self.rotations,
            )
        except Exception as exc:
            logger.exception("图片转 PDF 失败")
            messagebox.showerror("生成失败", str(exc), parent=self)
            self._update_status()
            return

        loaded = False
        if self.autoload_var.get():
            self.app._add_paths([out])
            loaded = True
        self.status_var.set(f"已生成 {pages} 页：{os.path.basename(out)}")
        if loaded:
            self.close()
            return
        if messagebox.askyesno(
            "生成完成",
            f"已生成 {pages} 页 PDF：\n\n{out}\n\n是否打开所在文件夹？",
            parent=self,
        ):
            with contextlib.suppress(OSError):
                open_folder(out)

    def close(self) -> None:
        with contextlib.suppress(tk.TclError):
            self.grab_release()
        self.destroy()

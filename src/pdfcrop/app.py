"""主窗口：PDF 预览、框选、选区管理、文字改写、工程与导出。"""

from __future__ import annotations

import os
import sys
import tempfile
import tkinter as tk
from collections.abc import Iterable
from pathlib import Path
from tkinter import filedialog, messagebox, simpledialog, ttk

import pymupdf
from PIL import Image, ImageTk

from . import __version__, dpi, pdfops
from . import project as prj
from .log import logger
from .models import EditMode, Rect, Selection, TextEdit, WorkbenchState
from .theme import (
    BORDER,
    CANVAS_BG,
    FONT,
    FONT_LIST,
    MUTED,
    PANEL,
    SELECT_ACTIVE,
    SELECT_NORMAL,
    SELECT_RECT,
    apply_theme,
)
from .utils import open_folder
from .widgets import PreviewDialog, ScrollableFrame, attach_tooltips, show_text_dialog

APP_TITLE = "PDF 选区裁剪合并工具"

ASSETS_DIR = Path(__file__).resolve().parent / "assets"


def _asset(name: str) -> Path:
    """定位资源文件：源码运行时在包内，PyInstaller 运行时在解包目录。"""
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        bundled = Path(meipass) / "pdfcrop" / "assets" / name
        if bundled.is_file():
            return bundled
    return ASSETS_DIR / name


def set_window_icon(root: tk.Misc) -> None:
    """把标题栏/任务栏的 Tk 默认图标换成项目图标（对之后创建的子窗口同样生效）。"""
    try:
        icon = tk.PhotoImage(file=str(_asset("app.png")))
    except tk.TclError:
        logger.exception("加载窗口图标失败")
        return
    root.iconphoto(True, icon)
    root._pdfcrop_icon = icon  # type: ignore[attr-defined]  # 防止 PhotoImage 被回收后图标变成空白


# 主窗口按钮悬停提示（键为按钮文本）
BUTTON_TIPS = {
    "＋ 添加 PDF": "可一次选多个 PDF，反复添加会追加到末尾；已有选区不会丢失（Ctrl+O）。",
    "载入示例": "生成一份 2 页示例作业，直接用它练习框选、改编号和导出预览。",
    "图片转 PDF": "把手机拍的试卷照片合成 PDF（一页一张），生成后自动加入文件列表，可直接框选。",
    "清空文件": "关闭全部 PDF 并清空选区。想留着下次继续做，请先用「保存工程」（Ctrl+S）。",
    "◀": "翻到上一页（只在当前 PDF 内翻页，不会跳到别的文件）。",
    "▶": "翻到下一页（只在当前 PDF 内翻页，不会跳到别的文件）。",
    "−": "缩小预览，也可按 Ctrl+鼠标滚轮。",
    "+": "放大预览，也可按 Ctrl+鼠标滚轮。",
    "重置": "缩放恢复 100%（Ctrl+0）。",
    "拼版工作台": "打开所见即所得画布：把选区拖到纸上自由摆放，还能叠加到底稿 PDF。",
    "↑ 上移": "把选中选区往前挪一位，导出顺序也随之改变（↑ 键）。",
    "↓ 下移": "把选中选区往后挪一位，导出顺序也随之改变（↓ 键）。",
    "删除": "删除当前选中的选区（Delete 键同样有效）。",
    "清空本页": "只清空当前页上的选区，其他页选区保留。",
    "✎ 改写文字": "在右侧预览图上框住要改的字，输入新文字；原字会被真正擦除后重写。",
    "⌫ 擦除内容": "在右侧预览图上框住要去掉的内容，直接盖白擦除、不写字。",
    "撤销上一处": "撤销本选区最后一次改写或擦除。",
    "清除全部": "清空本选区的全部改写与擦除。",
    "导出新 PDF": "先弹出预览窗口，确认后才写入文件；所有选区左对齐按列表顺序拼版（Ctrl+E）。",
}


class App:
    """主窗口控制器。"""

    ZOOM_MIN = 0.5
    ZOOM_MAX = 3.0
    ZOOM_STEP = 0.1

    def __init__(self, root: tk.Tk):
        self.root = root
        root.title(APP_TITLE)
        set_window_icon(root)
        apply_theme(root)
        dpi.apply_window_size(root, 1240, 880, 1040, 840)

        # 文档状态
        self.docs: list[pymupdf.Document] = []
        self.doc_paths: list[str] = []
        self.page_map: list[tuple[int, int]] = []
        self.doc: pymupdf.Document | None = None
        self.doc_start: list[int] = []
        self.cur_file = 0
        self.cur_page = 0
        self.zoom = 1.0
        self.pdf_path = ""

        # 编辑状态
        self.selections: list[Selection] = []
        self.selected: int | None = None
        self.edit_mode = EditMode.REPLACE
        self.project_path = ""
        self.sample_path = ""
        self.workbench_state: WorkbenchState | None = None
        self.workbench = None  # LayoutWorkbench | None（延迟导入，避免循环）

        # 渲染与拖拽临时状态
        self.photo: ImageTk.PhotoImage | None = None
        self.preview_photo: ImageTk.PhotoImage | None = None
        self.preview_scale = 1.0
        self._preview_origin = (0, 0)
        self._preview_drag_start: tuple[int, int] | None = None
        self._preview_temp: int | None = None
        self._drag_start: tuple[float, float] | None = None
        self._temp_rect: int | None = None

        self._build_ui()
        self._bind_keys()
        self.show_empty_hint()

    # ── 界面搭建 ──────────────────────────────────────────────

    def _build_ui(self) -> None:
        self._build_menu()
        self._build_statusbar()
        self._build_toolbar()
        self._build_body()
        attach_tooltips(self.root, BUTTON_TIPS)
        self.set_edit_mode(EditMode.REPLACE, announce=False)

    def _build_menu(self) -> None:
        menubar = tk.Menu(self.root, font=FONT)
        font_kw = {"font": FONT}

        file_menu = tk.Menu(menubar, tearoff=0, **font_kw)
        file_menu.add_command(label="添加 PDF…", accelerator="Ctrl+O", command=self.add_pdf)
        file_menu.add_command(label="从图片生成 PDF…", accelerator="Ctrl+I", command=self.open_image_pdf)
        file_menu.add_command(label="载入示例", command=self.load_sample)
        file_menu.add_separator()
        file_menu.add_command(label="导出新 PDF…", accelerator="Ctrl+E", command=self.export_pdf)
        file_menu.add_separator()
        file_menu.add_command(label="清空文件", command=self.clear_all_files)
        file_menu.add_separator()
        file_menu.add_command(label="退出", command=self.root.destroy)
        menubar.add_cascade(label="文件", menu=file_menu)

        proj_menu = tk.Menu(menubar, tearoff=0, **font_kw)
        proj_menu.add_command(label="打开工程…", accelerator="Ctrl+Shift+O", command=self.open_project)
        proj_menu.add_command(label="保存工程", accelerator="Ctrl+S", command=self.save_project)
        proj_menu.add_command(
            label="另存为…", accelerator="Ctrl+Shift+S", command=lambda: self.save_project(save_as=True)
        )
        self.recent_menu = tk.Menu(proj_menu, tearoff=0, postcommand=self._refresh_recent_menu, **font_kw)
        proj_menu.add_cascade(label="最近工程", menu=self.recent_menu)
        proj_menu.add_separator()
        proj_menu.add_command(label="清空最近列表", command=self._clear_recent)
        menubar.add_cascade(label="工程", menu=proj_menu)

        view_menu = tk.Menu(menubar, tearoff=0, **font_kw)
        view_menu.add_command(label="上一页", accelerator="PgUp", command=self.prev_page)
        view_menu.add_command(label="下一页", accelerator="PgDn", command=self.next_page)
        view_menu.add_separator()
        view_menu.add_command(
            label="放大", accelerator="Ctrl++", command=lambda: self.set_zoom(self.zoom + self.ZOOM_STEP)
        )
        view_menu.add_command(
            label="缩小", accelerator="Ctrl+-", command=lambda: self.set_zoom(self.zoom - self.ZOOM_STEP)
        )
        view_menu.add_command(label="重置缩放", accelerator="Ctrl+0", command=lambda: self.set_zoom(1.0))
        view_menu.add_separator()
        view_menu.add_command(label="拼版工作台", accelerator="Ctrl+P", command=self.open_workbench)
        menubar.add_cascade(label="视图", menu=view_menu)

        help_menu = tk.Menu(menubar, tearoff=0, **font_kw)
        help_menu.add_command(label="快捷键", command=self.show_shortcuts)
        help_menu.add_command(label="关于", command=self.show_about)
        menubar.add_cascade(label="帮助", menu=help_menu)

        self.root.configure(menu=menubar)

    def _build_statusbar(self) -> None:
        bar = ttk.Frame(self.root, padding=(10, 6, 10, 8))
        bar.pack(side="bottom", fill="x")
        self.status_var = tk.StringVar(value="请先添加 PDF 文件")
        ttk.Label(bar, textvariable=self.status_var, style="Status.TLabel", anchor="w").pack(
            side="left", fill="x", expand=True
        )
        ttk.Button(bar, text="导出新 PDF", style="Success.TButton", command=self.export_pdf).pack(side="right")

    def _build_toolbar(self) -> None:
        bar = ttk.Frame(self.root, padding=(10, 8, 10, 2))
        bar.pack(side="top", fill="x")

        ttk.Button(bar, text="＋ 添加 PDF", style="Accent.TButton", command=self.add_pdf).pack(side="left")
        ttk.Button(bar, text="载入示例", command=self.load_sample).pack(side="left", padx=(6, 0))
        ttk.Button(bar, text="图片转 PDF", command=self.open_image_pdf).pack(side="left", padx=(6, 0))
        self._toolbar_separator(bar)

        ttk.Button(bar, text="◀", width=3, command=self.prev_page).pack(side="left")
        self.page_var = tk.StringVar(value="1")
        self.page_entry = ttk.Entry(bar, textvariable=self.page_var, width=5, justify="center")
        self.page_entry.pack(side="left", padx=4)
        self.page_entry.bind("<Return>", lambda _e: self.jump_page())
        self.page_label = ttk.Label(bar, text="/ 0", style="Muted.TLabel")
        self.page_label.pack(side="left")
        ttk.Button(bar, text="▶", width=3, command=self.next_page).pack(side="left", padx=(4, 0))
        self._toolbar_separator(bar)

        ttk.Button(bar, text="−", width=3, command=lambda: self.set_zoom(self.zoom - self.ZOOM_STEP)).pack(side="left")
        self.zoom_label = ttk.Label(bar, text="100%", width=6, anchor="center", style="Muted.TLabel")
        self.zoom_label.pack(side="left", padx=4)
        ttk.Button(bar, text="+", width=3, command=lambda: self.set_zoom(self.zoom + self.ZOOM_STEP)).pack(side="left")
        ttk.Button(bar, text="重置", command=lambda: self.set_zoom(1.0)).pack(side="left", padx=(6, 0))

        ttk.Button(bar, text="拼版工作台", style="Accent.TButton", command=self.open_workbench).pack(side="right")

    @staticmethod
    def _toolbar_separator(bar: ttk.Frame) -> None:
        ttk.Separator(bar, orient="vertical").pack(side="left", fill="y", padx=10, pady=2)

    def _build_body(self) -> None:
        body = ttk.Frame(self.root, padding=(10, 6, 10, 0))
        body.pack(side="top", fill="both", expand=True)

        left = ttk.Frame(body)
        self.canvas = tk.Canvas(left, bg=CANVAS_BG, highlightthickness=1, highlightbackground=BORDER)
        self.hbar = ttk.Scrollbar(left, orient="horizontal", command=self.canvas.xview)
        self.vbar = ttk.Scrollbar(left, orient="vertical", command=self.canvas.yview)
        self.canvas.configure(xscrollcommand=self.hbar.set, yscrollcommand=self.vbar.set)
        self.hbar.pack(side="bottom", fill="x")
        self.vbar.pack(side="right", fill="y")
        self.canvas.pack(side="left", fill="both", expand=True)
        self.canvas.bind("<ButtonPress-1>", self.on_press)
        self.canvas.bind("<B1-Motion>", self.on_drag)
        self.canvas.bind("<ButtonRelease-1>", self.on_release)
        self.canvas.bind("<MouseWheel>", self.on_wheel)
        self.canvas.bind("<Control-MouseWheel>", self.on_ctrl_wheel)
        self.canvas.bind("<Configure>", self._on_canvas_configure)

        # 侧栏先于画布 pack：窗口变窄时优先压缩画布，侧栏不会被裁掉
        right = ScrollableFrame(body, width=dpi.px(self.root, 318))
        right.pack(side="right", fill="y", padx=(10, 0))
        left.pack(side="left", fill="both", expand=True)
        self._build_sidebar(right.body)

    def _build_sidebar(self, parent: ttk.Frame) -> None:
        files = ttk.LabelFrame(parent, text=" PDF 文件（点击切换当前文件） ", padding=6)
        files.pack(fill="x")
        self.pdf_listbox = tk.Listbox(
            files,
            height=3,
            selectmode="single",
            exportselection=False,
            activestyle="none",
            font=FONT_LIST,
            bg=PANEL,
        )
        self.pdf_listbox.pack(fill="x")
        self.pdf_listbox.bind("<<ListboxSelect>>", self.on_pdf_select)
        ttk.Button(files, text="清空文件", style="Compact.TButton", command=self.clear_all_files).pack(
            anchor="e", pady=(4, 0)
        )

        sels = ttk.LabelFrame(parent, text=" 全部选区（共 0 个，可排序） ", padding=6)
        self.sels_frame = sels
        sels.pack(fill="x", pady=(6, 0))
        self.listbox = tk.Listbox(
            sels,
            height=3,
            selectmode="single",
            exportselection=False,
            activestyle="none",
            font=FONT_LIST,
            bg=PANEL,
        )
        self.listbox.pack(fill="x")
        self.listbox.bind("<<ListboxSelect>>", self.on_list_select)
        grid = ttk.Frame(sels)
        grid.pack(fill="x", pady=(6, 0))
        grid.columnconfigure(0, weight=1)
        grid.columnconfigure(1, weight=1)
        self.up_btn = ttk.Button(grid, text="↑ 上移", command=self.move_up)
        self.up_btn.grid(row=0, column=0, sticky="ew", padx=(0, 3), pady=(0, 3))
        self.down_btn = ttk.Button(grid, text="↓ 下移", command=self.move_down)
        self.down_btn.grid(row=0, column=1, sticky="ew", padx=(3, 0), pady=(0, 3))
        ttk.Button(grid, text="删除", command=self.delete_selected).grid(
            row=1, column=0, sticky="ew", padx=(0, 3), pady=(3, 0)
        )
        ttk.Button(grid, text="清空本页", command=self.clear_page).grid(
            row=1, column=1, sticky="ew", padx=(3, 0), pady=(3, 0)
        )

        edit = ttk.LabelFrame(parent, text=" 选区预览与文字修改 ", padding=6)
        edit.pack(fill="x", pady=(6, 0))
        self.preview_canvas = tk.Canvas(
            edit, height=dpi.px(self.root, 150), bg=PANEL, highlightthickness=1, highlightbackground=BORDER
        )
        self.preview_canvas.pack(fill="x")
        self.preview_canvas.bind("<ButtonPress-1>", self.on_preview_press)
        self.preview_canvas.bind("<B1-Motion>", self.on_preview_drag)
        self.preview_canvas.bind("<ButtonRelease-1>", self.on_preview_release)

        info = ttk.Frame(edit)
        info.pack(fill="x", pady=(6, 0))
        self.edit_info = ttk.Label(info, text="改写 0 ／ 擦除 0", style="Muted.TLabel")
        self.edit_info.pack(side="left")
        ttk.Button(info, text="撤销上一处", command=self.undo_edit).pack(side="right")

        modes = ttk.Frame(edit)
        modes.pack(fill="x", pady=(6, 0))
        modes.columnconfigure(0, weight=1)
        modes.columnconfigure(1, weight=1)
        self.mode_replace_btn = ttk.Button(
            modes,
            text="改写文字",
            style="Compact.TButton",
            command=lambda: self.set_edit_mode(EditMode.REPLACE),
        )
        self.mode_replace_btn.grid(row=0, column=0, sticky="ew", padx=(0, 3))
        self.mode_erase_btn = ttk.Button(
            modes,
            text="擦除内容",
            style="Compact.TButton",
            command=lambda: self.set_edit_mode(EditMode.ERASE),
        )
        self.mode_erase_btn.grid(row=0, column=1, sticky="ew", padx=(3, 0))
        ttk.Button(modes, text="清除全部", style="Compact.TButton", command=self.clear_edits).grid(
            row=1, column=0, columnspan=2, sticky="ew", pady=(6, 0)
        )

    def _bind_keys(self) -> None:
        bind = self.root.bind
        bind("<Control-o>", lambda _e: self.add_pdf())
        bind("<Control-i>", lambda _e: self.open_image_pdf())
        bind("<Control-O>", lambda _e: self.open_project())  # Ctrl+Shift+O
        bind("<Control-s>", lambda _e: self.save_project())
        bind("<Control-S>", lambda _e: self.save_project(save_as=True))  # Ctrl+Shift+S
        bind("<Control-e>", lambda _e: self.export_pdf())
        bind("<Control-z>", lambda _e: self.undo_last())
        bind("<Control-p>", lambda _e: self.open_workbench())
        bind("<Control-plus>", lambda _e: self.set_zoom(self.zoom + self.ZOOM_STEP))
        bind("<Control-equal>", lambda _e: self.set_zoom(self.zoom + self.ZOOM_STEP))
        bind("<Control-minus>", lambda _e: self.set_zoom(self.zoom - self.ZOOM_STEP))
        bind("<Control-0>", lambda _e: self.set_zoom(1.0))
        bind("<Delete>", lambda _e: self.delete_selected())
        bind("<Up>", lambda _e: self.move_up())
        bind("<Down>", lambda _e: self.move_down())
        bind("<Prior>", lambda _e: self.prev_page())
        bind("<Next>", lambda _e: self.next_page())

    # ── 弹窗与提示 ────────────────────────────────────────────

    def show_about(self) -> None:
        show_text_dialog(
            self.root,
            "关于",
            "创意来源：叶腾飞（原版 1.1.0）\n"
            "作者：张悦\n"
            "邮箱：viechang@foxmail.com\n"
            f"版本：{__version__}（Python 3.14 重构版）\n"
            "许可：PolyForm Noncommercial 1.0.0\n"
            "　　　源码开放 · 免费使用 · 禁止商用\n\n"
            "功能：多 PDF 选区裁剪、改写/擦除文字、图片转 PDF、所见即所得拼版导出、\n"
            "底稿叠加、工程保存与导出预览。\n\n"
            f"日志：{tempfile.gettempdir()}\\PDFCropTool.log",
            heading="PDF 选区裁剪合并工具",
        )

    def show_shortcuts(self) -> None:
        show_text_dialog(
            self.root,
            "快捷键",
            "Ctrl+O        添加 PDF\n"
            "Ctrl+I        从图片生成 PDF\n"
            "Ctrl+E        导出新 PDF\n"
            "Ctrl+S        保存工程\n"
            "Ctrl+Shift+O  打开工程\n"
            "Ctrl+P        拼版工作台\n"
            "Ctrl+Z        撤销最后一个选区\n"
            "Delete        删除选中选区\n"
            "↑ / ↓         选区上移 / 下移\n"
            "PgUp / PgDn   上一页 / 下一页\n"
            "Ctrl+滚轮     缩放预览\n"
            "Ctrl+0        重置缩放",
            heading="快捷键",
        )

    def set_status(self, text: str) -> None:
        self.status_var.set(text)

    def _workbench_open(self) -> bool:
        return self.workbench is not None and self.workbench.winfo_exists()

    # ── 文档管理：添加 / 合并 / 清空 ──────────────────────────

    def add_pdf(self) -> None:
        """可一次选择多个 PDF；新文件追加到末尾，已有选区的页码保持有效。"""
        if self._workbench_open():
            messagebox.showinfo("提示", "请先关闭拼版工作台，再添加 PDF。", parent=self.root)
            self.workbench.lift()
            return
        paths = filedialog.askopenfilenames(
            title="选择 PDF（可多选）", filetypes=[("PDF 文件", "*.pdf"), ("所有文件", "*.*")]
        )
        if paths:
            self._add_paths(paths)

    def _open_document(self, path: str, parent: tk.Misc | None = None) -> pymupdf.Document | None:
        """打开 PDF，处理加密与空文档；失败时弹窗并返回 None。"""
        parent = parent or self.root
        try:
            doc = pymupdf.open(path)
        except Exception as exc:
            logger.exception("打开 %s 失败", path)
            messagebox.showerror("打开失败", f"{os.path.basename(path)}：{exc}", parent=parent)
            return None
        if doc.needs_pass:
            pwd = simpledialog.askstring(
                "加密 PDF", f"请输入密码（{os.path.basename(path)}）：", show="*", parent=parent
            )
            if pwd is None or not doc.authenticate(pwd):
                messagebox.showerror("错误", "密码错误或取消，跳过该文件。", parent=parent)
                doc.close()
                return None
        if doc.page_count == 0:
            messagebox.showerror("错误", "该 PDF 没有页面，已跳过。", parent=parent)
            doc.close()
            return None
        return doc

    def _add_paths(self, paths: Iterable[str]) -> None:
        """把用户选择的 PDF 追加到文档列表；跳过重复、解密失败和空文档。"""
        added = 0
        first_new = len(self.docs)
        for path in paths:
            if path in self.doc_paths:
                continue
            doc = self._open_document(path)
            if doc is None:
                continue
            self.docs.append(doc)
            self.doc_paths.append(path)
            added += 1
        if added == 0:
            return

        # 重新合并所有 PDF 为一个文档，并跳转到新加入的第一个文件
        self.rebuild_doc()
        self.cur_file = first_new
        self.cur_page = self.doc_start[first_new]
        self.refresh_pdf_list()
        self.set_status(
            f"已添加 {added} 个 PDF，共 {len(self.docs)} 个文件 / {self.doc.page_count} 页"
            f"｜当前：{os.path.basename(self.doc_paths[self.cur_file])}"
        )
        self.render_page()

    def rebuild_doc(self) -> None:
        """把所有源 PDF 合并成一个虚拟文档（页码连续），并记录每个文件的起始页。"""
        if self.doc:
            self.doc.close()
        self.doc = pymupdf.open()
        self.page_map, self.doc_start = [], []
        for di, src in enumerate(self.docs):
            self.doc_start.append(self.doc.page_count)
            self.doc.insert_pdf(src)
            for local_page in range(src.page_count):
                self.page_map.append((di, local_page))
        self.pdf_path = self.doc_paths[0] if self.doc_paths else ""
        self.cur_file = max(0, min(self.cur_file, len(self.docs) - 1))

    def clear_all_files(self) -> None:
        if self._workbench_open():
            messagebox.showinfo("提示", "请先关闭拼版工作台。", parent=self.root)
            self.workbench.lift()
            return
        if self.doc:
            self.doc.close()
        for doc in self.docs:
            doc.close()
        self.docs, self.doc_paths, self.page_map, self.doc_start = [], [], [], []
        self.doc, self.pdf_path = None, ""
        self.selections, self.selected = [], None
        self.cur_file, self.cur_page = 0, 0
        self.pdf_listbox.delete(0, "end")
        self.clear_preview()
        self.project_path = ""
        self.workbench_state = None
        self.show_empty_hint()
        self.page_var.set("1")
        self.page_label.config(text="/ 0")
        self.refresh_list()
        self.set_status("已清空文件，请添加 PDF")

    # ── 页面信息与列表刷新 ────────────────────────────────────

    def page_info(self, pno: int) -> str:
        """把合并文档页码显示为 D源文件-页内页码。"""
        if 0 <= pno < len(self.page_map):
            di, local = self.page_map[pno]
            return f"D{di + 1}-P{local + 1}"
        return f"P{pno + 1}"

    def file_page_range(self) -> tuple[int, int]:
        """当前文件在合并文档中的全局页号范围 (起始, 结束)。"""
        if not self.docs or self.cur_file >= len(self.docs):
            return 0, 0
        lo = self.doc_start[self.cur_file]
        return lo, lo + self.docs[self.cur_file].page_count - 1

    def refresh_pdf_list(self) -> None:
        """刷新右侧「PDF 文件列表」，并高亮当前正在预览的文件。"""
        self.pdf_listbox.delete(0, "end")
        for i, (path, doc) in enumerate(zip(self.doc_paths, self.docs, strict=True)):
            self.pdf_listbox.insert("end", f"{i + 1}. {os.path.basename(path)}（{doc.page_count} 页）")
        if self.docs and 0 <= self.cur_file < len(self.docs):
            self.pdf_listbox.selection_clear(0, "end")
            self.pdf_listbox.selection_set(self.cur_file)
            self.pdf_listbox.see(self.cur_file)

    def on_pdf_select(self, _event=None) -> None:
        sel = self.pdf_listbox.curselection()
        if not sel or not self.docs:
            return
        fi = sel[0]
        if fi == self.cur_file:
            return
        self.cur_file = fi
        self.cur_page = self.doc_start[fi]
        self.render_page()
        self.set_status(
            f"当前文件：{os.path.basename(self.doc_paths[fi])}（{self.docs[fi].page_count} 页），可框选区域"
        )

    # ── 翻页与缩放 ────────────────────────────────────────────

    def _clamp_page(self, page: int) -> int:
        """翻页限定在当前 PDF 文件内，不会自动翻到下一个文件。"""
        if not self.doc:
            return 0
        lo, hi = self.file_page_range()
        return max(lo, min(page, hi))

    def prev_page(self) -> None:
        self.goto_page(self.cur_page - 1)

    def next_page(self) -> None:
        self.goto_page(self.cur_page + 1)

    def jump_page(self) -> None:
        """页码输入框用「当前文件内的页码」，内部转换为全局页号。"""
        lo, _hi = self.file_page_range()
        try:
            local = int(self.page_var.get()) - 1
        except ValueError:
            local = self.cur_page - lo
        self.goto_page(lo + local)

    def goto_page(self, page: int) -> None:
        if not self.doc:
            messagebox.showinfo("提示", "请先打开 PDF。", parent=self.root)
            return
        page = self._clamp_page(page)
        if page == self.cur_page and self.photo is not None:
            return
        self.cur_page = page
        self.render_page()

    def set_zoom(self, zoom: float) -> None:
        zoom = max(self.ZOOM_MIN, min(self.ZOOM_MAX, round(zoom, 2)))
        if zoom == self.zoom:
            return
        self.zoom = zoom
        self.zoom_label.config(text=f"{round(zoom * 100)}%")
        if self.doc:
            self.render_page()

    def on_wheel(self, event) -> None:
        self.canvas.yview_scroll(-(event.delta // 120), "units")

    def on_ctrl_wheel(self, event) -> None:
        self.set_zoom(self.zoom + (self.ZOOM_STEP if event.delta > 0 else -self.ZOOM_STEP))

    def _on_canvas_configure(self, _event=None) -> None:
        if not self.doc:
            self.show_empty_hint()

    # ── 页面渲染 ──────────────────────────────────────────────

    def render_page(self) -> None:
        if not self.doc:
            return
        self.set_status("渲染中…")
        self.root.update_idletasks()
        try:
            scale = self.display_scale()
            img = pdfops.render_page_image(self.doc, self.cur_page, scale)
            self.photo = ImageTk.PhotoImage(img)
            self.canvas.delete("all")
            self.canvas.create_image(0, 0, anchor="nw", image=self.photo)
            self.canvas.configure(scrollregion=(0, 0, img.width, img.height))
            lo, _hi = self.file_page_range()
            local = self.cur_page - lo + 1
            self.page_var.set(str(local))
            total = self.docs[self.cur_file].page_count if self.docs else 0
            self.page_label.config(text=f"/ {total}")
            self.refresh_pdf_list()
            self.redraw_rects()
            self.refresh_list()
            self.set_status(
                f"文件 {self.cur_file + 1}/{len(self.docs)}：{os.path.basename(self.doc_paths[self.cur_file])}"
                f" ｜ 第 {local} / {total} 页 ｜ 缩放 {round(self.zoom * 100)}% ｜ 左键拖拽框选"
            )
        except Exception as exc:
            logger.exception("渲染页面失败")
            self.set_status(f"渲染失败：{exc}")

    def show_empty_hint(self) -> None:
        """没有打开 PDF 时在画布上给出三步引导，避免新用户面对空界面。"""
        self.canvas.delete("all")
        self.root.update_idletasks()
        w = max(self.canvas.winfo_width(), dpi.px(self.root, 420))
        h = max(self.canvas.winfo_height(), dpi.px(self.root, 320))
        cx = w / 2.0
        title = self.canvas.create_text(
            cx,
            h * 0.28,
            text="三步做出一份新 PDF",
            anchor="n",
            font=("Microsoft YaHei UI", 18),
            fill="#2c3e50",
        )
        title_box = self.canvas.bbox(title)
        body_y = (title_box[3] if title_box else int(h * 0.28)) + dpi.px(self.root, 24)
        self.canvas.create_text(
            cx,
            body_y,
            anchor="n",
            text=(
                "① 点左上「＋ 添加 PDF」选文件，或直接点「载入示例」\n"
                "② 在页面上按住左键拖出题目区域，可翻页、可添加多个 PDF\n"
                "③ 点右下「导出新 PDF」，先看预览再确认；想自由排版就进「拼版工作台」\n\n"
                "小提示：选区可在右侧排序、预览、改文字或擦除；\n做完记得「保存工程」，下次打开可接着做。"
            ),
            font=("Microsoft YaHei UI", 11),
            fill="#445566",
            justify="center",
        )
        self.canvas.configure(scrollregion=(0, 0, w, h))

    # ── 画布框选 ──────────────────────────────────────────────

    def display_scale(self) -> float:
        """画布上 1 pt 对应的物理像素数：用户缩放 × 屏幕 DPI 倍率。

        这样「100%」在高分屏上仍占据与 96 DPI 屏相同的物理大小，
        选区坐标（pt）与画布像素的换算也统一走这里。
        """
        return self.zoom * dpi.ui_scale(self.root)

    def _canvas_to_pt(self, x: float, y: float) -> tuple[float, float]:
        scale = self.display_scale()
        return x / scale, y / scale

    def on_press(self, event) -> None:
        if not self.doc:
            return
        self._drag_start = (self.canvas.canvasx(event.x), self.canvas.canvasy(event.y))
        if self._temp_rect:
            self.canvas.delete(self._temp_rect)
            self._temp_rect = None

    def on_drag(self, event) -> None:
        if self._drag_start is None or not self.doc:
            return
        x = self.canvas.canvasx(event.x)
        y = self.canvas.canvasy(event.y)
        if self._temp_rect:
            self.canvas.delete(self._temp_rect)
        self._temp_rect = self.canvas.create_rectangle(
            self._drag_start[0],
            self._drag_start[1],
            x,
            y,
            outline=SELECT_RECT,
            width=2,
            dash=(5, 3),
        )

    def on_release(self, event) -> None:
        if self._drag_start is None or not self.doc:
            self._drag_start = None
            return
        sx, sy = self._drag_start
        self._drag_start = None
        x = self.canvas.canvasx(event.x)
        y = self.canvas.canvasy(event.y)
        if self._temp_rect:
            self.canvas.delete(self._temp_rect)
            self._temp_rect = None

        px0, py0 = self._canvas_to_pt(min(sx, x), min(sy, y))
        px1, py1 = self._canvas_to_pt(max(sx, x), max(sy, y))
        rect = Rect.from_points(px0, py0, px1, py1)
        if not rect.is_valid(min_size=4.0):
            return
        page_rect = self.doc[self.cur_page].rect
        rect = rect.clamped(page_rect.width, page_rect.height)
        if not rect.is_valid():
            return

        self.selections.append(Selection(self.cur_page, rect))
        self.selected = len(self.selections) - 1
        self.redraw_rects()
        self.refresh_list()
        self.render_preview(self.selected)
        self.set_status(
            f"已添加选区：{rect.width:.0f}×{rect.height:.0f} pt"
            f"（{self.page_info(self.cur_page)}，共 {len(self.selections)} 个）"
        )

    def redraw_rects(self) -> None:
        self.canvas.delete("sel")
        scale = self.display_scale()
        for i, sel in enumerate(self.selections):
            if sel.page != self.cur_page:
                continue
            r = sel.rect
            self.canvas.create_rectangle(
                r.x0 * scale,
                r.y0 * scale,
                r.x1 * scale,
                r.y1 * scale,
                outline=SELECT_NORMAL,
                width=2,
                tags=("sel", f"sel_{i}"),
            )
        if self.selected is not None and self.selected < len(self.selections):
            sel = self.selections[self.selected]
            if sel.page == self.cur_page:
                r = sel.rect
                self.canvas.create_rectangle(
                    r.x0 * scale,
                    r.y0 * scale,
                    r.x1 * scale,
                    r.y1 * scale,
                    outline=SELECT_ACTIVE,
                    width=3,
                    tags="sel",
                )

    # ── 选区列表 ──────────────────────────────────────────────

    def _current_selection(self) -> Selection | None:
        if self.selected is not None and 0 <= self.selected < len(self.selections):
            return self.selections[self.selected]
        return None

    def _edit_counts(self) -> tuple[int, int]:
        sel = self._current_selection()
        if sel is None:
            return 0, 0
        return sel.replace_count, sel.erase_count

    def refresh_list(self) -> None:
        self.listbox.delete(0, "end")
        for i, sel in enumerate(self.selections):
            r = sel.rect
            rep, era = sel.replace_count, sel.erase_count
            mark = (f"  ✎{rep}" if rep else "") + (f"  ⌫{era}" if era else "")
            self.listbox.insert(
                "end",
                f"{i + 1:02d}. {self.page_info(sel.page):<7s} ({r.x0:3.0f},{r.y0:3.0f})"
                f" {r.width:3.0f}×{r.height:<3.0f} pt{mark}",
            )
        if self.selected is not None and 0 <= self.selected < len(self.selections):
            self.listbox.selection_set(self.selected)
            self.listbox.see(self.selected)
        self.sels_frame.configure(text=f" 全部选区（共 {len(self.selections)} 个，可排序） ")
        self.up_btn.config(state="normal" if self.selected not in (None, 0) else "disabled")
        self.down_btn.config(
            state="normal" if self.selected is not None and self.selected < len(self.selections) - 1 else "disabled"
        )
        rep, era = self._edit_counts()
        self.edit_info.config(text=f"改写 {rep} ／ 擦除 {era}")

    def on_list_select(self, _event=None) -> None:
        sel = self.listbox.curselection()
        if not sel:
            return
        i = sel[0]
        self.selected = i
        pno = self.selections[i].page
        if 0 <= pno < len(self.page_map):
            di = self.page_map[pno][0]
            if di != self.cur_file:
                self.cur_file = di
        if pno != self.cur_page:
            self.goto_page(pno)
        self.redraw_rects()
        self.render_preview(i)

    # ── 选区预览与改写/擦除 ──────────────────────────────────

    def clear_preview(self) -> None:
        self.preview_canvas.delete("all")
        self.preview_photo = None
        self._preview_origin = (0, 0)
        self.edit_info.config(text="改写 0 ／ 擦除 0")

    def render_preview(self, index: int | None) -> None:
        if not self.doc or index is None or not 0 <= index < len(self.selections):
            self.clear_preview()
            return
        sel = self.selections[index]
        render_zoom = 2.0 * dpi.ui_scale(self.root)
        try:
            img = pdfops.render_selection_image(self.doc, sel, zoom=render_zoom)
        except Exception as exc:
            logger.exception("渲染选区预览失败")
            self.clear_preview()
            self.set_status(f"预览失败：{exc}")
            return

        avail_w = self.preview_canvas.winfo_width() - 6
        avail_h = self.preview_canvas.winfo_height() - 6
        if avail_w < 60 or avail_h < 60:  # 窗口还没布局完，用默认尺寸
            avail_w, avail_h = dpi.px(self.root, 300), dpi.px(self.root, 182)
        ratio = min(avail_w / img.width, avail_h / img.height, 1.0)
        if ratio < 1.0:
            img = img.resize(
                (max(1, int(img.width * ratio)), max(1, int(img.height * ratio))),
                Image.Resampling.LANCZOS,
            )
        self.preview_photo = ImageTk.PhotoImage(img)
        self.preview_scale = render_zoom * ratio

        canvas_w = max(self.preview_canvas.winfo_width(), img.width)
        canvas_h = max(self.preview_canvas.winfo_height(), img.height)
        ox, oy = (canvas_w - img.width) // 2, (canvas_h - img.height) // 2
        self._preview_origin = (ox, oy)

        self.preview_canvas.delete("all")
        self.preview_canvas.create_image(ox, oy, anchor="nw", image=self.preview_photo)
        for edit in sel.edits:
            r = edit.rect
            self.preview_canvas.create_rectangle(
                ox + r.x0 * self.preview_scale,
                oy + r.y0 * self.preview_scale,
                ox + r.x1 * self.preview_scale,
                oy + r.y1 * self.preview_scale,
                outline=MUTED if edit.is_erase else SELECT_RECT,
                width=1,
                dash=(3, 2),
            )
        rep, era = self._edit_counts()
        self.edit_info.config(text=f"改写 {rep} ／ 擦除 {era}")

    def on_preview_press(self, event) -> None:
        if self.selected is None or not self.doc:
            return
        self._preview_drag_start = (event.x, event.y)
        if self._preview_temp:
            self.preview_canvas.delete(self._preview_temp)
            self._preview_temp = None

    def on_preview_drag(self, event) -> None:
        if self._preview_drag_start is None:
            return
        sx, sy = self._preview_drag_start
        if self._preview_temp:
            self.preview_canvas.delete(self._preview_temp)
        self._preview_temp = self.preview_canvas.create_rectangle(
            sx, sy, event.x, event.y, outline=SELECT_RECT, width=2, dash=(4, 2)
        )

    def on_preview_release(self, event) -> None:
        if self._preview_drag_start is None or self.selected is None:
            self._preview_drag_start = None
            return
        sx, sy = self._preview_drag_start
        self._preview_drag_start = None
        ex, ey = event.x, event.y
        if self._preview_temp:
            self.preview_canvas.delete(self._preview_temp)
            self._preview_temp = None
        if abs(ex - sx) < 4 or abs(ey - sy) < 4:
            return

        sc = self.preview_scale
        ox, oy = self._preview_origin
        sel = self.selections[self.selected]
        rx0, ry0 = (min(sx, ex) - ox) / sc, (min(sy, ey) - oy) / sc
        rx1, ry1 = (max(sx, ex) - ox) / sc, (max(sy, ey) - oy) / sc
        rx0, ry0 = max(0.0, rx0), max(0.0, ry0)
        rx1, ry1 = min(sel.rect.width, rx1), min(sel.rect.height, ry1)
        rect = Rect.from_points(rx0, ry0, rx1, ry1)
        if not rect.is_valid(min_size=2.0):
            return

        if self.edit_mode is EditMode.ERASE:
            text, font_size = "", 0.0
        else:
            text = simpledialog.askstring("改写文字", "输入新文字（原区域将被白色覆盖）：", parent=self.root)
            if not text:
                return
            font_size = max(8.0, rect.height * 0.72)

        sel.edits.append(TextEdit(rect, text, font_size))
        self.render_preview(self.selected)
        self.refresh_list()
        self.set_status("已记录擦除区域" if not text else f"已记录文字修改：{text}")

    def set_edit_mode(self, mode: EditMode, announce: bool = True) -> None:
        self.edit_mode = mode
        self.mode_replace_btn.configure(style="ReplaceOn.TButton" if mode is EditMode.REPLACE else "Compact.TButton")
        self.mode_erase_btn.configure(style="EraseOn.TButton" if mode is EditMode.ERASE else "Compact.TButton")
        if announce:
            self.set_status(
                f"当前模式：{'改写文字' if mode is EditMode.REPLACE else '擦除内容'}（在右侧预览图上拖拽框选即可应用）"
            )

    def clear_edits(self) -> None:
        sel = self._current_selection()
        if sel is None:
            return
        sel.edits.clear()
        self.render_preview(self.selected)
        self.refresh_list()
        self.set_status("已清除本选区的全部改写与擦除")

    def undo_edit(self) -> None:
        sel = self._current_selection()
        if sel is None or not sel.edits:
            return
        sel.edits.pop()
        self.render_preview(self.selected)
        self.refresh_list()
        self.set_status("已撤销本选区最后一处改写/擦除")

    # ── 选区排序与删除 ────────────────────────────────────────

    def _after_reorder(self, message: str) -> None:
        self.refresh_list()
        self.redraw_rects()
        self.render_preview(self.selected)
        self.set_status(message)

    def move_up(self) -> None:
        i = self.selected
        if i is None or i <= 0 or i >= len(self.selections):
            return
        self.selections[i - 1], self.selections[i] = self.selections[i], self.selections[i - 1]
        self.selected = i - 1
        self._after_reorder(f"已上移到第 {self.selected + 1} 位（导出顺序已更新）")

    def move_down(self) -> None:
        i = self.selected
        if i is None or i < 0 or i >= len(self.selections) - 1:
            return
        self.selections[i + 1], self.selections[i] = self.selections[i], self.selections[i + 1]
        self.selected = i + 1
        self._after_reorder(f"已下移到第 {self.selected + 1} 位（导出顺序已更新）")

    def delete_selected(self) -> None:
        i = self.selected
        if i is None or not self.doc or i >= len(self.selections):
            return
        self.selections.pop(i)
        self.selected = min(i, len(self.selections) - 1) if self.selections else None
        self.redraw_rects()
        self.refresh_list()
        self.render_preview(self.selected)
        self.set_status("已删除选区")

    def clear_page(self) -> None:
        if not self.doc:
            return
        self.selections = [sel for sel in self.selections if sel.page != self.cur_page]
        self.selected = None
        self.clear_preview()
        self.redraw_rects()
        self.refresh_list()
        self.set_status("已清空本页选区")

    def undo_last(self) -> None:
        if not self.doc or not self.selections:
            self.set_status("没有可撤销的选区")
            return
        sel = self.selections.pop()
        self.selected = None
        self.clear_preview()
        self.redraw_rects()
        self.refresh_list()
        self.set_status(f"已撤销最后一个选区（{self.page_info(sel.page)}）")

    # ── 示例 ──────────────────────────────────────────────────

    def load_sample(self) -> None:
        """生成一份 2 页示例作业，让新用户几十秒就能走通全流程。"""
        if self._workbench_open():
            messagebox.showinfo("提示", "请先关闭拼版工作台，再载入示例。", parent=self.root)
            self.workbench.lift()
            return
        if self.sample_path and self.sample_path in self.doc_paths:
            self.cur_file = self.doc_paths.index(self.sample_path)
            self.cur_page = self.doc_start[self.cur_file]
            self.refresh_pdf_list()
            self.render_page()
            self.set_status("示例已在文件列表中，已切换到它")
            return
        # 独立临时目录 + 固定文件名：既避免另一个运行实例锁住同名文件，
        # 又让文件列表/状态栏显示「示例作业.pdf」而不是随机后缀的临时名
        sample_dir = Path(tempfile.mkdtemp(prefix="PDFCropTool_示例_"))
        path = str(sample_dir / "示例作业.pdf")
        try:
            pdfops.create_sample_pdf(path)
        except Exception as exc:
            logger.exception("生成示例失败")
            messagebox.showerror("示例生成失败", str(exc), parent=self.root)
            return
        self.sample_path = path
        self._add_paths([path])
        self.set_status("已载入示例：框选一道题 → 导出新 PDF，就能看到预览效果")

    # ── 图片转 PDF ────────────────────────────────────────────

    def open_image_pdf(self) -> None:
        """打开图片转 PDF 窗口；生成后的 PDF 自动加入文件列表。"""
        if self._workbench_open():
            messagebox.showinfo("提示", "请先关闭拼版工作台，再从图片生成 PDF。", parent=self.root)
            self.workbench.lift()
            return
        from .imgpdf import ImageToPdfDialog

        ImageToPdfDialog(self)

    # ── 工程保存 / 打开 / 最近 ────────────────────────────────

    def save_project(self, save_as: bool = False) -> None:
        path = self.project_path
        if save_as or not path:
            path = filedialog.asksaveasfilename(
                title="保存工程",
                defaultextension=prj.EXT,
                filetypes=[("PDFCropTool 工程", "*.pdfcrop"), ("所有文件", "*.*")],
                initialfile="我的选区.pdfcrop",
            )
            if not path:
                return
        try:
            if self._workbench_open():
                self.workbench.sync_state()
            data = prj.build_project(
                self.doc_paths,
                self.selections,
                self.workbench_state,
                view={"cur_file": self.cur_file, "cur_page": self.cur_page, "zoom": self.zoom},
            )
            prj.save_project(path, data)
        except Exception as exc:
            logger.exception("保存工程失败")
            messagebox.showerror("保存工程失败", str(exc), parent=self.root)
            return
        self.project_path = path
        prj.add_recent(path)
        self.set_status(f"工程已保存：{path}（{len(self.selections)} 个选区）")

    def open_project(self, path: str | None = None) -> None:
        """打开 .pdfcrop 工程：恢复 PDF 列表、选区、改写记录与拼版布局。"""
        if self._workbench_open():
            messagebox.showinfo("提示", "请先关闭拼版工作台，再打开工程。", parent=self.root)
            self.workbench.lift()
            return
        if not path:
            path = filedialog.askopenfilename(
                title="打开工程",
                defaultextension=prj.EXT,
                filetypes=[("PDFCropTool 工程", "*.pdfcrop"), ("所有文件", "*.*")],
            )
            if not path:
                return
        try:
            data = prj.load_project(path)
        except Exception as exc:
            logger.exception("打开工程失败")
            messagebox.showerror("打开工程失败", str(exc), parent=self.root)
            return

        paths = list(data.get("pdf_paths") or [])
        if not paths:
            messagebox.showerror("打开工程失败", "工程里没有记录任何 PDF 文件。", parent=self.root)
            return

        # 工程记录的是绝对路径；文件被移动过就让用户手动定位
        resolved: list[str] = []
        for original in paths:
            if os.path.isfile(original):
                resolved.append(original)
                continue
            if not messagebox.askyesno(
                "找不到文件", f"工程引用的 PDF 找不到：\n{original}\n\n是否手动定位它？", parent=self.root
            ):
                return
            new_path = filedialog.askopenfilename(
                title=f"定位「{os.path.basename(original)}」",
                filetypes=[("PDF 文件", "*.pdf")],
                parent=self.root,
            )
            if not new_path:
                return
            resolved.append(new_path)

        # 关闭旧文档，按工程顺序重新打开
        if self.doc:
            self.doc.close()
        for doc in self.docs:
            doc.close()
        self.docs, self.doc_paths, self.page_map, self.doc_start = [], [], [], []
        self.doc = None
        for p in resolved:
            doc = self._open_document(p)
            if doc is None:
                return
            self.docs.append(doc)
            self.doc_paths.append(p)
        self.rebuild_doc()

        # 还原选区，并把坐标夹到页面范围内（防止工程来自不同尺寸的 PDF）
        selections, workbench_state, dropped = prj.restore(data, self.doc.page_count)
        fixed: list[Selection] = []
        for sel in selections:
            page_rect = self.doc[sel.page].rect
            rect = sel.rect.clamped(page_rect.width, page_rect.height)
            if rect.is_valid():
                fixed.append(Selection(sel.page, rect, sel.edits))
        self.selections = fixed
        self.workbench_state = workbench_state

        view = data.get("view") or {}
        self.cur_file = max(0, min(int(view.get("cur_file", 0)), len(self.docs) - 1))
        self.cur_page = self._clamp_page(int(view.get("cur_page", 0)))
        self.zoom = max(self.ZOOM_MIN, min(self.ZOOM_MAX, float(view.get("zoom", 1.0))))
        self.zoom_label.config(text=f"{round(self.zoom * 100)}%")
        self.selected = None
        self.clear_preview()
        self.project_path = path
        prj.add_recent(path)
        self.refresh_pdf_list()
        self.render_page()

        msg = f"工程已打开：{len(self.docs)} 个 PDF / {len(self.selections)} 个选区"
        if dropped:
            msg += f"（{dropped} 个选区因页码失效被跳过）"
        if workbench_state:
            msg += "｜拼版布局已恢复"
        self.set_status(msg)

    def _refresh_recent_menu(self) -> None:
        menu = self.recent_menu
        menu.delete(0, "end")
        items = prj.load_recent()
        if not items:
            menu.add_command(label="（暂无）", state="disabled")
            return
        for p in items:
            menu.add_command(label=os.path.basename(p), command=lambda pp=p: self.open_project(pp))
        menu.add_separator()
        menu.add_command(label="清空列表", command=self._clear_recent)

    def _clear_recent(self) -> None:
        prj.clear_recent()
        self.set_status("已清空最近工程列表")

    # ── 拼版工作台与导出 ──────────────────────────────────────

    def open_workbench(self) -> None:
        if not self.doc:
            messagebox.showinfo("提示", "请先打开 PDF。", parent=self.root)
            return
        if not self.selections:
            messagebox.showinfo("提示", "请先框选一些区域，再进入拼版工作台。", parent=self.root)
            return
        if self._workbench_open():
            self.workbench.lift()
            return
        try:
            from .workbench import LayoutWorkbench

            self.workbench = LayoutWorkbench(self)
            self.set_status("已打开拼版工作台：拖动选区自由排版，所见即所得")
        except Exception as exc:
            logger.exception("打开拼版工作台失败")
            messagebox.showerror("错误", str(exc), parent=self.root)

    def export_pdf(self) -> None:
        """导出新 PDF：先生成临时预览文件，用户在预览窗口确认后才写入目标路径。"""
        if not self.doc:
            messagebox.showinfo("提示", "请先打开 PDF。", parent=self.root)
            return
        if not self.selections:
            messagebox.showinfo("提示", "还没有框选任何区域。", parent=self.root)
            return
        current = self.doc_paths[self.cur_file] if self.doc_paths else ""
        stem = os.path.splitext(os.path.basename(current))[0] if current else "选区"
        path = filedialog.asksaveasfilename(
            title="保存新 PDF",
            defaultextension=".pdf",
            filetypes=[("PDF 文件", "*.pdf")],
            initialfile=f"{stem}_选区.pdf",
        )
        if not path:
            return

        try:
            self.set_status("正在生成导出预览…")
            self.root.update_idletasks()
            pdf_data, out_pages, nrects = pdfops.compose_pdf_bytes(self.doc, self.selections)
            n_edits = sum(len(sel.edits) for sel in self.selections)

            dialog = PreviewDialog(self.root, pdf_data, nrects, n_edits)
            dialog.transient(self.root)
            dialog.grab_set()
            self.root.wait_window(dialog)
            if not dialog.result:
                self.set_status("已取消导出（未写入任何文件）")
                return

            Path(path).write_bytes(pdf_data)
            message = f"导出完成：{nrects} 个选区（{n_edits} 处改写/擦除）→ {out_pages} 页\n\n{path}"
            if messagebox.askyesno("导出完成", message + "\n\n是否打开所在文件夹？", parent=self.root):
                open_folder(path)
            self.set_status(f"已导出：{os.path.basename(path)}（{out_pages} 页）")
        except Exception as exc:
            logger.exception("导出失败")
            messagebox.showerror("导出失败", str(exc), parent=self.root)
            self.set_status(f"导出失败：{exc}")

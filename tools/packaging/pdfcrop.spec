# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller 打包配置：单文件 + 极限瘦身（被 tools/build_exe.py 调用）。

设计要点：
1. 源码优先取 ``build_exe/src``（Cython 编译后的 ``.pyd``），没有则回退 ``src``；
2. 不收集 ``pymupdf`` 里 49 MB 的版面分析模型与 6.7 MB 的开发头文件；
3. 剔除 PIL 中用不到的编解码插件（保留图片转 PDF 所需的 JPEG/PNG/BMP/TIFF/GIF/WebP）；
4. 剔除 numpy / onnxruntime / pymupdf4llm 等被 pymupdf 声明但运行时用不到的依赖；
5. ``optimize=2`` 去掉断言与 docstring，进一步压缩 PYZ。

环境变量：
    PDFCROP_EXE_NAME   产物名（默认「PDF选区裁剪合并工具」）
    PDFCROP_CONSOLE    置 1 时生成带控制台版本（调试用）
    PDFCROP_ENTRY      自定义入口脚本路径（调试用）
"""

import os
import sys
from pathlib import Path

from PyInstaller.utils.win32.versioninfo import (
    FixedFileInfo,
    StringFileInfo,
    StringStruct,
    StringTable,
    VarFileInfo,
    VarStruct,
    VSVersionInfo,
)

sys.path.insert(0, str(Path(SPECPATH).resolve()))
import pe_clean  # noqa: E402  （同目录的 PE 清理器）

PROJECT = Path(SPECPATH).resolve().parents[1]
STAGED_SRC = PROJECT / "build_exe" / "src"
SRC = STAGED_SRC if (STAGED_SRC / "pdfcrop").is_dir() else PROJECT / "src"

APP_NAME = os.environ.get("PDFCROP_EXE_NAME", "PDF选区裁剪合并工具")
ENTRY = os.environ.get("PDFCROP_ENTRY") or str(PROJECT / "tools" / "launcher.py")
CONSOLE = os.environ.get("PDFCROP_CONSOLE") == "1"
ICON = PROJECT / "src" / "pdfcrop" / "assets" / "app.ico"
# 运行时用 PNG 设置窗口标题栏图标（EXE 的 icon 参数只影响资源管理器里的文件图标）
WINDOW_ICON = PROJECT / "src" / "pdfcrop" / "assets" / "app.png"

# ---------------------------------------------------------------- 依赖裁剪
# 运行时完全用不到：pymupdf 2.x 的强依赖（版面分析/OCR/文档理解），单个就有几十 MB
EXCLUDES = [
    "numpy",
    "onnxruntime",
    "networkx",
    "yaml",
    "tabulate",
    "psutil",
    "pymupdf_layout",
    "pymupdf4llm",
    "pymupdf.layout",
    "pymupdf.mupdf_info",
    "pymupdf.show_features",
    "pymupdf.__main__",
    # 打包/测试/构建期的东西
    "pytest",
    "_pytest",
    "setuptools",
    "pkg_resources",
    "distutils",
    "wheel",
    "pip",
    # 本项目从不联网：SSL 与无关编解码插件都是纯负担；
    # 图片转 PDF 需要 JPEG / PNG / BMP / TIFF / GIF / WebP，这些插件保留
    "ssl",
    "_ssl",
    "_hashlib",  # 只用 random/tempfile 的散列，hashlib 会退回内置实现
    "http",
    "urllib3",
    "PIL.ImageQt",
    "PIL.ImageShow",
    "PIL.ImageGrab",
    "PIL.ImageCms",
    "PIL.ImageFont",
    "PIL.ImageDraw",
    "PIL.AvifImagePlugin",
    "PIL.Jpeg2KImagePlugin",
    "PIL.MpImagePlugin",
    # 标准库里用不到的重家伙
    "unittest",
    "doctest",
    "pydoc",
    "pdb",
    "cProfile",
    "profile",
    "pstats",
    "multiprocessing",
    "asyncio",
    "concurrent",
    "xmlrpc",
    "sqlite3",
    "_sqlite3",
    "bz2",
    "_bz2",
    "lib2to3",
    "test",
    "tkinter.test",
    "idlelib",
    "turtle",
    "turtledemo",
    "curses",
    "ensurepip",
]

# 打成二进制/数据文件后才发现的冗余（按路径前缀过滤）
DROP_PREFIXES = (
    "pymupdf/layout/",          # 版面分析模型 ~49 MB
    "pymupdf/mupdf-devel/",     # C 头文件 ~6.7 MB
    "pymupdf/__pycache__/",
    "pymupdf/py.typed",
    "api-ms-win-",              # Win10 自带 UCRT，这些兼容层用不上
    "PIL/_avif",                # AVIF 编解码 ~7.6 MB
    "PIL/_imagingcms",
    "PIL/_imagingft",
    "PIL/_imagingmath",
    "PIL/_imagingmorph",
    "PIL/ImageQt",
)

# Cython 编译后的 .pyd 里没有可分析的 import 语句，
# 所以第三方依赖必须在这里显式声明，否则会被漏收。
HIDDEN_IMPORTS = [
    "pymupdf",
    "PIL.Image",
    "PIL.ImageTk",
    "PIL._imagingtk",
    "tkinter",
    "tkinter.ttk",
    "tkinter.font",
    "tkinter.filedialog",
    "tkinter.messagebox",
    "tkinter.simpledialog",
    "tkinter.colorchooser",
]


def _pdfcrop_modules() -> list[str]:
    """业务包里的每个模块同样要显式列出（.pyd 对分析器不可见）。"""
    names = ["pdfcrop"]
    for path in (SRC / "pdfcrop").iterdir():
        if path.name == "__init__.py" or path.is_dir():
            continue
        stem = path.name.split(".")[0] if path.suffix == ".pyd" else path.stem
        names.append(f"pdfcrop.{stem}")
    return names


HIDDEN_IMPORTS += _pdfcrop_modules()

a = Analysis(
    [ENTRY],
    pathex=[str(SRC)],
    binaries=[],
    datas=[(str(WINDOW_ICON), "pdfcrop/assets")] if WINDOW_ICON.is_file() else [],
    hiddenimports=HIDDEN_IMPORTS,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=EXCLUDES,
    noarchive=False,
    optimize=2,
)


def _keep(dest: str) -> bool:
    """按路径前缀丢弃 hook 自动收集进来的冗余二进制/数据。"""
    norm = dest.replace("\\", "/")
    return not any(norm == p.rstrip("/") or norm.startswith(p) for p in DROP_PREFIXES)


a.binaries = [item for item in a.binaries if _keep(item[0])]
a.datas = [item for item in a.datas if _keep(item[0])]

# ------------------------------------------------------- VC 运行时白名单
# 依赖分析会顺着 PATH 抓 MSVCP140.dll（可能来自 MiKTeX/Scoop 等第三方目录），
# 统一改从 System32 取，避免把来路不明的运行时打进包里。
# ucrtbase.dll 自 Windows 10 起属于系统组件，不必随包分发。
SYSTEM32 = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32"
RUNTIME_DLLS = ("MSVCP140.dll", "VCRUNTIME140.dll", "VCRUNTIME140_1.dll")
_keep_runtime = {name.lower() for name in (*RUNTIME_DLLS, "ucrtbase.dll")}
a.binaries = [item for item in a.binaries if Path(item[0]).name.lower() not in _keep_runtime]
for _dll in RUNTIME_DLLS:
    if (SYSTEM32 / _dll).is_file():
        a.binaries.append((_dll, str(SYSTEM32 / _dll), "BINARY"))

# --------------------------------------------------- 抹掉调试信息/符号
# 逐个体层清掉 CodeView 调试目录（PDB 路径、构建机目录）、Rich header 与时间戳，
# 这样即便把 exe 解包，也拿不到符号表与构建环境线索。
SANITIZED = PROJECT / "build_exe" / "sanitized"
_PE_SUFFIX = (".pyd", ".dll", ".exe")
_cleaned = 0
_sanitized_toc = []
for _dest, _src, _type in a.binaries:
    if _type == "BINARY" and _src.lower().endswith(_PE_SUFFIX):
        _data = Path(_src).read_bytes()
        _new = pe_clean.strip_pe_debug(_data)
        if _new is not _data:
            _target = SANITIZED / _dest
            _target.parent.mkdir(parents=True, exist_ok=True)
            _target.write_bytes(_new)
            _src = str(_target)
            _cleaned += 1
    _sanitized_toc.append((_dest, _src, _type))
a.binaries = _sanitized_toc
print(f"[pdfcrop] PE 调试信息已清理: {_cleaned} 个二进制")

pyz = PYZ(a.pure)

VERSION = (2, 0, 0, 0)

version_info = VSVersionInfo(
    ffi=FixedFileInfo(
        filevers=VERSION,
        prodvers=VERSION,
        mask=0x3F,
        flags=0x0,
        OS=0x40004,
        fileType=0x1,
        subtype=0x0,
        date=(0, 0),
    ),
    kids=[
        StringFileInfo(
            [
                StringTable(
                    "080404B0",
                    [
                        StringStruct("CompanyName", "张悦"),
                        StringStruct("FileDescription", "PDF 选区裁剪合并工具"),
                        StringStruct("FileVersion", "2.1.0"),
                        StringStruct("InternalName", "pdfcrop"),
                        StringStruct("LegalCopyright", "创意来源：叶腾飞 · Copyright (c) 张悦 · PolyForm Noncommercial 1.0.0"),
                        StringStruct("OriginalFilename", f"{APP_NAME}.exe"),
                        StringStruct("ProductName", "PDF 选区裁剪合并工具"),
                        StringStruct("ProductVersion", "2.1.0"),
                    ],
                )
            ]
        ),
        VarFileInfo([VarStruct("Translation", [0x0804, 1200])]),
    ],
)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name=APP_NAME,
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=os.environ.get("PDFCROP_UPX") == "1",
    upx_exclude=["python3.dll", "vcruntime140.dll", "vcruntime140_1.dll", "msvcp140.dll"],
    runtime_tmpdir=None,
    console=CONSOLE,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=str(ICON) if ICON.is_file() else None,
    version=version_info,
)

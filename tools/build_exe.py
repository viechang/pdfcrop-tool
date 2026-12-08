"""把项目打包成 Windows 单文件 exe（PyInstaller + Cython 为主，Nuitka 为备用后端）。

用法::

    python tools/build_exe.py                       # PyInstaller + Cython + UPX（默认，约 24 MB）
    python tools/build_exe.py --no-upx              # 不压缩：体积略大、启动略快
    python tools/build_exe.py --verify              # 构建后再跑一次控制台自检
    python tools/build_exe.py --backend nuitka      # 备用后端（见下方说明）
    python tools/build_exe.py --clean               # 丢弃 build_exe/ 中间产物

关于 Nuitka（实测结论，2026-12，Nuitka 4.4.1 / Python 3.14 / PyMuPDF 2.2）：
    PyMuPDF 的 ``mupdf.py`` 是 SWIG 生成的 2.7 MB / 6 万行单文件，Nuitka 会为它生成
    210 万行 C 代码，MSVC 14.3 在第二遍编译时报 ``fatal error C1002: 堆空间不足``，
    构建直接失败；且 Nuitka 的 onefile 用 zstd 压缩、没有 UPX 这一层，体积反而更大。
    所以默认仍走 PyInstaller；保留 ``--backend nuitka`` 以便将来该问题被修复后复测。

依赖::

    pip install pyinstaller cython pillow "pymupdf==2.2" --no-deps
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]
PACKAGING = PROJECT / "tools" / "packaging"
SPEC = PACKAGING / "pdfcrop.spec"
SMOKE = PACKAGING / "smoke_entry.py"
LAUNCHER = PROJECT / "tools" / "launcher.py"
ICON = PROJECT / "src" / "pdfcrop" / "assets" / "app.ico"
BUILD = PROJECT / "build_exe"
DIST = PROJECT / "dist"
DEFAULT_NAME = "PDF选区裁剪合并工具"

# pymupdf 2.x 声明了但运行时用不到的重量级依赖，两个后端都要排除
HEAVY_EXCLUDES = [
    "numpy",
    "onnxruntime",
    "networkx",
    "pymupdf_layout",
    "pymupdf4llm",
    "pymupdf.layout",
    "tabulate",
    "yaml",
    "psutil",
    "pytest",
    "setuptools",
    "pkg_resources",
    "wheel",
    "pip",
    "IPython",
    "matplotlib",
]


def _log(msg: str) -> None:
    print(f"[build] {msg}", flush=True)


def _human(size: int) -> str:
    return f"{size / 1024 / 1024:.2f} MB"


def _run(cmd: list[str], env: dict[str, str] | None = None) -> None:
    _log("$ " + " ".join(cmd))
    subprocess.run(cmd, check=True, cwd=PROJECT, env=env)


def _strip_pe(path: Path) -> None:
    sys.path.insert(0, str(PACKAGING))
    from pe_clean import strip_file

    strip_file(path)


def _find_upx(hint: str | None) -> str | None:
    if hint:
        p = Path(hint)
        return str(p / "upx.exe" if p.is_dir() else p) if p.exists() else None
    found = shutil.which("upx")
    if found:
        return found
    for cand in (BUILD / "upx", PROJECT / "tools" / "upx"):
        exe = next(cand.rglob("upx.exe"), None) if cand.is_dir() else None
        if exe:
            return str(exe)
    return None


def _check_env(backend: str) -> None:
    need = [("PIL", "pillow"), ("pymupdf", '"pymupdf==2.2" --no-deps')]
    need.append(("nuitka", "nuitka") if backend == "nuitka" else ("PyInstaller", "pyinstaller"))
    if backend == "pyinstaller":
        need.append(("Cython", "cython"))
    missing = []
    for mod, pkg in need:
        try:
            __import__(mod)
        except ImportError:
            missing.append(pkg)
    if missing:
        _log("缺少依赖: " + ", ".join(missing))
        _log("请先执行: pip install " + " ".join(missing))
        raise SystemExit(1)


def _ascii_scratch() -> Path:
    """Nuitka 的 C 编译链路（MSVC 链接器响应文件）在中文路径下会乱码失败，
    所以源码要复制到纯 ASCII 目录里编译，产物再拷回来。"""
    candidates = [os.environ.get("LOCALAPPDATA"), os.environ.get("TEMP"), r"C:\Users\Public"]
    for base in candidates:
        if not base or not Path(base).is_dir() or not str(base).isascii():
            continue
        scratch = Path(base) / "pdfcrop-build"
        scratch.mkdir(parents=True, exist_ok=True)
        return scratch
    raise SystemExit("找不到可用的 ASCII 构建目录，Nuitka 无法在中文路径下编译")


def _stage_sources(scratch: Path) -> Path:
    stage = scratch / "stage"
    if stage.exists():
        shutil.rmtree(stage)
    (stage / "tools").mkdir(parents=True)
    shutil.copytree(PROJECT / "src", stage / "src", ignore=shutil.ignore_patterns("__pycache__", "*.pyd"))
    copies = (
        (LAUNCHER, stage / "tools" / "launcher.py"),
        (SMOKE, stage / "tools" / "smoke_entry.py"),
        (ICON, stage / "app.ico"),
    )
    for src, dst in copies:
        shutil.copy2(src, dst)
    return stage


def _nuitka_common(icon: Path, console: bool) -> list[str]:
    return [
        "-m",
        "nuitka",
        "--assume-yes-for-downloads",
        "--enable-plugin=tk-inter",
        f"--windows-icon-from-ico={icon}",
        f"--windows-console-mode={'force' if console else 'disable'}",
        "--python-flag=no_site,no_asserts,no_docstrings,no_annotations",
        "--nofollow-import-to=" + ",".join(HEAVY_EXCLUDES),
        # 默认调用的 Depends.exe 按 ANSI 读路径，中文目录会截断；改用内置 PE 解析器
        "--experimental=force-dependencies-pefile",
        "--company-name=张悦",
        "--product-name=PDF 选区裁剪合并工具",
        "--file-version=2.1.0",
        "--product-version=2.1.0",
        "--copyright=创意来源：叶腾飞 · Copyright (c) 张悦 · PolyForm Noncommercial 1.0.0",
    ]


def _build_nuitka(py: str, name: str, console: bool) -> Path:
    stage = _stage_sources(_ascii_scratch())
    env = dict(os.environ)
    env["PYTHONPATH"] = str(stage / "src") + os.pathsep + env.get("PYTHONPATH", "")
    out_dir = stage / "out"
    cmd = [py, *_nuitka_common(stage / "app.ico", console)]
    cmd += [
        "--onefile",
        "--remove-output",
        f"--output-dir={out_dir}",
        f"--output-filename={name}.exe",
        str(stage / "tools" / "launcher.py"),
    ]
    _run(cmd, env=env)
    built = out_dir / f"{name}.exe"
    if not built.is_file():
        raise SystemExit("Nuitka 未生成 exe")
    DIST.mkdir(parents=True, exist_ok=True)
    target = DIST / f"{name}.exe"
    shutil.copy2(built, target)
    return target


def _build_nuitka_smoke(py: str, stage: Path) -> Path:
    """自检版本用 standalone 目录模式，省掉 onefile 压缩的时间。"""
    env = dict(os.environ)
    env["PYTHONPATH"] = str(stage / "src") + os.pathsep + env.get("PYTHONPATH", "")
    out_dir = stage / "out_verify"
    cmd = [py, *_nuitka_common(stage / "app.ico", True)]
    cmd += ["--standalone", "--remove-output", f"--output-dir={out_dir}", str(stage / "tools" / "smoke_entry.py")]
    _run(cmd, env=env)
    exe = out_dir / "smoke_entry.dist" / "smoke_entry.exe"
    if not exe.is_file():
        raise SystemExit("Nuitka 自检版本未生成")
    return exe


def _build_pyinstaller(
    py: str,
    name: str,
    console: bool,
    use_upx: bool,
    upx_dir: str | None,
    entry: Path | None = None,
    out_dir: Path | None = None,
    cythonize: bool = True,
) -> Path:
    if cythonize and not console:
        _run([py, str(PACKAGING / "cython_build.py")])

    env = dict(os.environ)
    env["PDFCROP_EXE_NAME"] = name
    env["PDFCROP_CONSOLE"] = "1" if console else "0"
    if entry is not None:
        env["PDFCROP_ENTRY"] = str(entry)
    env["PDFCROP_UPX"] = "0"
    if use_upx:
        upx = _find_upx(upx_dir)
        if upx:
            env["PDFCROP_UPX"] = "1"
            env["PATH"] = str(Path(upx).parent) + os.pathsep + env.get("PATH", "")
            _log(f"UPX: {upx}")
        else:
            _log("未找到 UPX，跳过压缩（可放到 tools/upx/ 或加入 PATH）")

    target = out_dir or DIST
    target.mkdir(parents=True, exist_ok=True)
    _run(
        [
            py,
            "-m",
            "PyInstaller",
            "--noconfirm",
            "--clean",
            f"--distpath={target}",
            f"--workpath={BUILD / 'work'}",
            str(SPEC),
        ],
        env=env,
    )
    exe = target / f"{name}.exe"
    if not exe.is_file():
        raise SystemExit("PyInstaller 未生成 exe")
    return exe


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="打包为 Windows 单文件 exe")
    ap.add_argument("--backend", choices=("pyinstaller", "nuitka"), default="pyinstaller")
    ap.add_argument("--name", default=DEFAULT_NAME, help="产物文件名（不含 .exe）")
    ap.add_argument("--no-upx", action="store_true", help="PyInstaller 后端不使用 UPX")
    ap.add_argument("--upx-dir", default=None, help="upx.exe 所在目录")
    ap.add_argument("--console", action="store_true", help="生成带控制台的版本（调试）")
    ap.add_argument("--verify", action="store_true", help="构建后运行控制台自检版本")
    ap.add_argument("--clean", action="store_true", help="清理 build_exe 中间产物")
    args = ap.parse_args(argv)

    _check_env(args.backend)
    if args.clean and BUILD.exists():
        _log("清理 build_exe/")
        shutil.rmtree(BUILD, ignore_errors=True)

    py = sys.executable
    started = time.time()
    DIST.mkdir(exist_ok=True)

    if args.backend == "nuitka":
        exe = _build_nuitka(py, args.name, args.console)
    else:
        exe = _build_pyinstaller(py, args.name, args.console, not args.no_upx, args.upx_dir)

    _strip_pe(exe)
    _log(f"完成: {exe}  ({_human(exe.stat().st_size)})  用时 {time.time() - started:.0f}s")

    if args.verify:
        if args.backend == "nuitka":
            smoke = _build_nuitka_smoke(py, _ascii_scratch() / "stage")
        else:
            smoke = _build_pyinstaller(
                py,
                "pdfcrop_verify",
                True,
                False,
                None,
                entry=SMOKE,
                out_dir=BUILD / "dist_verify",
                cythonize=False,
            )
        _log(f"运行自检: {smoke}")
        _run([str(smoke)])

    return 0


if __name__ == "__main__":
    raise SystemExit(main())

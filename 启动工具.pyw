"""Windows 双击启动入口。

双击本文件即可运行主程序（由 pythonw 解释，不弹控制台）。
优先使用项目自带的 .venv（需 Python 3.14）；找不到时回退到当前 Python。
"""

from __future__ import annotations

import ctypes
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
VENV_PYTHONW = ROOT / ".venv" / "Scripts" / "pythonw.exe"


def _show_error(message: str) -> None:
    """不依赖项目依赖也能弹出的错误提示。"""
    try:
        import tkinter as tk
        from tkinter import messagebox

        root = tk.Tk()
        root.withdraw()
        messagebox.showerror("PDF 选区裁剪合并工具", message)
        root.destroy()
    except Exception:
        ctypes.windll.user32.MessageBoxW(None, message, "PDF 选区裁剪合并工具", 0x10)  # type: ignore[attr-defined]


def _relaunch_with_venv() -> None:
    """如果项目里有虚拟环境且当前解释器不是它，就用它重新启动自己。"""
    if not VENV_PYTHONW.is_file():
        return
    try:
        if Path(sys.executable).resolve() == VENV_PYTHONW.resolve():
            return
        subprocess.Popen([str(VENV_PYTHONW), str(Path(__file__).resolve())], cwd=str(ROOT))
    except OSError as exc:
        _show_error(f"无法通过项目虚拟环境启动：{exc}")
    raise SystemExit(0)


def main() -> None:
    _relaunch_with_venv()

    if sys.version_info < (3, 14):
        _show_error(
            f"需要 Python 3.14，当前为 {sys.version.split()[0]}。\n\n"
            "请安装 Python 3.14，然后在项目目录执行：\n"
            "python -m venv .venv\n"
            r".venv\Scripts\pip install -e ."
        )
        return

    sys.path.insert(0, str(ROOT / "src"))
    try:
        from pdfcrop.__main__ import main as app_main
    except Exception as exc:
        _show_error(
            f"启动失败：{exc}\n\n"
            "请先在项目目录安装依赖：\n"
            r".venv\Scripts\pip install -e ."
        )
        return
    app_main()


if __name__ == "__main__":
    main()

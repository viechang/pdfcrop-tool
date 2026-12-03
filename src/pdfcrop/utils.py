"""与平台相关的零碎工具。"""

from __future__ import annotations

import os
import subprocess
import sys


def open_folder(path: str | os.PathLike[str]) -> None:
    """在系统文件管理器中打开 path 所在的文件夹。"""
    folder = os.path.dirname(os.path.abspath(path))
    if sys.platform == "win32":
        os.startfile(folder)  # type: ignore[attr-defined]
    elif sys.platform == "darwin":
        subprocess.Popen(["open", folder])
    else:
        subprocess.Popen(["xdg-open", folder])

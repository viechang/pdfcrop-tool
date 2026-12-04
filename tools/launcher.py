"""打包 / 无安装运行入口：把 src 加入路径后调用 pdfcrop 主程序。

打包统一走 ``tools/build_exe.py``（默认 Nuitka，可切 PyInstaller + Cython）::

    python tools/build_exe.py
"""

from __future__ import annotations

import sys
from pathlib import Path

if not getattr(sys, "frozen", False):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from pdfcrop.__main__ import main

if __name__ == "__main__":
    main()

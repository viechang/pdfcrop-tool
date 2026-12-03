"""打包 / 无安装运行入口：把 src 加入路径后调用 pdfcrop 主程序。

PyInstaller 打包示例（Windows）：
    .venv\\Scripts\\pyinstaller --noconfirm --clean --onefile --windowed ^
        --name "PDF选区裁剪合并工具" --paths src --collect-all pymupdf tools/launcher.py
"""

from __future__ import annotations

import sys
from pathlib import Path

if not getattr(sys, "frozen", False):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from pdfcrop.__main__ import main

if __name__ == "__main__":
    main()

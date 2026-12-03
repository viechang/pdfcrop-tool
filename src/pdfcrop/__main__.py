"""``python -m pdfcrop`` 入口。"""

from __future__ import annotations

import sys

from . import __version__


def main() -> None:
    if "--version" in sys.argv:
        print(f"PDF 选区裁剪合并工具 {__version__}")
        return

    import tkinter as tk

    from .app import App
    from .log import install_excepthook, install_tk_exception_handler

    install_excepthook()
    root = tk.Tk()
    install_tk_exception_handler(root)
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()

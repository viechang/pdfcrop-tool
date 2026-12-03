"""日志与全局异常兜底：把详细堆栈写进临时目录的日志文件。"""

from __future__ import annotations

import logging
import sys
import tempfile
import traceback
from pathlib import Path

LOG_PATH = Path(tempfile.gettempdir()) / "PDFCropTool.log"

logger = logging.getLogger("pdfcrop")


def configure_logging() -> None:
    if logger.handlers:
        return
    logger.setLevel(logging.INFO)
    try:
        handler = logging.FileHandler(LOG_PATH, encoding="utf-8")
        handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
        logger.addHandler(handler)
    except OSError:
        logger.addHandler(logging.NullHandler())


def _format_exception(exc_type, exc, tb) -> str:
    return "".join(traceback.format_exception(exc_type, exc, tb))


def install_excepthook() -> None:
    """非 GUI 线程/启动阶段的未捕获异常：写日志并弹窗。"""
    configure_logging()

    def hook(exc_type, exc, tb):
        text = _format_exception(exc_type, exc, tb)
        logger.error("%s", text)
        try:
            from tkinter import messagebox

            messagebox.showerror("程序异常", text[-1500:])
        except Exception:
            sys.__excepthook__(exc_type, exc, tb)

    sys.excepthook = hook


def install_tk_exception_handler(root) -> None:
    """Tk 回调里的未捕获异常默认只打印到 stderr；这里改为写日志并弹窗。"""
    configure_logging()

    def report(exc_type, exc, tb):
        text = _format_exception(exc_type, exc, tb)
        logger.error("%s", text)
        try:
            from tkinter import messagebox

            messagebox.showerror("程序异常", text[-1500:], parent=root)
        except Exception:
            sys.__excepthook__(exc_type, exc, tb)

    root.report_callback_exception = report

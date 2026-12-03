"""GUI 冒烟测试：主窗口能构建、示例能载入、工作台能打开并保存布局。

没有图形环境（如 CI 的 headless 环境）时自动跳过。
"""

from __future__ import annotations

import tkinter as tk

import pytest

from pdfcrop.models import Card, Rect, Selection


def _make_root() -> tk.Tk:
    try:
        root = tk.Tk()
    except tk.TclError:
        pytest.skip("没有可用的图形环境")
    root.withdraw()
    return root


def test_app_builds_and_workbench_roundtrip():
    from pdfcrop.app import App

    root = _make_root()
    try:
        app = App(root)
        app.load_sample()
        assert len(app.docs) == 1
        assert app.doc is not None and app.doc.page_count == 2

        app.selections.append(Selection(0, Rect(50, 100, 300, 200)))
        app.selected = 0
        app.refresh_list()
        app.render_page()
        root.update_idletasks()

        app.open_workbench()
        workbench = app.workbench
        assert workbench is not None and workbench.winfo_exists()

        workbench.pages[0].append(Card(0, 20, 20, 200, 100))
        workbench.redraw()
        root.update_idletasks()

        state = app.workbench_state
        assert state is not None
        assert state.pages[0][0].to_dict() == {"item": 0, "x": 20.0, "y": 20.0, "w": 200.0, "h": 100.0}

        workbench.close()
        root.update_idletasks()
        assert not app._workbench_open()
    finally:
        root.destroy()

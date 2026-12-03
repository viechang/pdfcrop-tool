"""工程文件测试：序列化往返、兼容旧格式、异常数据容错、最近列表。"""

from __future__ import annotations

import json

import pytest

from pdfcrop import project as prj
from pdfcrop.models import Card, Rect, Selection, TextEdit, WorkbenchState


def _sample_state():
    selections = [
        Selection(0, Rect(80, 100, 500, 200), [TextEdit(Rect(18, 40, 180, 66), "第1题", 14)]),
        Selection(1, Rect(80, 100, 500, 200)),
    ]
    workbench = WorkbenchState(pages=[[Card(0, 30.0, 40.0, 250.0, 50.0)]], base_path="base.pdf")
    return selections, workbench


def test_build_save_load_restore_roundtrip(tmp_path):
    selections, workbench = _sample_state()
    data = prj.build_project(
        ["a.pdf", "b.pdf"],
        selections,
        workbench,
        view={"cur_file": 1, "cur_page": 1, "zoom": 1.5},
    )
    path = tmp_path / "demo.pdfcrop"
    prj.save_project(path, data)
    loaded = prj.load_project(path)

    assert loaded["format"] == prj.FORMAT
    restored, state, dropped = prj.restore(loaded, 3)
    assert dropped == 0
    assert len(restored) == 2
    assert restored[0].edits[0].text == "第1题"
    assert restored[0].edits[0].font_size == 14
    assert state is not None
    assert state.pages[0][0].to_dict() == {"item": 0, "x": 30.0, "y": 40.0, "w": 250.0, "h": 50.0}
    assert state.base_path == "base.pdf"


def test_load_rejects_foreign_file(tmp_path):
    path = tmp_path / "bad.pdfcrop"
    path.write_text(json.dumps({"format": "Other"}), encoding="utf-8")
    with pytest.raises(ValueError):
        prj.load_project(path)


def test_load_rejects_newer_version(tmp_path):
    data = {"format": prj.FORMAT, "version": prj.VERSION + 1}
    path = tmp_path / "newer.pdfcrop"
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ValueError):
        prj.load_project(path)


def test_restore_drops_out_of_range_selections():
    data = {
        "items": [
            [99, [0, 0, 10, 10], []],  # 页码越界
            [0, [0, 0, 0, 0], []],  # 尺寸非法
            [0, [0, 0, 10, 10], []],
        ]
    }
    selections, state, dropped = prj.restore(data, 3)
    assert len(selections) == 1
    assert dropped == 2
    assert state is None


def test_restore_skips_malformed_edits_but_keeps_selection():
    data = {"items": [[0, [0, 0, 10, 10], [[1, 2, 3], [0, 0, 5, 5, "ok", 9]]]]}
    selections, _state, dropped = prj.restore(data, 3)
    assert dropped == 0
    assert len(selections) == 1
    assert [e.text for e in selections[0].edits] == ["ok"]


def test_restore_filters_cards_of_missing_items_and_extra_keys():
    data = {
        "items": [[0, [0, 0, 10, 10], []]],
        "workbench": {
            "pages": [
                [
                    {"item": 0, "x": 1, "y": 2, "w": 3, "h": 4, "_photo": "不可序列化对象"},
                    {"item": 7, "x": 0, "y": 0, "w": 1, "h": 1},
                    {"item": 0, "x": "bad"},
                ]
            ],
            "base_path": "",
        },
    }
    _selections, state, _dropped = prj.restore(data, 3)
    assert state is not None
    assert len(state.pages[0]) == 1
    assert state.pages[0][0].to_dict() == {"item": 0, "x": 1.0, "y": 2.0, "w": 3.0, "h": 4.0}


def test_restore_accepts_legacy_project_without_workbench():
    data = {"format": prj.FORMAT, "version": 1, "items": [[0, [0, 0, 100, 100], []]], "workbench": None}
    selections, state, dropped = prj.restore(data, 1)
    assert len(selections) == 1 and dropped == 0 and state is None


def test_recent_list_roundtrip(tmp_path, monkeypatch):
    monkeypatch.setattr(prj, "RECENT_FILE", tmp_path / "recent.json")
    first = tmp_path / "first.pdfcrop"
    second = tmp_path / "second.pdfcrop"
    first.write_text("{}", encoding="utf-8")
    second.write_text("{}", encoding="utf-8")

    prj.add_recent(first)
    prj.add_recent(second)
    prj.add_recent(first)  # 重复添加会去重并置顶

    recent = prj.load_recent()
    assert recent == [str(first), str(second)]

    prj.clear_recent()
    assert prj.load_recent() == []

"""拼版工作台缩放逻辑测试（纯函数，不启动 GUI）。"""

from __future__ import annotations

import pytest

from pdfcrop.workbench import resize_ratio


def test_zero_drag_keeps_size_for_wide_card():
    # 回归：旧公式对 501×135 的卡片在按下瞬间返回 135/501，导致瞬间缩小
    assert resize_ratio(501, 135, 0, 0) == 1.0


def test_zero_drag_keeps_size_for_tall_card():
    assert resize_ratio(135, 501, 0, 0) == 1.0


def test_horizontal_dominates():
    assert resize_ratio(500, 100, 100, 5) == pytest.approx(1.2)


def test_vertical_dominates():
    assert resize_ratio(500, 100, 5, 50) == pytest.approx(1.5)


def test_shrink_follows_dominant_axis():
    assert resize_ratio(500, 100, -250, -2) == pytest.approx(0.5)


def test_never_below_minimum():
    assert resize_ratio(500, 100, -600, 0) == pytest.approx(0.05)


def test_degenerate_size_is_safe():
    assert resize_ratio(0, 0, 10, 10) == 1.0

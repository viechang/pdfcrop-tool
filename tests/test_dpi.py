"""窗口位置记忆的纯函数测试（不启动 GUI）。"""

from __future__ import annotations

from pdfcrop.dpi import clamp_into_bounds, is_visible_on_bounds

BOUNDS = (0, 0, 1920, 1080)


def test_clamp_keeps_window_inside():
    assert clamp_into_bounds(100, 80, 400, 300, BOUNDS) == (100, 80)


def test_clamp_pulls_back_from_right_edge():
    assert clamp_into_bounds(1800, 900, 400, 300, BOUNDS) == (1520, 780)


def test_clamp_handles_negative_offsets_multimonitor():
    bounds = (-1920, 0, 1920 + 1920, 1080)
    assert clamp_into_bounds(-2500, -100, 400, 300, bounds) == (-1920, 0)


def test_clamp_area_smaller_than_window_sticks_top_left():
    assert clamp_into_bounds(500, 500, 3000, 2000, BOUNDS) == (0, 0)


def test_saved_position_accepted_when_visible():
    assert is_visible_on_bounds(200, 150, 940, 640, BOUNDS)


def test_offscreen_position_rejected():
    assert not is_visible_on_bounds(5000, 3000, 940, 640, BOUNDS)


def test_barely_peeking_window_rejected():
    assert not is_visible_on_bounds(1900, 200, 940, 640, BOUNDS)


def test_position_on_secondary_monitor_accepted():
    bounds = (-1920, 0, 1920 + 1920, 1080)
    assert is_visible_on_bounds(-1500, 200, 940, 640, bounds)

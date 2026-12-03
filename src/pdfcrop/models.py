"""核心数据模型：选区、文字修改、拼版卡片与工作台状态。

本模块不依赖 tkinter 与 PyMuPDF，可独立做单元测试；
工程文件（.pdfcrop）的序列化/反序列化也基于这些模型。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum


class EditMode(StrEnum):
    """选区预览图上的拖拽模式。"""

    REPLACE = "replace"  # 框住原文字 → 擦除后写入新文字
    ERASE = "erase"  # 框住内容 → 白底擦除，不写字


@dataclass(frozen=True, slots=True)
class Rect:
    """PDF 点坐标矩形（单位 pt，原点在页面左上角）。"""

    x0: float
    y0: float
    x1: float
    y1: float

    @classmethod
    def from_points(cls, ax: float, ay: float, bx: float, by: float) -> Rect:
        """由任意两个对角点构造，自动纠正方向。"""
        return cls(min(ax, bx), min(ay, by), max(ax, bx), max(ay, by))

    @property
    def width(self) -> float:
        return self.x1 - self.x0

    @property
    def height(self) -> float:
        return self.y1 - self.y0

    def is_valid(self, min_size: float = 0.0) -> bool:
        return self.width > min_size and self.height > min_size

    def clamped(self, width: float, height: float) -> Rect:
        """把矩形夹到页面范围 [0, width] × [0, height] 内。"""
        return Rect(
            max(0.0, min(self.x0, width)),
            max(0.0, min(self.y0, height)),
            max(0.0, min(self.x1, width)),
            max(0.0, min(self.y1, height)),
        )

    def to_list(self) -> list[float]:
        return [self.x0, self.y0, self.x1, self.y1]


@dataclass(slots=True)
class TextEdit:
    """选区内的文字修改；text 为空表示只擦除、不写字。"""

    rect: Rect
    text: str = ""
    font_size: float = 0.0

    @property
    def is_erase(self) -> bool:
        return not self.text

    @classmethod
    def from_sequence(cls, values) -> TextEdit:
        """从工程文件里的 [x0, y0, x1, y1, 文字, 字号] 还原。"""
        return cls(
            rect=Rect(float(values[0]), float(values[1]), float(values[2]), float(values[3])),
            text="" if values[4] is None else str(values[4]),
            font_size=float(values[5]),
        )

    def to_list(self) -> list:
        return [*self.rect.to_list(), self.text, self.font_size]


@dataclass(slots=True)
class Selection:
    """一个框选区域；列表顺序即拼版导出顺序。"""

    page: int
    rect: Rect
    edits: list[TextEdit] = field(default_factory=list)

    @property
    def replace_count(self) -> int:
        return sum(1 for e in self.edits if not e.is_erase)

    @property
    def erase_count(self) -> int:
        return sum(1 for e in self.edits if e.is_erase)


@dataclass(slots=True)
class Card:
    """拼版画布上的一张选区卡片（坐标单位 pt，相对当前页左上角）。"""

    item: int
    x: float
    y: float
    w: float
    h: float

    @property
    def right(self) -> float:
        return self.x + self.w

    @property
    def bottom(self) -> float:
        return self.y + self.h

    def to_dict(self) -> dict:
        return {"item": int(self.item), "x": float(self.x), "y": float(self.y), "w": float(self.w), "h": float(self.h)}

    @classmethod
    def from_dict(cls, data: dict) -> Card:
        return cls(int(data["item"]), float(data["x"]), float(data["y"]), float(data["w"]), float(data["h"]))


@dataclass(slots=True)
class WorkbenchState:
    """拼版工作台布局快照，随工程一起保存。"""

    pages: list[list[Card]] = field(default_factory=lambda: [[]])
    base_path: str = ""

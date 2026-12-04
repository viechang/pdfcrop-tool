"""生成应用图标（PNG 预览 + 多尺寸 .ico）。

设计语言：近黑墨色圆角方块（画布）+ 一叠米白纸页（多 PDF 合并）+ 朱橙色框选与四角控制点
（选区裁剪）。全部为几何图形与单一光源，缩到 16 px 时仍能读出「深底 / 纸 / 橙色选区」三层。

用法::

    python tools/make_icon.py            # 写出 src/pdfcrop/assets/app.ico 与 app.png
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

PROJECT = Path(__file__).resolve().parents[1]
OUT_DIR = PROJECT / "src" / "pdfcrop" / "assets"

SCALE = 4  # 超采样倍数，先大后缩，边缘更干净
SIZE = 1024
W = SIZE * SCALE

INK_TOP = (36, 46, 63)
INK_BOTTOM = (12, 17, 27)
PAPER = (252, 251, 248)
PAPER_EDGE = (232, 228, 219)
FOLD = (223, 217, 205)
RULE = (223, 219, 210)
ACCENT = (255, 90, 43)
ICO_SIZES = [(256, 256), (128, 128), (64, 64), (48, 48), (40, 40), (32, 32), (24, 24), (20, 20), (16, 16)]


def _s(*v: float) -> tuple[int, ...]:
    return tuple(round(x * SCALE) for x in v)


def _gradient(size: int, top: tuple[int, int, int], bottom: tuple[int, int, int]) -> Image.Image:
    column = Image.new("RGB", (1, size))
    px = column.load()
    for y in range(size):
        t = y / max(1, size - 1)
        px[0, y] = tuple(round(top[i] + (bottom[i] - top[i]) * t) for i in range(3))  # type: ignore[assignment]
    return column.resize((size, size), Image.Resampling.BILINEAR)


def _soft_shadow(layer: Image.Image, box: tuple[int, ...], radius: int, blur: int, alpha: int) -> None:
    shadow = Image.new("RGBA", layer.size, (0, 0, 0, 0))
    ImageDraw.Draw(shadow).rounded_rectangle(box, radius=radius, fill=(0, 0, 0, alpha))
    layer.alpha_composite(shadow.filter(ImageFilter.GaussianBlur(blur)))


def build() -> Image.Image:
    canvas = Image.new("RGBA", (W, W), (0, 0, 0, 0))

    # 1) 圆角方块：竖向渐变 + 顶部内侧一像素高光
    mask = Image.new("L", (W, W), 0)
    ImageDraw.Draw(mask).rounded_rectangle(_s(56, 56, 968, 968), radius=round(214 * SCALE), fill=255)
    tile = _gradient(W, INK_TOP, INK_BOTTOM).convert("RGBA")
    canvas.paste(tile, (0, 0), mask)
    d = ImageDraw.Draw(canvas)
    d.rounded_rectangle(
        _s(56, 56, 968, 968), radius=round(214 * SCALE), outline=(255, 255, 255, 30), width=round(3 * SCALE)
    )

    # 2) 后一页：向右上错位，压暗一点，形成"多份文件"的层次
    _soft_shadow(canvas, _s(316, 203, 762, 785), radius=round(30 * SCALE), blur=26 * SCALE // 2, alpha=110)
    back = Image.new("RGBA", (W, W), (0, 0, 0, 0))
    ImageDraw.Draw(back).rounded_rectangle(_s(316, 203, 762, 785), radius=round(30 * SCALE), fill=(*PAPER_EDGE, 240))
    canvas.alpha_composite(back)

    # 3) 前一页：米白纸 + 极淡描边
    px0, py0, px1, py1 = 240, 251, 716, 823
    _soft_shadow(canvas, _s(px0, py0 + 12, px1, py1 + 12), radius=round(34 * SCALE), blur=22 * SCALE // 2, alpha=100)
    d = ImageDraw.Draw(canvas)
    d.rounded_rectangle(_s(px0, py0, px1, py1), radius=round(34 * SCALE), fill=(*PAPER, 255))
    d.rounded_rectangle(_s(px0, py0, px1, py1), radius=round(34 * SCALE), outline=(0, 0, 0, 16), width=round(2 * SCALE))

    # 4) 正文行（长度递减）
    for i, (x_end, alpha) in enumerate(((596, 235), (566, 235), (498, 200))):
        y = py0 + 62 + i * 48
        d.rounded_rectangle(_s(px0 + 54, y, x_end, y + 19), radius=round(9 * SCALE), fill=(*RULE, alpha))

    # 5) 框选区域：朱橙描边 + 半透明填充 + 四角控制点
    fx0, fy0, fx1, fy1 = 312, 497, 660, 757
    d.rounded_rectangle(_s(fx0, fy0, fx1, fy1), radius=round(14 * SCALE), fill=(*ACCENT, 26))
    d.rounded_rectangle(
        _s(fx0, fy0, fx1, fy1), radius=round(14 * SCALE), outline=(*ACCENT, 255), width=round(15 * SCALE)
    )
    handle = 22
    for cx, cy in ((fx0, fy0), (fx1, fy0), (fx0, fy1), (fx1, fy1)):
        d.rounded_rectangle(
            _s(cx - handle, cy - handle, cx + handle, cy + handle), radius=round(9 * SCALE), fill=(*ACCENT, 255)
        )

    return canvas.resize((SIZE, SIZE), Image.Resampling.LANCZOS)


def main() -> int:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    icon = build()
    png_path = OUT_DIR / "app.png"
    icon.save(png_path)
    ico_path = OUT_DIR / "app.ico"
    icon.save(ico_path, format="ICO", sizes=ICO_SIZES)
    print(f"{png_path}  {png_path.stat().st_size / 1024:.1f} KB")
    print(f"{ico_path}  {ico_path.stat().st_size / 1024:.1f} KB")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

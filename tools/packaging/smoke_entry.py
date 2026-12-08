"""打包产物的功能自检入口（仅供 ``build_exe.py --verify`` 使用，不进最终 exe）。

在打包后的运行环境里跑一遍：PyMuPDF 渲染/裁剪/拼版、工程文件往返、Tk 与完整主窗口，
任何一处缺失的依赖（被裁掉的模块、漏收的二进制）都会在这里直接炸出来。
"""

from __future__ import annotations

import sys
import tempfile
import traceback
from pathlib import Path


def check() -> int:
    out: list[str] = []

    import pymupdf
    from PIL import Image

    from pdfcrop import __version__, pdfops, project
    from pdfcrop.models import Card, Rect, Selection, TextEdit, WorkbenchState

    out.append(f"pymupdf {pymupdf.__version__}")
    out.append(f"PIL {Image.__version__}")
    out.append(f"pdfcrop {__version__}")

    tmp = Path(tempfile.mkdtemp(prefix="pdfcrop_smoke_"))
    sample = pdfops.create_sample_pdf(tmp / "sample.pdf")
    doc = pymupdf.open(sample)
    out.append(f"sample pages={doc.page_count}")

    img = pdfops.render_page_image(doc, 0, zoom=1.0)
    out.append(f"render {img.size} {img.mode}")

    sels = [
        Selection(0, Rect(40, 40, 400, 200), [TextEdit(Rect(60, 60, 160, 80), "测试", 12.0)]),
        Selection(0, Rect(40, 220, 400, 380)),
    ]
    out.append(f"selection render {pdfops.render_selection_image(doc, sels[0], zoom=1.0).size}")

    data, pages, total = pdfops.compose_pdf_bytes(doc, sels)
    assert data.startswith(b"%PDF"), "compose 输出不是 PDF"
    out.append(f"compose bytes={len(data)} pages={pages} total={total}")
    out.append(f"compose file pages={pdfops.compose_pdf(doc, sels, tmp / 'out.pdf')[0]}")

    layout = [[Card(0, 40, 40, 300, 120), Card(1, 40, 180, 300, 120)]]
    out.append(f"layout pages={pdfops.export_layout(doc, sels, layout, tmp / 'layout.pdf')}")

    # 图片转 PDF：用真实 JPEG / PNG 走一遍解码 → 排版 → 写入，
    # 验证打包时保留的 PIL 编解码插件确实可用
    from pdfcrop.imgpdf import build_images_pdf

    jpeg = tmp / "smoke.jpg"
    Image.new("RGB", (320, 240), (40, 90, 160)).save(jpeg)
    png = tmp / "smoke.png"
    Image.new("RGBA", (240, 320), (200, 40, 40, 128)).save(png)
    out.append(f"imgpdf pages={build_images_pdf([jpeg, png], tmp / 'images.pdf')}")

    proj = project.build_project([str(sample)], sels, WorkbenchState(), {})
    restored = project.restore(project.load_project(project.save_project(tmp / "demo.pdfcrop", proj)), doc.page_count)
    out.append(f"project roundtrip sels={len(restored[0])} workbench={restored[1] is not None}")
    doc.close()

    # 真正拉起 Tk 与主窗口，验证 tcl/tk 数据、字体、ttk 样式与 PIL.ImageTk
    import tkinter as tk

    root = tk.Tk()
    root.withdraw()
    from pdfcrop.app import App

    app = App(root)
    root.update_idletasks()
    root.update()
    out.append(f"tk {root.tk.call('info', 'patchlevel')} app={type(app).__name__}")
    root.destroy()

    print("\n".join(out))
    print("SMOKE-OK")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(check())
    except Exception:
        traceback.print_exc()
        print("SMOKE-FAIL")
        sys.exit(1)

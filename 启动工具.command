#!/bin/bash
# macOS 双击启动入口（在 Finder 中双击即可；首次使用可能需要在
# 「系统设置 → 隐私与安全性」里允许运行）。

cd "$(dirname "$0")" || exit 1

if [ -x ".venv/bin/python3" ]; then
    PY=".venv/bin/python3"
else
    PY="$(command -v python3)"
fi

if [ -z "$PY" ]; then
    osascript -e 'display alert "缺少 Python 3.14" message "请先从 python.org 安装 Python 3.14，然后在终端执行：\npython3 -m venv .venv\n.venv/bin/pip install -e ."'
    exit 1
fi

export PYTHONPATH="$PWD/src${PYTHONPATH:+:$PYTHONPATH}"

if ! "$PY" -c "import pymupdf, PIL" >/dev/null 2>&1; then
    osascript -e 'display alert "依赖未安装" message "请在终端执行：\n.venv/bin/pip install -e .\n（未使用虚拟环境时改为：pip3 install pymupdf pillow）"'
    exit 1
fi

exec "$PY" -m pdfcrop

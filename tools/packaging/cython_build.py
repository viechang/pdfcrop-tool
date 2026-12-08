"""用 Cython 把 ``src/pdfcrop`` 的业务模块编译成扩展模块（``.pyd``）。

产物输出到 ``build_exe/src/pdfcrop``：只有 ``__init__.py`` 保留源码，
其余模块全部变成 ``<name>.cp314-win_amd64.pyd``，由 PyInstaller 直接打包。

单独运行（调试用）::

    python tools/packaging/cython_build.py
"""

from __future__ import annotations

import ast
import os
import re
import shutil
import sys
from pathlib import Path

from Cython.Build import cythonize
from Cython.Compiler import Options as CythonOptions
from setuptools import Distribution, Extension
from setuptools.command.build_ext import build_ext

PROJECT = Path(__file__).resolve().parents[2]
SRC_PKG = PROJECT / "src" / "pdfcrop"
STAGE = PROJECT / "build_exe" / "src"
WORK = PROJECT / "build_exe" / "cython"

# 只编译业务模块；__init__.py 保留源码（包导入与 __version__ 需要）
MODULES = (
    "__main__",
    "app",
    "dpi",
    "imgpdf",
    "log",
    "models",
    "pdfops",
    "project",
    "theme",
    "utils",
    "widgets",
    "workbench",
)

# 目标是「体积最小 + 行为不变」：关掉所有只为调试/内省服务的生成物
DIRECTIVES: dict[str, object] = {
    "language_level": "3",
    "binding": False,  # 不做 Python 层属性绑定，省不少胶水代码
    "embedsignature": False,  # 不嵌入函数签名 docstring
    "annotation_typing": False,  # 注解不当类型用（项目里注解只给 type checker 看）
    "c_api_binop_methods": True,
    "optimize.use_switch": True,
    "optimize.unpack_method_calls": True,
}

# 不保留任何 docstring：二进制里少一堆中文文案，也少点逆向线索
CythonOptions.docstrings = False


_PEP758 = re.compile(
    r"^(?P<head>[ \t]*except\*?[ \t]+)"
    r"(?P<names>[A-Za-z_][\w.]*(?:[ \t]*,[ \t]*[A-Za-z_][\w.]*)+)"
    r"(?P<tail>[ \t]*(?:as[ \t]+\w+)?[ \t]*:)",
    re.MULTILINE,
)


def _normalize_except(source: str) -> str:
    """把 PEP 758 的 ``except A, B:`` 改写成 ``except (A, B):``。

    Cython 3.3 尚未支持 3.14 的无括号多异常语法；改写后用 AST 比对保证语义完全一致。
    """
    rewritten = _PEP758.sub(r"\g<head>(\g<names>)\g<tail>", source)
    if rewritten != source and ast.dump(ast.parse(rewritten)) != ast.dump(ast.parse(source)):
        raise RuntimeError("except 子句改写改变了语义，已中止")
    return rewritten


def compile_package() -> Path:
    out_pkg = STAGE / "pdfcrop"
    if STAGE.exists():
        shutil.rmtree(STAGE)
    out_pkg.mkdir(parents=True)
    shutil.copy2(SRC_PKG / "__init__.py", out_pkg / "__init__.py")

    for name in MODULES:
        text = (SRC_PKG / f"{name}.py").read_text(encoding="utf-8")
        (out_pkg / f"{name}.py").write_text(_normalize_except(text), encoding="utf-8")

    extensions = [Extension(f"pdfcrop.{name}", [str(out_pkg / f"{name}.py")]) for name in MODULES]
    extensions = cythonize(
        extensions,
        compiler_directives=DIRECTIVES,
        build_dir=str(WORK / "c"),
        nthreads=os.cpu_count() or 1,
        quiet=True,
    )

    dist = Distribution({"ext_modules": extensions})
    cmd = build_ext(dist)
    cmd.build_lib = str(STAGE)
    cmd.build_temp = str(WORK / "temp")
    cmd.inplace = False
    cmd.ensure_finalized()
    cmd.run()

    # 编译完成后删掉中间 .py，只留 .pyd（PyInstaller 便只会看到扩展模块）
    for name in MODULES:
        (out_pkg / f"{name}.py").unlink()
    return out_pkg


def main() -> int:
    pkg = compile_package()
    built = sorted(p.name for p in pkg.iterdir())
    total = sum(p.stat().st_size for p in pkg.iterdir())
    print(f"输出目录: {pkg}")
    print(f"文件({len(built)}): {', '.join(built)}")
    print(f"合计: {total / 1024 / 1024:.2f} MB")
    return 0


if __name__ == "__main__":
    sys.exit(main())

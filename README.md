# PDF 选区裁剪合并工具

在 PDF 页面上框选题目区域，按列表顺序拼成一页页新试卷；支持选区内**改写文字 /
擦除内容**、**所见即所得拼版工作台**、底稿叠加与工程文件保存。

- 作者：张悦（viechang@foxmail.com）
- 版本：2.0.0（Python 3.14 重构版）
- 依赖：Python ≥ 3.14、PyMuPDF ≥ 2.2、Pillow ≥ 13.0、tkinter（Python 自带）

## 快速开始

### Windows：双击启动

双击仓库根目录的 **`启动工具.pyw`** 即可（无控制台窗口）。
若 `.pyw` 文件关联异常，可使用 **`启动工具.ps1`**（兼容 Windows PowerShell 5.1
与 PowerShell 7+；双击前需把 `.ps1` 关联到 PowerShell，或右键选择「使用
PowerShell 运行」）。

启动器会自动优先使用项目里的 `.venv`，找不到虚拟环境时回退到系统 Python。

启动器会自动优先使用项目里的 `.venv`，找不到虚拟环境时回退到系统 Python。

首次使用（或换电脑）先安装依赖：

```bat
python -m venv .venv
.venv\Scripts\python -m pip install -e .
```

### macOS：双击启动

在 Finder 中双击 **`启动工具.command`**（首次运行可能需在「系统设置 →
隐私与安全性」中允许）。依赖安装：

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -e .
```

### 命令行运行

```bash
python -m pdfcrop            # 已 pip install -e . 或 PYTHONPATH=src
python -m pdfcrop --version
```

## 功能

- **多文件管理**：一次添加多个 PDF，虚拟合并成连续页码；支持加密 PDF。
- **框选与排序**：左键拖拽框选区域；右侧列表点击定位、上移/下移调整导出顺序、
  删除、清空本页；`Ctrl+Z` 撤销最后一个选区。
- **选区内文字修改**：在右侧预览图上框住要改的字，输入新文字——导出时原字会被
  真正擦除后重写；「擦除内容」模式只盖白擦除、不写字。中文/英文自动选字体。
- **按序拼版导出**：所有选区左对齐、按列表顺序自上而下排版，放不下自动续页；
  导出前先弹预览窗口，确认后才写入文件（全程内存生成，不落临时文件）。
- **拼版工作台**：所见即所得画布，把选区拖到纸上自由摆放、拖动/缩放/删除，
  增删页，可把选区叠加到一份「底稿 PDF」上导出。
- **工程文件**：`.pdfcrop`（JSON）保存 PDF 列表、选区、改写记录、拼版布局与视图，
  下次打开原样续做；工程格式与 1.x 版完全兼容。
- **易用性**：菜单栏 + 分组工具栏、按钮悬停提示、三步引导空界面、示例作业、
  最近工程、快捷键。

## 界面预览

![主窗口](screenshots/main_window.png)

![拼版工作台](screenshots/workbench.png)

## 目录结构

```
PDF选区裁剪合并工具/
├── 启动工具.pyw            # Windows 双击入口（pythonw，无控制台）
├── 启动工具.ps1            # Windows PowerShell 备用入口（兼容 5.1 / pwsh 7+）
├── 启动工具.command        # macOS 双击入口
├── pyproject.toml
├── LICENSE                 # PolyForm Noncommercial 1.0.0
├── src/pdfcrop/
│   ├── __main__.py         # python -m pdfcrop 入口
│   ├── app.py              # 主窗口：预览/框选/选区管理/工程/导出
│   ├── workbench.py        # 拼版工作台
│   ├── pdfops.py           # PDF 核心：改写/擦除、拼版、布局导出、渲染
│   ├── project.py          # .pdfcrop 工程读写与最近列表
│   ├── models.py           # 数据模型（Rect / TextEdit / Selection / Card）
│   ├── theme.py            # 配色、字体与 ttk 样式
│   ├── widgets.py          # 悬停提示、导出预览、图片查看、滚动面板
│   ├── log.py              # 日志与异常兜底
│   └── utils.py            # 平台工具（打开文件夹）
├── tests/                  # pytest：核心逻辑 + 工程文件 + GUI 冒烟
├── tools/
│   ├── capture_screens.py  # 开发辅助：界面截图
│   └── launcher.py         # 打包 / 无安装运行入口
└── screenshots/            # README 界面预览图
```

## 测试

```bash
.venv\Scripts\python -m pytest      # Windows
.venv/bin/python -m pytest          # macOS / Linux
```

覆盖：拼版顺序与续页、左对齐、改写/擦除、中文与旋转页、多 PDF 合并、布局导出与
底稿叠加、工程文件往返与容错、最近列表、GUI 冒烟（无图形环境自动跳过）。

## 打包为 exe（Windows）

```bat
.venv\Scripts\pip install pyinstaller
.venv\Scripts\pyinstaller --noconfirm --clean --onefile --windowed ^
    --name "PDF选区裁剪合并工具" --paths src --collect-all pymupdf tools\launcher.py
```

产物在 `dist/` 下。

## 工程文件兼容

`.pdfcrop` 是 JSON 文件（`format: "PDFCropTool Project"`, `version: 1`）。2.0 版
读写格式与 1.x 完全一致，旧工程可直接打开；页码越界或损坏的选区会被丢弃并在
状态栏提示。

## 许可

本项目采用 **PolyForm Noncommercial 1.0.0**：源码开放、免费使用、免费修改与
分享，**仅限非商业用途**；商业使用需另行获得作者授权。完整条款见
[LICENSE](LICENSE)。

> Required Notice: Copyright 张悦 (viechang@foxmail.com)
>
> 说明：带「禁止商用」限制的许可按 OSI 定义不属于严格意义的开源许可，
> PolyForm Noncommercial 1.0.0 是与「开源、免费、不可商用」要求最接近的通行许可。

## 第三方依赖与许可

- **PyMuPDF**（AGPL-3.0 或 Artifex 商业授权）—— PDF 渲染、裁剪、redaction 与文字写入；
- **Pillow**（MIT-CMU）—— 位图处理与 Tk 图像显示。

本项目自身的代码按 PolyForm Noncommercial 1.0.0 发布。公开分发本项目（含打包产物）
时，请同时遵守 PyMuPDF 的 AGPL-3.0 条款；商业用途需分别取得本项目作者与
Artifex 的授权。


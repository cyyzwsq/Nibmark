# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
"""路径、全局常量与偏好键名。

三种运行形态下路径的取法：
  - 源码运行：项目根 = nibmark 包的上一级（libs/、themes/ 都在这里）
  - PyInstaller 打包：RES_DIR = _MEIPASS（只读，libs 打在里面），WORK_DIR = exe 目录
  - 安装到 Program Files：程序目录不可写时，主题目录退到 %APPDATA%
"""
import os
import sys
from pathlib import Path

APP_NAME = "Nibmark"
__version__ = "1.4.0"

# 许可与源码地址：GPLv3 要求分发二进制时同时提供源码，这一份地址两边（关于框、
# 安装包、README）都用同一处，改仓库时只改这里。
LICENSE_ID = "GPL-3.0-or-later"
LICENSE_NAME = "GNU 通用公共许可证第 3 版（GPLv3）"
SOURCE_HOME = "https://github.com/cyyzwsq/Nibmark"
SOURCE_MIRROR = "https://gitee.com/cyyzwsq/nibmark"

# QSettings 身份。
SETTINGS_ORG = "Nibmark"
SETTINGS_APP = "Nibmark"

FROZEN = getattr(sys, "frozen", False)
_PKG_DIR = Path(__file__).resolve().parent
_PROJ_DIR = _PKG_DIR.parent

RES_DIR = Path(getattr(sys, "_MEIPASS", _PROJ_DIR))
WORK_DIR = Path(sys.executable).resolve().parent if FROZEN else _PROJ_DIR


def user_data_dir() -> Path:
    base = os.environ.get("APPDATA") or os.environ.get("XDG_CONFIG_HOME")
    if base:
        return Path(base) / "Nibmark"
    return Path.home() / ".nibmark"


def pick_writable(preferred: Path, fallback: Path) -> Path:
    """优先用程序目录（绿色版），不可写则退回用户目录（安装版）。"""
    for folder in (preferred, fallback):
        try:
            folder.mkdir(parents=True, exist_ok=True)
            probe = folder / ".write_probe"
            probe.write_text("ok", encoding="utf-8")
            probe.unlink()
            return folder
        except Exception:
            continue
    return fallback


# 内置只读 CSS 主题（源码运行与开发目录相同；打包后随 libs 一起放进 _internal/themes）
BUILTIN_THEME_DIR = RES_DIR / "themes"

THEME_DIR = pick_writable(WORK_DIR / "themes", user_data_dir() / "themes")
HIGHLIGHT_DIR = THEME_DIR / "highlight"

CDN = "https://fastly.jsdelivr.net/npm"
KATEX_VER = "0.16.11"
MERMAID_VER = "10.9.1"

# ---- 偏好键名（QSettings）----
KEY_THEME = "theme"
KEY_IMAGE_MODE = "images/mode"          # doc_assets | doc_folder | custom
KEY_IMAGE_DIR = "images/dir"            # 自定义目录
KEY_IMAGE_NAMING = "images/naming"      # uuid | time | original
KEY_AUTO_SAVE = "editor/autosave"       # 定时自动保存（秒）：0 表示关闭
KEY_FONT_SIZE = "editor/font_size"      # 编辑器基准字号（pt）
KEY_WORD_WRAP = "editor/wrap"           # 自动换行
KEY_SYNTAX_HL = "editor/syntax"         # Markdown 语法高亮
KEY_LINE_NUMBERS = "editor/line_numbers"  # 行号栏 + 当前行底色
KEY_TARGET_WORDS = "editor/target_words"  # 写作目标字数：0 表示不设目标
KEY_TOOLBAR = "ui/toolbar"              # 格式工具条显隐
KEY_ZOOM = "ui/zoom"                    # 视图缩放（0.7 ~ 2.0）
KEY_PREVIEW_WIDTH = "ui/preview_width"  # 预览正文最大宽度（px）：0 表示铺满
KEY_SYNC_SCROLL = "ui/sync_scroll"      # 编辑区与预览双向同步滚动
KEY_UI_GEOMETRY = "ui/geometry"         # 窗口几何
KEY_UI_SPLITTER = "ui/splitter"         # 分栏位置
KEY_UI_SIDEBAR = "ui/sidebar"           # 侧栏显隐
KEY_UI_PREVIEW = "ui/preview"           # 预览显隐
KEY_RECENT_FILES = "files/recent"
MAX_RECENT = 10
KEY_RECENT_FOLDERS = "files/recent_folders"
MAX_RECENT_FOLDERS = 6
KEY_RECENT_WORKSPACES = "files/recent_workspaces"
MAX_RECENT_WORKSPACES = 10
KEY_IMAGE_COMPRESS = "images/compress"  # 粘贴大图自动压缩（长边上限 1920 px）
KEY_AUTO_PAIR = "editor/auto_pair"      # 括号/引号自动配对

# ---- PDF 导出偏好 ----
KEY_PDF_PAPER = "export/pdf_paper"          # A4 | A5 | B5 | Letter
KEY_PDF_LANDSCAPE = "export/pdf_landscape"  # 横向
KEY_PDF_MARGIN = "export/pdf_margin"        # 页边距（mm）
KEY_PDF_PAGENUM = "export/pdf_pagenum"      # 页脚页码
KEY_PDF_HEADER = "export/pdf_header"        # 页眉文档标题

DEFAULT_FONT_SIZE = 11
FONT_SIZE_MIN = 9
FONT_SIZE_MAX = 24
TARGET_WORDS_MAX = 200000
ZOOM_MIN = 0.7
ZOOM_MAX = 2.0
PREVIEW_WIDTH_DEFAULT = 820
PREVIEW_WIDTH_MIN = 520
PREVIEW_WIDTH_MAX = 1400
# 预置档位：窄适合长文逐句读，铺满适合宽屏看大表格
PREVIEW_WIDTH_OPTIONS = (("窄", 680), ("标准", 820), ("宽", 980), ("铺满", 0))

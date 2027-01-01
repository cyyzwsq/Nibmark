#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
"""Nibmark 启动入口（薄壳）。

真正的代码在 nibmark/ 包里：
    config.py   路径与常量
    themes.py   7 套主题 + 界面 QSS
    render.py   Markdown -> HTML 管线
    highlight.py 源码区语法高亮
    images.py   图片落盘策略（存放位置可配）
    session.py  会话恢复（上次文件 / 光标）
    recovery.py 未保存草稿快照
    errors.py   日志与异常兜底
    settings_dialog.py  设置对话框
    single.py   单实例交接（第二次启动把文件交给已开窗口）
    window.py   主窗口
    app.py      QApplication 装配
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from nibmark.app import main

if __name__ == "__main__":
    sys.exit(main())

# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
"""查找/替换与预览链接分类的纯函数。

这些函数不碰窗口状态，只吃参数、吐结果，所以能单独测（tests/test_editor.py 里
有一组针对正则构建、分组替换与链接分类的用例）。主窗口只负责把控件状态读出来喂进来。
"""
import re
from pathlib import Path

from PyQt6.QtCore import QRegularExpression

from .files import _DOC_SUFFIXES


def build_find_regex(needle, case_sensitive=False, whole_word=False, use_regex=False):
    """按查找开关构建 QRegularExpression；表达式为空或无效返回 None。"""
    if not needle:
        return None
    pattern = needle if use_regex else re.escape(needle)
    if whole_word and not use_regex:
        pattern = r"(?<!\w)" + pattern + r"(?!\w)"
    opts = QRegularExpression.PatternOption.NoPatternOption
    if not case_sensitive:
        opts |= QRegularExpression.PatternOption.CaseInsensitiveOption
    rx = QRegularExpression(pattern, opts)
    return rx if rx.isValid() else None


def expand_replacement(replacement, groups):
    """把替换文本里的 \\1..\\9 换成捕获组内容；组号越界时保留原样。"""
    def sub(match):
        idx = int(match.group(1))
        return groups[idx] if idx < len(groups) else match.group(0)
    return re.sub(r"\\(\d)", sub, replacement)


def checked(obj, name):
    """安全读取某个开关控件是否勾选（控件不存在时视为未勾选）。"""
    box = getattr(obj, name, None)
    return bool(box is not None and box.isChecked())


def regex_from_controls(obj):
    """按查找栏控件状态构建正则；表达式为空或非法返回 None。"""
    return build_find_regex(
        obj.find_edit.text(),
        case_sensitive=checked(obj, "case_box"),
        whole_word=checked(obj, "whole_box"),
        use_regex=checked(obj, "regex_box"),
    )


def replacement_for(rx, matched_text, repl, use_regex):
    """正则模式下展开 \\1 分组引用，普通模式下原样返回。"""
    if not use_regex:
        return repl
    m = rx.match(matched_text)
    groups = m.capturedTexts() if m.hasMatch() else []
    return expand_replacement(repl, groups)


def selection_is_full_match(cur, rx):
    """当前选区是否正好是正则的一次完整匹配。"""
    if not cur.hasSelection():
        return False
    sel = cur.selectedText().replace("\u2029", "\n")
    m = rx.match(sel)
    return bool(m.hasMatch() and m.capturedStart() == 0
                and m.capturedEnd() == len(sel))


def classify_preview_link(scheme, has_fragment, is_local_file, link_clicked, local_path):
    """分类预览页里的链接点击，返回 (动作, 目标)。

    动作：allow（放行加载）/ anchor（页内锚点滚动）/ external（系统浏览器打开）/
    open_local（用系统程序打开本地文件）/ open_doc（编辑器内打开文档）/ block（拦截）。
    外链优先于页内锚点判断，否则带 #section 的 http(s) 链接会被当成页内锚点吞掉。
    """
    if not link_clicked:
        # setHtml / 内部重载只可能来自本地或空白页，其余一律拦截
        return ("allow", "") if scheme in ("", "about", "data", "file") else ("block", "")
    if scheme in ("http", "https"):
        return ("external", "")
    if has_fragment:
        return ("anchor", "")
    if is_local_file or scheme == "file":
        if local_path and Path(local_path).suffix.lower() in _DOC_SUFFIXES:
            if Path(local_path).is_file():
                return ("open_doc", local_path)
            return ("block", "")
        return ("open_local", "")
    return ("block", "")


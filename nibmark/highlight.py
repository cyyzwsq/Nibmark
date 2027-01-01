# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
"""源码区的 Markdown 语法高亮。

只做视觉提示，不改动文本内容：标题、引用、列表、任务项、水平线、围栏代码块
与行内代码、粗体、斜体、删除线、链接、行内公式。所有颜色都从当前主题派生，
换主题时整体重新上色，不额外引入配色表。
"""
import re

from PyQt6.QtGui import QColor, QFont, QSyntaxHighlighter, QTextCharFormat

# 围栏代码块用块状态跨行传递：1 = ``` 围栏里，2 = ~~~ 围栏里
_STATE_TICK = 1
_STATE_TILDE = 2

_FENCE_RE = re.compile(r"^ {0,3}(`{3,}|~{3,})")
_HEADING_RE = re.compile(r"^ {0,3}#{1,6}(\s|$)")
_QUOTE_RE = re.compile(r"^ {0,3}>")
_LIST_RE = re.compile(r"^(\s*)([-*+]|\d{1,9}[.)])(\s+)")
_TASK_RE = re.compile(r"^(\s*[-*+]\s+)(\[[ xX]\])(\s*)")
_RULE_RE = re.compile(r"^ {0,3}(?:(?:\*\s*){3,}|(?:-\s*){3,}|(?:_\s*){3,})$")

_CODE_RE = re.compile(r"(?<!`)(`+)(?!`)([^\n]+?)(?<!`)\1(?!`)")
_BOLD_RE = re.compile(r"(\*\*|__)(?=\S)(.+?)(?<=\S)\1")
_ITALIC_RE = re.compile(
    r"(?<![A-Za-z0-9_*])([*_])(?![\s*_])([^\n*_]+?)(?<![\s*_])\1(?![A-Za-z0-9_*])")
_STRIKE_RE = re.compile(r"~~(?=\S)(.+?)(?<=\S)~~")
_LINK_RE = re.compile(r"!?\[[^\]\n]*\]\([^)\n]*\)")
_MATH_RE = re.compile(r"(?<![\\$])\$(?!\s)([^\n$]+?)(?<!\s)\$(?!\d)")

_MONO = ["Consolas", "SF Mono", "Menlo", "monospace"]


def _format(color=None, *, bold=False, italic=False, strike=False, underline=False,
            background=None, mono=False):
    fmt = QTextCharFormat()
    if color:
        fmt.setForeground(QColor(color))
    if background:
        fmt.setBackground(QColor(background))
    if bold:
        fmt.setFontWeight(QFont.Weight.Bold)
    if italic:
        fmt.setFontItalic(True)
    if strike:
        fmt.setFontStrikeOut(True)
    if underline:
        fmt.setFontUnderline(True)
    if mono:
        fmt.setFontFamilies(_MONO)
    return fmt


def build_formats(theme):
    """按主题配色生成各类语法元素的格式表；主题缺字段时用中性兜底色。"""
    theme = theme or {}
    fg = theme.get("fg", "#24292f")
    sub = theme.get("sub", "#6e7781")
    accent = theme.get("accent", "#0969da")
    code_bg = theme.get("code_bg", "#f6f8fa")
    code_fg = theme.get("code_fg", "#b31d28")
    return {
        "heading": _format(accent, bold=True),
        "quote": _format(theme.get("quote_fg", sub)),
        "marker": _format(accent, bold=True),
        "task": _format(accent, bold=True),
        "done": _format(sub, strike=True),
        "rule": _format(sub),
        "fence": _format(sub),
        "code_block": _format(fg, background=code_bg, mono=True),
        "inline_code": _format(code_fg, background=code_bg, mono=True),
        "bold": _format(bold=True),
        "italic": _format(italic=True),
        "strike": _format(sub, strike=True),
        "link": _format(accent, underline=True),
        "math": _format(accent, italic=True),
    }


class MarkdownHighlighter(QSyntaxHighlighter):
    """QSyntaxHighlighter 子类；高亮规则全部是行内正则，开销可控。"""

    def __init__(self, document, theme=None, enabled=True):
        super().__init__(document)
        self._enabled = bool(enabled)
        self._formats = build_formats(theme)

    # ---------------------------------------------------------------- 对外
    def set_theme(self, theme):
        self._formats = build_formats(theme)
        self.rehighlight()

    def set_enabled(self, flag):
        flag = bool(flag)
        if flag == self._enabled:
            return
        self._enabled = flag
        self.rehighlight()

    def is_enabled(self):
        return self._enabled

    # ---------------------------------------------------------------- 规则
    def highlightBlock(self, text):                # noqa: N802 (Qt 命名)
        if not self._enabled:
            return
        n = len(text)
        f = self._formats

        fence = _FENCE_RE.match(text)
        state = self.previousBlockState()
        if state in (_STATE_TICK, _STATE_TILDE):
            if fence and self._closes(state, fence.group(1)):
                self.setFormat(0, n, f["fence"])
                self.setCurrentBlockState(0)
            else:
                self.setFormat(0, n, f["code_block"])
                self.setCurrentBlockState(state)
            return
        if fence:
            self.setFormat(0, n, f["fence"])
            self.setCurrentBlockState(
                _STATE_TICK if fence.group(1)[0] == "`" else _STATE_TILDE)
            return

        if _RULE_RE.match(text):
            self.setFormat(0, n, f["rule"])
            return

        if _HEADING_RE.match(text):
            self.setFormat(0, n, f["heading"])
        if _QUOTE_RE.match(text):
            self.setFormat(0, n, f["quote"])

        m = _LIST_RE.match(text)
        if m:
            self.setFormat(m.start(2), len(m.group(2)), f["marker"])
        m = _TASK_RE.match(text)
        if m:
            self.setFormat(m.start(1), m.end(2) - m.start(1), f["task"])
            if m.group(2)[1].lower() == "x":
                self.setFormat(m.end(2), n - m.end(2), f["done"])

        self._highlight_inline(text)

    def _highlight_inline(self, text):
        f = self._formats
        for rx, fmt in ((_BOLD_RE, f["bold"]), (_ITALIC_RE, f["italic"]),
                        (_STRIKE_RE, f["strike"]), (_LINK_RE, f["link"]),
                        (_MATH_RE, f["math"])):
            for m in rx.finditer(text):
                self.setFormat(m.start(), m.end() - m.start(), fmt)
        # 行内代码最后上色：代码里的 * _ $ 不该被强调 / 公式规则改色
        for m in _CODE_RE.finditer(text):
            self.setFormat(m.start(), m.end() - m.start(), f["inline_code"])

    @staticmethod
    def _closes(state, fence_text):
        """闭合围栏的字符必须与开始一致；长度差异按常见写法忽略。"""
        char = fence_text[0]
        return (state == _STATE_TICK and char == "`") or (
            state == _STATE_TILDE and char == "~")

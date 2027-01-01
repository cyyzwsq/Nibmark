# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
"""中文排版检查：只找可以商量的小毛病，不自动改稿。

规则故意保守，避免把代码、网址、数字小数当成排版问题：
- 中文与英文（字母）紧贴，建议中间加一个空格；
- 中文句子里用半角逗号 / 句号 / 问号 / 叹号 / 冒号 / 分号；
- 中文标点前多打了空格；
- 连续重复的中文标点；
- 中文里用三个英文点当省略号。
"""
import re
from collections import namedtuple

Issue = namedtuple("Issue", "line col kind message")

MAX_ISSUES = 200

_CJK = "\u3400-\u4dbf\u4e00-\u9fff"
_FULL = {",": "，", ".": "。", "?": "？", "!": "！", ":": "：", ";": "；"}

_FENCE_RE = re.compile(r"^(\s*)(```|~~~)")
_INLINE_CODE_RE = re.compile(r"(`+)(.+?)\1")
_LINK_DEST_RE = re.compile(r"\]\(\s*(?:<[^>]*>|[^)\n]*)\)")
_REF_DEST_RE = re.compile(r"\]\[[^\]]*\]")
_TAG_RE = re.compile(r"<[^>]+>")
_URL_RE = re.compile(r"(?:https?|ftp)://[^\s)>\]]+")
_ESCAPE_RE = re.compile(r"\\.")

_CJK_LATIN = re.compile(r"([%s])([A-Za-z])" % _CJK)
_LATIN_CJK = re.compile(r"([A-Za-z])([%s])" % _CJK)
_HALF_BETWEEN = re.compile(r"(?<=[%s])([,.;:!?])(?=[%s])" % (_CJK, _CJK))
_HALF_TRAIL = re.compile(r"(?<=[%s])([,;:!?])(?=[ \t]|$)" % _CJK)
_DOT_TRAIL = re.compile(r"(?<=[%s])\.(?=[ \t]|$)" % _CJK)
_PUNCT_SPACE = re.compile(r"(?<=[%s])([ \t]+)(?=[，。！？；：、])" % _CJK)
_REPEAT_PUNCT = re.compile(r"([，。！？；：、])\1+")
_ASCII_ELLIPSIS = re.compile(r"(?<=[%s])\.{3,}" % _CJK)


def _masked_segments(line):
    """把代码、网址、链接目标、HTML 标签遮掉，返回 (起始列, 可见文字)。"""
    total = len(line)
    hidden = [False] * total

    def hide(start, end):
        for i in range(max(0, start), min(total, end)):
            hidden[i] = True

    for rx in (_INLINE_CODE_RE, _LINK_DEST_RE, _REF_DEST_RE, _TAG_RE, _URL_RE,
               _ESCAPE_RE):
        for m in rx.finditer(line):
            hide(m.start(), m.end())

    segments = []
    start = None
    for i, blocked in enumerate(hidden):
        if blocked:
            if start is not None:
                segments.append((start, line[start:i]))
                start = None
        elif start is None:
            start = i
    if start is not None:
        segments.append((start, line[start:]))
    return segments


def _snippet(line, col, width=24):
    """取问题附近的一小段，放进提示里给人看。"""
    stripped = line.strip()
    if not stripped:
        return ""
    left = max(0, col - width)
    right = min(len(line), col + width)
    text = line[left:right].strip()
    return ("…" if left > 0 else "") + text + ("…" if right < len(line) else "")


def check_typography(md_text, max_issues=MAX_ISSUES):
    """扫描全文，返回 Issue 列表（行号 0 起、列号 0 起），最多 max_issues 条。"""
    text = (md_text or "").replace("\r\n", "\n").replace("\r", "\n")
    issues = []
    seen = set()
    fence = ""

    def add(no, col, kind, message):
        key = (no, col, kind)
        if key in seen:
            return
        seen.add(key)
        issues.append(Issue(no, col, kind, message))

    for no, line in enumerate(text.split("\n")):
        m = _FENCE_RE.match(line)
        if fence:
            if m and m.group(2) == fence:
                fence = ""
            continue
        if m:
            fence = m.group(2)
            continue

        for offset, seg in _masked_segments(line):
            for hit in _CJK_LATIN.finditer(seg):
                a, b = hit.group(1), hit.group(2)
                add(no, offset + hit.start(2), "cjk-latin",
                    f"中文与英文之间建议加空格：「{a}{b}」→「{a} {b}」")
            for hit in _LATIN_CJK.finditer(seg):
                a, b = hit.group(1), hit.group(2)
                add(no, offset + hit.start(2), "cjk-latin",
                    f"中文与英文之间建议加空格：「{a}{b}」→「{a} {b}」")
            for hit in _HALF_BETWEEN.finditer(seg):
                ch = hit.group(1)
                add(no, offset + hit.start(1), "half-punct",
                    f"中文句子里的半角「{ch}」建议改成「{_FULL[ch]}」")
            for hit in _HALF_TRAIL.finditer(seg):
                ch = hit.group(1)
                add(no, offset + hit.start(1), "half-punct",
                    f"中文里的半角「{ch}」建议改成「{_FULL[ch]}」")
            for hit in _DOT_TRAIL.finditer(seg):
                add(no, offset + hit.start(), "half-punct",
                    "中文里的半角「.」建议改成「。」")
            for hit in _PUNCT_SPACE.finditer(seg):
                col = offset + hit.start(1)
                add(no, col, "punct-space", "中文标点前不需要空格")
            for hit in _REPEAT_PUNCT.finditer(seg):
                col = offset + hit.start() + 1
                add(no, col, "repeat-punct",
                    f"连续标点「{hit.group(1)}」重复了，只留一个")
            for hit in _ASCII_ELLIPSIS.finditer(seg):
                add(no, offset + hit.start(), "ellipsis",
                    "中文里的省略号建议用「……」")

        if len(issues) >= max_issues:
            break
    return issues[:max_issues]

# -*- coding: utf-8 -*-
"""预览 → 源码定位：把预览里点到的文字对回 Markdown 源码行。

预览是渲染后的 HTML，源码里的 `**`、`` ` ``、链接语法在预览里都不见了，
所以不能要求整段严格相等：
1. 先在一份「去掉行内标记」的源码视图里找（`* _ ` ~` 这类标记直接跳过）；
2. 再退回原始字符视图，用逐步缩短的前缀去试（跨过任何没预料到的标记）；
3. 多处命中时取离点击位置（页面高度比例）最近的一处，重复段落不会跳到文首。
"""
import re

_WS_RE = re.compile(r"\s+")
_MARKUP = frozenset("*_`~")

# 依次尝试的前缀长度：先试长前缀（定位准），失败再退到短前缀（跨过行内标记）
_PREFIX_SIZES = (40, 24, 16, 10, 6, 4, 3, 2)


def normalize(text):
    """去掉所有空白，便于跨行、跨缩进比较。"""
    return _WS_RE.sub("", text or "")


class SourceIndex:
    """源码的「无空白」视图 + 每个字符对应的行号（0 起）。"""

    def __init__(self, text):
        text = (text or "").replace("\r\n", "\n").replace("\r", "\n")
        raw, raw_lines = [], []
        bare, bare_lines = [], []
        line = 0
        for ch in text:
            if ch == "\n":
                line += 1
                continue
            if ch.isspace():
                continue
            raw.append(ch)
            raw_lines.append(line)
            if ch not in _MARKUP:
                bare.append(ch)
                bare_lines.append(line)
        self.norm = "".join(raw)
        self.line_of = raw_lines
        self.bare = "".join(bare)
        self.bare_line_of = bare_lines

    def find(self, text, ratio=0.0):
        """返回命中处的源码行号（0 起），找不到返回 None。

        ratio 是点击位置在整篇里的相对高度，多处命中时取离它最近的一处。
        """
        needle_all = normalize(text)
        if not needle_all:
            return None
        try:
            ratio = max(0.0, min(1.0, float(ratio or 0.0)))
        except (TypeError, ValueError):
            ratio = 0.0
        views = ((self.bare, self.bare_line_of), (self.norm, self.line_of))
        sizes = _PREFIX_SIZES if len(needle_all) > 1 else (1,)
        for hay, lines in views:
            if not hay:
                continue
            target = ratio * len(hay)
            for size in sizes:
                needle = needle_all[:size]
                if len(needle) > len(hay):
                    continue
                hits = self._occurrences(hay, needle)
                if hits:
                    best = min(hits, key=lambda pos: abs(pos - target))
                    return lines[best]
        return None

    @staticmethod
    def _occurrences(hay, needle, limit=200):
        out = []
        pos = hay.find(needle)
        while pos >= 0 and len(out) < limit:
            out.append(pos)
            pos = hay.find(needle, pos + 1)
        return out

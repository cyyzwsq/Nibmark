# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
"""把剪贴板里的 HTML 片段转成 Markdown。

写作场景里最高频的动作之一是「从网页复制一段文字粘进来」。浏览器给的
`text/html` 里带着标题、链接、粗体、列表和表格，直接当纯文本粘会把这些
全丢掉。这里用一套小型的树 + 渲染器把它们还原成等价的 Markdown。

覆盖范围是"写作够用"：标题、段落、列表（可嵌套）、引用、代码块与行内代码、
表格、粗体 / 斜体 / 删除线、链接、图片、分割线。认不出的标签按透明容器处理，
文字仍然保留；`script` / `style` 这类一律丢弃。
"""
import re
from html.parser import HTMLParser

# 整棵子树都丢掉
_SKIP_TAGS = {
    "script", "style", "head", "title", "noscript", "template", "svg",
    "iframe", "object", "embed", "form", "input", "button", "select",
    "textarea", "canvas", "audio", "video",
}
_VOID = {
    "br", "hr", "img", "input", "meta", "link", "source", "wbr", "col",
    "area", "base", "embed", "param", "track",
}
# 这些标签自带换行语义，渲染时按"块"处理
_BLOCK_TAGS = {
    "p", "div", "section", "article", "header", "footer", "main", "aside",
    "figure", "figcaption", "dl", "dt", "dd", "center", "address", "details",
    "summary", "fieldset", "legend",
}
_HEADINGS = {"h1": 1, "h2": 2, "h3": 3, "h4": 4, "h5": 5, "h6": 6}
_WS_RE = re.compile(r"[ \t\r\n\f\v\u00a0\u200b]+")


class _Node:
    """极简 DOM：有 tag 的是元素，没有 tag 的是文本节点。"""

    __slots__ = ("tag", "attrs", "children", "text")

    def __init__(self, tag=None, attrs=None, text=""):
        self.tag = tag
        self.attrs = dict(attrs or {})
        self.children = []
        self.text = text


class _Builder(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.root = _Node("#root")
        self.stack = [self.root]
        self._skip = 0

    def handle_starttag(self, tag, attrs):
        tag = tag.lower()
        if tag in _SKIP_TAGS:
            if tag not in _VOID:
                self._skip += 1
            return
        if self._skip:
            return
        node = _Node(tag, attrs)
        self.stack[-1].children.append(node)
        if tag not in _VOID:
            self.stack.append(node)

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag.lower() not in _VOID:
            self.handle_endtag(tag)

    def handle_endtag(self, tag):
        tag = tag.lower()
        if tag in _SKIP_TAGS:
            if self._skip:
                self._skip -= 1
            return
        if self._skip:
            return
        for i in range(len(self.stack) - 1, 0, -1):
            if self.stack[i].tag == tag:
                del self.stack[i:]
                return

    def handle_data(self, data):
        if self._skip or not data:
            return
        self.stack[-1].children.append(_Node(text=data))


def _clean(text):
    """把 HTML 里的连续空白压成一个空格（中文里的换行本来就该消失）。"""
    return _WS_RE.sub(" ", text or "")


def _escape_pipes(text):
    return text.replace("|", r"\|").replace("\n", " ")


def _inline(node, in_pre=False):
    """渲染一段行内内容。in_pre 时保留原始空白与换行。"""
    out = []
    for child in node.children:
        if child.tag is None:
            out.append(child.text if in_pre else _clean(child.text))
            continue
        tag = child.tag
        body = _inline(child, in_pre=in_pre or tag == "pre")
        if tag == "br":
            out.append("\n")
        elif tag == "img":
            src = (child.attrs.get("src") or "").strip()
            alt = _clean(child.attrs.get("alt") or "").strip()
            if src:
                out.append(f"![{alt}]({_wrap_url(src)})")
        elif tag in ("strong", "b"):
            out.append(f"**{body}**" if body.strip() else body)
        elif tag in ("em", "i", "cite"):
            out.append(f"*{body}*" if body.strip() else body)
        elif tag in ("del", "s", "strike"):
            out.append(f"~~{body}~~" if body.strip() else body)
        elif tag == "code":
            out.append(_inline_code(body) if body.strip() else body)
        elif tag == "a":
            href = (child.attrs.get("href") or "").strip()
            label = body.strip() or href
            if href and not href.lower().startswith(("javascript:", "vbscript:", "#")):
                out.append(f"[{label}]({_wrap_url(href)})")
            else:
                out.append(label)
        elif tag == "hr":
            out.append("")
        else:
            out.append(body)
    return "".join(out)


def _inline_code(text):
    ticks = "`"
    while ticks in text:
        ticks += "`"
    pad = " " if text.startswith("`") or text.endswith("`") else ""
    return f"{ticks}{pad}{text}{pad}{ticks}"


def _wrap_url(url):
    """URL 里有空格时用尖括号包起来，Markdown 才认得。"""
    return f"<{url}>" if any(ch.isspace() for ch in url) else url


def _code_lang(node):
    """从 <pre class="brush:js"> / <code class="language-js"> 里取语言名。"""
    for target in (node, ) + tuple(node.children):
        if target.tag is None:
            continue
        cls = target.attrs.get("class") or ""
        for token in cls.split():
            for prefix in ("language-", "lang-", "brush:"):
                if token.lower().startswith(prefix):
                    return token[len(prefix):].lower()
        for key in ("data-lang", "data-language"):
            if target.attrs.get(key):
                return target.attrs[key].lower()
    return ""


def _render_pre(node):
    body = _inline(node, in_pre=True)
    body = body.replace("\r\n", "\n").replace("\r", "\n").strip("\n")
    lang = _code_lang(node)
    fence = "```"
    while fence in body:
        fence += "`"
    return f"{fence}{lang}\n{body}\n{fence}"


def _render_list(node, depth=0):
    ordered = node.tag == "ol"
    lines = []
    index = 1
    for item in node.children:
        if item.tag != "li":
            continue
        # li 里可能混着段落与子列表，段落当正文、子列表再缩进一层
        inline_parts, nested = [], []
        for child in item.children:
            if child.tag in ("ul", "ol"):
                nested.append(child)
            elif child.tag == "p":
                inline_parts.append(_inline(child))
            else:
                inline_parts.append(_inline(_wrap(child)))
        text = " ".join(p.strip() for p in inline_parts if p.strip()).strip()
        marker = f"{index}. " if ordered else "- "
        lines.append("  " * depth + marker + text)
        index += 1
        for sub in nested:
            lines.append(_render_list(sub, depth + 1))
    return "\n".join(lines)


def _render_table(node):
    rows = []

    def collect(n):
        for child in n.children:
            if child.tag == "tr":
                rows.append(child)
            elif child.tag is not None and child.tag in ("thead", "tbody", "tfoot"):
                collect(child)

    collect(node)
    if not rows:
        return ""
    grid, header_flags = [], []
    for row in rows:
        cells = [c for c in row.children if c.tag in ("th", "td")]
        if not cells:
            continue
        grid.append([_escape_pipes(_inline(c).strip()) for c in cells])
        header_flags.append(all(c.tag == "th" for c in cells))
    if not grid:
        return ""
    width = max(len(r) for r in grid)
    grid = [r + [""] * (width - len(r)) for r in grid]
    has_header = header_flags[0]
    lines = []
    if has_header:
        lines.append("| " + " | ".join(grid[0]) + " |")
        lines.append("| " + " | ".join("---" for _ in range(width)) + " |")
        body = grid[1:]
    else:
        lines.append("| " + " | ".join("" for _ in range(width)) + " |")
        lines.append("| " + " | ".join("---" for _ in range(width)) + " |")
        body = grid
    for row in body:
        lines.append("| " + " | ".join(row) + " |")
    return "\n".join(lines)


def _render_blockquote(node):
    inner = _blocks(node)
    if not inner:
        return ""
    return "\n".join("> " + line if line else ">" for line in inner.split("\n"))


def _render_node(node):
    tag = node.tag
    if tag is None:
        return _clean(node.text).strip()
    if tag in _HEADINGS:
        text = " ".join(_inline(node).split())
        return f"{'#' * _HEADINGS[tag]} {text}" if text else ""
    if tag == "pre":
        return _render_pre(node)
    if tag in ("ul", "ol"):
        return _render_list(node)
    if tag == "blockquote":
        return _render_blockquote(node)
    if tag == "table":
        return _render_table(node)
    if tag == "hr":
        return "---"
    if tag in _BLOCK_TAGS:
        inner = _blocks(node)
        return inner
    text = " ".join(_inline(node).split())
    return text


def _wrap(child):
    """把单个节点包一层，交给行内渲染器处理。"""
    node = _Node("#tmp")
    node.children.append(child)
    return node


def _blocks(node):
    """把一棵子树渲染成用空行分隔的 Markdown 块。"""
    out = []
    pending = []

    def flush():
        if not pending:
            return
        text = "".join(pending)
        text = re.sub(r"[ \t\f\v]+", " ", text)
        text = re.sub(r" *\n *", "\n", text).strip()
        pending.clear()
        if text:
            out.append(text)

    for child in node.children:
        if child.tag is None:
            pending.append(_clean(child.text))
            continue
        if child.tag in _BLOCK_TAGS or child.tag in _HEADINGS or child.tag in (
            "pre", "ul", "ol", "blockquote", "table", "hr",
        ):
            flush()
            rendered = _render_node(child)
            if rendered:
                out.append(rendered)
        else:
            # 行内标签（a / code / img / br / strong…）交给行内渲染器
            pending.append(_inline(_wrap(child)))
    flush()
    return "\n\n".join(out)


def html_to_markdown(html_text):
    """HTML 片段 → Markdown 文本；认不出内容时返回空串，调用方回落纯文本。"""
    if not html_text or not html_text.strip():
        return ""
    builder = _Builder()
    try:
        builder.feed(html_text)
        builder.close()
    except Exception:            # 畸形 HTML：宁可回落纯文本，也不要粘出半截
        return ""
    text = _blocks(builder.root)
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    return text

# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
"""导出前的图片引用检查：找出 Markdown 里指向不存在文件的本地图片。"""
import re
from pathlib import Path
from urllib.parse import unquote, urlparse

# 行内图片：![alt](path) / ![alt](<path with space>) / ![alt](path "title")
_IMG_RE = re.compile(
    r"!\[[^\]]*\]\(\s*(<[^>]*>|[^)\s]+)(?:\s+(?:\"[^\"]*\"|'[^']*'))?\s*\)")
# 引用式图片：![alt][id]
_IMG_REF_RE = re.compile(r"!\[[^\]]*\]\[([^\]]*)\]")
# 引用定义：[id]: path
_DEF_RE = re.compile(r"^\s{0,3}\[([^\]]+)\]:\s*(\S+)")

_REMOTE = ("http://", "https://", "data:", "mailto:", "ftp://", "//")


def _clean_target(raw):
    target = (raw or "").strip()
    if target.startswith("<") and target.endswith(">"):
        target = target[1:-1].strip()
    if not target or target.startswith(_REMOTE):
        return ""
    if target.startswith("#"):
        return ""
    if target.lower().startswith("file://"):
        parsed = urlparse(target)
        target = parsed.path
    target = target.split("#", 1)[0].split("?", 1)[0]
    return unquote(target).strip()


def _resolve(target, base_dir):
    if not target:
        return None
    path = Path(target)
    if path.is_absolute():
        return path
    if base_dir is None:
        return None
    return Path(base_dir) / path


def _scan_lines(md_text):
    """逐行产出 (行号, 正文)，跳过围栏代码块里的示例。"""
    fence = ""
    text = (md_text or "").replace("\r\n", "\n").replace("\r", "\n")
    for no, line in enumerate(text.split("\n"), 1):
        stripped = line.lstrip()
        if fence:
            if stripped.startswith(fence):
                fence = ""
            continue
        if stripped.startswith("```") or stripped.startswith("~~~"):
            fence = stripped[:3]
            continue
        yield no, line


def missing_images(md_text, base_dir=None):
    """返回 [(行号, 原始路径), ...]，同一行同一路径只报一次。

    base_dir 为空时无法判断相对路径，直接跳过（不误报）。
    """
    defs = {}
    for _no, line in _scan_lines(md_text):
        m = _DEF_RE.match(line)
        if m:
            defs.setdefault(m.group(1).strip().lower(), m.group(2).strip())

    seen = set()
    out = []
    for no, line in _scan_lines(md_text):
        targets = [m.group(1) for m in _IMG_RE.finditer(line)]
        for m in _IMG_REF_RE.finditer(line):
            key = (m.group(1) or "").strip().lower()
            if key in defs:
                targets.append(defs[key])
        for raw in targets:
            target = _clean_target(raw)
            path = _resolve(target, base_dir)
            if not target or path is None:
                continue
            if (no, target) in seen:
                continue
            seen.add((no, target))
            try:
                exists = path.is_file()
            except OSError:
                exists = False
            if not exists:
                out.append((no, target))
    return out

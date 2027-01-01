# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
"""文件树的纯逻辑：按文件名筛选、当前文件的面包屑。"""
from pathlib import Path


def normalize_needle(text):
    return (text or "").strip().lower()


def matches(name, needle):
    """文件名包含筛选词即命中；筛选词为空时一律命中。"""
    needle = normalize_needle(needle)
    if not needle:
        return True
    return needle in (name or "").lower()


def relative_crumb(path, root, max_parts=3):
    """返回 (显示文本, 完整相对路径)；不在 root 之下时返回 (None, None)。

    层级太深时只留最后一两段，前面用「…」占位，避免侧栏把文件名截没。
    """
    if not path or not root:
        return None, None
    try:
        p = Path(str(path)).resolve()
        r = Path(str(root)).resolve()
    except (OSError, ValueError):
        return None, None
    if p == r:
        return None, None
    try:
        parts = p.relative_to(r).parts
    except ValueError:
        return None, None
    if not parts:
        return None, None
    full = " › ".join(parts)
    shown = parts if len(parts) <= max_parts else ("…",) + parts[-2:]
    return " › ".join(shown), full

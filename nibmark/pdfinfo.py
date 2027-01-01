# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
"""从 PDF 文件里读页数：导出完成后给一句「共 N 页」。"""
import re

# 页面对象：/Type /Page（不含 /Pages 页面树节点）
_PAGE_RE = re.compile(rb"/Type\s*/Page(?![s])")
_COUNT_RE = re.compile(rb"/Count\s+(\d+)")


def page_count(path):
    """返回 PDF 页数；读不到或不是 PDF 时返回 0（不抛异常）。"""
    try:
        with open(path, "rb") as f:
            data = f.read()
    except OSError:
        return 0
    if not data.startswith(b"%PDF"):
        return 0
    pages = len(_PAGE_RE.findall(data))
    if pages:
        return pages
    counts = [int(m.group(1)) for m in _COUNT_RE.finditer(data)]
    return max(counts) if counts else 0

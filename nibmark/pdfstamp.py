# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
"""给导出的 PDF 补页码（可选再加文档标题）。

`QWebEnginePage.printToPdf` 打出来的 PDF 没有页眉页脚，Chromium 那一套
`@page` 边距框在本环境也不生效。可行且不引入重依赖的做法是：用 Qt 自己
画一页与原文同尺寸的"覆盖层"，再用 pypdf 逐页合并上去。

pypdf 是可选依赖（纯 Python、体积很小）。装不上或合并失败时函数返回
`ok=False`，导出流程继续，只是没有页码——不会把已经生成的 PDF 弄坏。
"""
import os
import tempfile
from pathlib import Path

from PyQt6.QtCore import QMarginsF, QRectF, QSizeF, Qt
from PyQt6.QtGui import QColor, QFont, QPageSize, QPainter, QPdfWriter

FOOTER_TEMPLATE = "第 {page} / {total} 页"
_TEXT_COLOR = QColor(130, 130, 130)


def pypdf_available():
    try:
        import pypdf  # noqa: F401
    except Exception:
        return False
    return True


def footer_texts(total, template=FOOTER_TEMPLATE, start_offset=0):
    """按总页数生成每页的页脚文字；模板里的 {page} / {total} 会被替换。"""
    if not template:
        return [""] * max(0, int(total))
    texts = []
    for i in range(max(0, int(total))):
        try:
            texts.append(template.format(page=i + 1 + start_offset, total=total))
        except (KeyError, IndexError, ValueError):
            texts.append(FOOTER_TEMPLATE.format(page=i + 1 + start_offset, total=total))
    return texts


def _page_size_points(page):
    """读一页的显示尺寸（含 /Rotate 与 CropBox 的影响）。"""
    try:
        box = page.mediabox
        return float(box.width), float(box.height)
    except Exception:
        return 595.0, 842.0


def _footer_font():
    # 中文字符需要能落到系统里的 CJK 字体；取不到时退回 Qt 默认字体
    for family in ("Microsoft YaHei", "PingFang SC", "Noto Sans CJK SC"):
        font = QFont(family)
        if font.exactMatch():
            font.setPointSizeF(8.5)
            return font
    font = QFont()
    font.setPointSizeF(8.5)
    return font


def _build_overlay(path, sizes, texts, header_text="", header_font_size=8.5):
    """按原 PDF 的页面尺寸画一层透明覆盖页：页面只有文字。"""
    writer = QPdfWriter(str(path))
    writer.setResolution(72)                       # 1 单位 = 1 pt
    writer.setPageMargins(QMarginsF(0, 0, 0, 0))
    font = _footer_font()
    painter = QPainter()
    try:
        for i, (w, h) in enumerate(sizes):
            writer.setPageSize(QPageSize(QSizeF(w, h), QPageSize.Unit.Point))
            if i == 0:
                if not painter.begin(writer):
                    return False
            else:
                writer.newPage()
            painter.setFont(font)
            painter.setPen(_TEXT_COLOR)
            footer = texts[i] if i < len(texts) else ""
            if footer:
                painter.drawText(
                    QRectF(36, h - 40, max(w - 72, 10), 20),
                    int(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignVCenter),
                    footer)
            if header_text:
                head = QFont(font)
                head.setPointSizeF(header_font_size)
                painter.setFont(head)
                painter.drawText(
                    QRectF(36, 20, max(w - 72, 10), 20),
                    int(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignVCenter),
                    header_text)
    finally:
        if painter.isActive():
            painter.end()
    return True


def stamp_pdf(path, title="", template=FOOTER_TEMPLATE, start_offset=0):
    """给已生成的 PDF 补"第 N / M 页"（可选标题），返回结果字典。"""
    target = Path(path)
    if not target.is_file():
        return {"ok": False, "reason": "missing", "pages": 0}
    try:
        from pypdf import PdfReader, PdfWriter
    except Exception:
        return {"ok": False, "reason": "no_pypdf", "pages": 0}

    try:
        reader = PdfReader(str(target))
        total = len(reader.pages)
        if total <= 0:
            return {"ok": False, "reason": "empty", "pages": 0}
        sizes = [_page_size_points(p) for p in reader.pages]
        texts = footer_texts(total, template, start_offset)
        overlay_path = Path(tempfile.mkstemp(suffix=".pdf", prefix="nibmark-stamp-")[1])
        try:
            if not _build_overlay(overlay_path, sizes, texts, header_text=title):
                return {"ok": False, "reason": "overlay_failed", "pages": total}
            overlay = PdfReader(str(overlay_path))
            if len(overlay.pages) < total:
                return {"ok": False, "reason": "overlay_short", "pages": total}
            # 先让页面归属到 writer，再合并覆盖层：pypdf 7 起对"未挂到
            # writer 的页面"调用 replace_contents 会被移除
            writer = PdfWriter(clone_from=str(target))
            for i, page in enumerate(writer.pages):
                page.merge_page(overlay.pages[i])
            tmp_out = target.with_name(target.stem + ".stamped.pdf")
            with open(tmp_out, "wb") as f:
                writer.write(f)
            os.replace(tmp_out, target)
        finally:
            try:
                overlay_path.unlink()
            except OSError:
                pass
    except Exception as e:                     # 任何异常都只降级，不阻断导出
        return {"ok": False, "reason": f"error: {e}", "pages": 0}
    return {"ok": True, "reason": "", "pages": total}

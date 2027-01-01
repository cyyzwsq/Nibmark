# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
"""PDF 页码：模板生成 + 叠加（缺 pypdf 时优雅降级）。"""
import os
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtGui import QPageSize, QPainter, QPdfWriter  # noqa: E402
from PyQt6.QtWidgets import QApplication  # noqa: E402

from nibmark.pdfstamp import (  # noqa: E402
    FOOTER_TEMPLATE,
    footer_texts,
    pypdf_available,
    stamp_pdf,
)


def _make_pdf(path, pages=3):
    writer = QPdfWriter(str(path))
    writer.setPageSize(QPageSize(QPageSize.PageSizeId.A5))
    painter = QPainter(writer)
    for i in range(pages):
        if i:
            writer.newPage()
        painter.drawText(60, 100, f"original page {i + 1}")
    painter.end()


class FooterTextTests(unittest.TestCase):
    def test_default_template_counts_pages(self):
        self.assertEqual(footer_texts(3), ["第 1 / 3 页", "第 2 / 3 页", "第 3 / 3 页"])
        self.assertEqual(FOOTER_TEMPLATE, "第 {page} / {total} 页")

    def test_custom_template_and_offset(self):
        self.assertEqual(footer_texts(2, "- {page}/{total} -", 4), ["- 5/2 -", "- 6/2 -"])

    def test_empty_template_disables_footer(self):
        self.assertEqual(footer_texts(2, ""), ["", ""])

    def test_bad_template_falls_back(self):
        self.assertEqual(footer_texts(1, "{nope}"), ["第 1 / 1 页"])

    def test_zero_pages(self):
        self.assertEqual(footer_texts(0), [])


class StampTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_missing_file_is_reported(self):
        result = stamp_pdf(str(Path(tempfile.gettempdir()) / "definitely-missing.pdf"))
        self.assertFalse(result["ok"])
        self.assertEqual(result["reason"], "missing")

    @unittest.skipUnless(pypdf_available(), "需要 pypdf")
    def test_stamp_keeps_page_count_and_rewrites_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "doc.pdf"
            _make_pdf(path, pages=3)
            before = path.stat().st_size
            result = stamp_pdf(str(path), title="测试文档")
            self.assertTrue(result["ok"], result)
            self.assertEqual(result["pages"], 3)
            self.assertGreater(path.stat().st_size, before)

            from pypdf import PdfReader
            self.assertEqual(len(PdfReader(str(path)).pages), 3)

    @unittest.skipUnless(pypdf_available(), "需要 pypdf")
    def test_empty_pdf_reports_reason(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "empty.pdf"
            path.write_bytes(b"")
            result = stamp_pdf(str(path))
            self.assertFalse(result["ok"])


if __name__ == "__main__":
    unittest.main()

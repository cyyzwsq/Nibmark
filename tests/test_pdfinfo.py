# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
import tempfile
import unittest
from pathlib import Path

from nibmark.pdfinfo import page_count


class PdfPageCountTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def _pdf(self, data, name="a.pdf"):
        p = self.root / name
        p.write_bytes(data)
        return p

    def test_counts_page_objects_not_page_tree(self):
        data = (b"%PDF-1.4\n"
                b"1 0 obj<</Type /Pages /Count 2>>endobj\n"
                b"2 0 obj<</Type /Page /Parent 1 0 R>>endobj\n"
                b"3 0 obj<</Type /Page /Parent 1 0 R>>endobj\n")
        self.assertEqual(page_count(self._pdf(data)), 2)

    def test_counts_single_page(self):
        data = b"%PDF-1.7\n1 0 obj<</Type/Page>>endobj\n"
        self.assertEqual(page_count(self._pdf(data)), 1)

    def test_falls_back_to_count(self):
        data = b"%PDF-1.4\n1 0 obj<</Type /Pages /Count 7>>endobj\n"
        self.assertEqual(page_count(self._pdf(data)), 7)

    def test_not_a_pdf_returns_zero(self):
        p = self.root / "x.pdf"
        p.write_text("hello", encoding="utf-8")
        self.assertEqual(page_count(p), 0)

    def test_missing_file_returns_zero(self):
        self.assertEqual(page_count(self.root / "nope.pdf"), 0)


if __name__ == "__main__":
    unittest.main()

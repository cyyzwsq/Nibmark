# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
import base64
import io
import tempfile
import unittest
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

from nibmark.docx_export import build_docx, image_count, write_docx

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+/p9sAAAAASUVORK5CYII="
)


class DocxExportTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def _build(self, md, base=None, title="测试"):
        data, stats = build_docx(md, base or self.root, title)
        z = zipfile.ZipFile(io.BytesIO(data))
        doc = ET.fromstring(z.read("word/document.xml"))
        return z, doc, stats

    @staticmethod
    def _texts(doc):
        return [t.text or "" for t in doc.iter(W + "t")]

    @staticmethod
    def _ptexts(doc):
        out = []
        for p in doc.iter(W + "p"):
            out.append("".join(t.text or "" for t in p.iter(W + "t")))
        return out

    @staticmethod
    def _styles(doc):
        out = []
        for p in doc.iter(W + "p"):
            style = p.find(W + "pPr/" + W + "pStyle")
            out.append(style.get(W + "val") if style is not None else "")
        return out

    def test_headings_and_paragraph(self):
        z, doc, stats = self._build("# 一级\n\n正文。\n\n## 二级\n")
        self.assertIn("Heading1", self._styles(doc))
        self.assertIn("Heading2", self._styles(doc))
        self.assertIn("一级", self._texts(doc))
        self.assertIn("正文。", self._texts(doc))
        self.assertEqual(stats.paragraphs, 3)
        for name in ("word/document.xml", "word/styles.xml",
                     "word/_rels/document.xml.rels", "[Content_Types].xml"):
            self.assertIn(name, z.namelist())

    def test_inline_formatting_and_code(self):
        _, doc, _ = self._build("正文 **粗** 与 *斜* 还有 `code`。\n")
        runs = list(doc.iter(W + "r"))
        bold = [r for r in runs if r.find(W + "rPr/" + W + "b") is not None]
        italic = [r for r in runs if r.find(W + "rPr/" + W + "i") is not None]
        code = [r for r in runs if r.find(W + "rPr/" + W + "shd") is not None]
        self.assertEqual("".join(t.text or "" for r in bold for t in r.iter(W + "t")), "粗")
        self.assertEqual("".join(t.text or "" for r in italic for t in r.iter(W + "t")), "斜")
        self.assertEqual("".join(t.text or "" for r in code for t in r.iter(W + "t")), "code")

    def test_bullet_and_ordered_lists(self):
        _, doc, _ = self._build("- 甲\n- 乙\n\n1. 一\n2. 二\n")
        texts = self._ptexts(doc)
        self.assertIn("•\u00a0甲", texts)
        self.assertIn("•\u00a0乙", texts)
        self.assertIn("1.\u00a0一", texts)
        self.assertIn("2.\u00a0二", texts)
        indents = [p.find(W + "pPr/" + W + "ind") for p in doc.iter(W + "p")]
        self.assertTrue(any(i is not None and i.get(W + "hanging") == "360" for i in indents))

    def test_nested_list_indents(self):
        _, doc, _ = self._build("- 外层\n    - 内层\n")
        indents = [p.find(W + "pPr/" + W + "ind") for p in doc.iter(W + "p")]
        lefts = [i.get(W + "left") for i in indents if i is not None]
        self.assertIn("360", lefts)
        self.assertIn("720", lefts)

    def test_blockquote_and_horizontal_rule(self):
        _, doc, _ = self._build("> 引用一句\n\n---\n")
        self.assertIn("Quote", self._styles(doc))
        self.assertIn("引用一句", self._texts(doc))
        borders = list(doc.iter(W + "pBdr"))
        self.assertTrue(any(b.find(W + "bottom") is not None for b in borders))

    def test_code_block_keeps_lines_and_style(self):
        _, doc, _ = self._build("```py\nprint(1)\n\nprint(2)\n```\n")
        self.assertIn("CodeBlock", self._styles(doc))
        texts = self._texts(doc)
        self.assertIn("print(1)", texts)
        self.assertIn("print(2)", texts)
        self.assertTrue(list(doc.iter(W + "br")))
        self.assertNotIn("py", self._ptexts(doc))

    def test_table_with_header_and_cells(self):
        _, doc, stats = self._build("| 名称 | 值 |\n|---|---|\n| 甲 | 1 |\n")
        self.assertEqual(stats.tables, 1)
        self.assertEqual(len(list(doc.iter(W + "tbl"))), 1)
        self.assertEqual(len(list(doc.iter(W + "tc"))), 4)
        self.assertTrue(list(doc.iter(W + "tblHeader")))
        self.assertIn("名称", self._texts(doc))
        self.assertIn("甲", self._texts(doc))

    def test_hyperlink_relationship(self):
        z, doc, _ = self._build("看 [示例](https://example.com/a?b=1&c=2)。\n")
        rels = ET.fromstring(z.read("word/_rels/document.xml.rels"))
        target = [r for r in rels if r.get("Type", "").endswith("/hyperlink")]
        self.assertEqual(len(target), 1)
        self.assertEqual(target[0].get("Target"), "https://example.com/a?b=1&c=2")
        self.assertEqual(target[0].get("TargetMode"), "External")
        link = next(doc.iter(W + "hyperlink"))
        self.assertEqual(link.get(R + "id"), target[0].get("Id"))

    def test_embeds_local_image(self):
        (self.root / "pic.png").write_bytes(PNG)
        z, doc, stats = self._build("![图](pic.png)\n")
        self.assertEqual(stats.images, 1)
        self.assertIn("word/media/image1.png", z.namelist())
        rels = ET.fromstring(z.read("word/_rels/document.xml.rels"))
        image_rel = [r for r in rels if r.get("Type", "").endswith("/image")]
        self.assertEqual(image_rel[0].get("Target"), "media/image1.png")
        self.assertTrue(list(doc.iter(W + "drawing")))
        ext = next(doc.iter(
            "{http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing}extent"))
        self.assertGreater(int(ext.get("cx")), 0)
        self.assertGreater(int(ext.get("cy")), 0)

    def test_missing_image_falls_back_to_alt_text(self):
        _, doc, stats = self._build("![示意图](nope.png)\n")
        self.assertEqual(stats.images, 0)
        self.assertIn("[图片：示意图]", self._texts(doc))

    def test_remote_image_not_embedded(self):
        _, doc, stats = self._build("![远程](https://example.com/a.png)\n")
        self.assertEqual(stats.images, 0)
        self.assertIn("[图片：远程]", self._texts(doc))

    def test_math_and_mermaid_kept_as_source(self):
        _, doc, _ = self._build("$$a^2+b^2$$\n\n```mermaid\ngraph TD;\nA-->B;\n```\n")
        texts = "".join(self._texts(doc))
        self.assertIn("$$a^2+b^2$$", texts)
        self.assertIn("graph TD;", texts)
        self.assertIn("A-->B;", texts)

    def test_escapes_special_characters(self):
        _, doc, _ = self._build("小于 < 与 & 号。\n")
        self.assertIn("小于 < 与 & 号。", "".join(self._texts(doc)))
        ET.fromstring(
            zipfile.ZipFile(io.BytesIO(build_docx("a < b\n", self.root)[0]))
            .read("word/document.xml"))

    def test_empty_document_is_valid(self):
        data, stats = build_docx("", self.root)
        z = zipfile.ZipFile(io.BytesIO(data))
        ET.fromstring(z.read("word/document.xml"))
        self.assertEqual(stats.paragraphs, 0)

    def test_write_docx_and_image_count(self):
        (self.root / "pic.png").write_bytes(PNG)
        target = self.root / "out.docx"
        stats = write_docx("![图](pic.png)\n", target, self.root, "导出")
        self.assertGreater(target.stat().st_size, 0)
        self.assertEqual(stats.images, 1)
        self.assertEqual(image_count("![图](pic.png)\n", self.root), 1)
        self.assertEqual(image_count("![图](nope.png)\n", self.root), 0)


if __name__ == "__main__":
    unittest.main()

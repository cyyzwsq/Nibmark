# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
"""离屏验证源码区语法高亮：主题配色、围栏代码块跨行、关闭后清空。"""
import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtGui import QColor, QFont, QTextDocument  # noqa: E402
from PyQt6.QtWidgets import QApplication  # noqa: E402

from nibmark.highlight import MarkdownHighlighter, build_formats  # noqa: E402
from nibmark.themes import THEMES  # noqa: E402


def _color(name):
    return QColor(name).name()


class HighlighterTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def _build(self, text, theme=None):
        doc = QTextDocument()
        doc.setPlainText(text)
        hl = MarkdownHighlighter(doc, theme or THEMES["default"])
        hl.rehighlight()
        return doc, hl

    @staticmethod
    def _ranges(doc, line):
        block = doc.findBlockByNumber(line)
        return [(r.start, r.length, r.format) for r in block.layout().formats()]

    @staticmethod
    def _at(doc, line, column):
        """取覆盖指定列的格式（同一位置可能叠加多种格式，取最后一个）。"""
        found = [fmt for start, length, fmt in HighlighterTests._ranges(doc, line)
                 if start <= column < start + length]
        return found[-1] if found else None

    def test_heading_uses_theme_accent_and_bold(self):
        doc, _ = self._build("# 标题")
        fmt = self._at(doc, 0, 0)
        self.assertIsNotNone(fmt)
        self.assertEqual(_color(fmt.foreground().color().name()),
                         _color(THEMES["default"]["accent"]))
        self.assertEqual(fmt.fontWeight(), QFont.Weight.Bold)

    def test_fenced_block_colors_body_and_closing_fence(self):
        theme = THEMES["default"]
        doc, _ = self._build("```python\nprint(1)\n```\n正文")
        body = self._at(doc, 1, 0)
        self.assertIsNotNone(body)
        self.assertEqual(_color(body.background().color().name()),
                         _color(theme["code_bg"]))
        fence = self._at(doc, 2, 0)
        self.assertEqual(_color(fence.foreground().color().name()),
                         _color(theme["sub"]))
        self.assertEqual(self._ranges(doc, 3), [])       # 围栏结束后恢复普通文本

    def test_tilde_fence_also_closes(self):
        doc, _ = self._build("~~~\ncode\n~~~\n正常")
        self.assertIsNotNone(self._at(doc, 1, 0))
        self.assertEqual(self._ranges(doc, 3), [])

    def test_blank_line_inside_fence_keeps_code_state(self):
        theme = THEMES["default"]
        doc, _ = self._build("```\n\ncode\n```\n正文")
        body = self._at(doc, 2, 0)
        self.assertIsNotNone(body)
        self.assertEqual(_color(body.background().color().name()),
                         _color(theme["code_bg"]))
        self.assertEqual(self._ranges(doc, 4), [])

    def test_inline_code_bold_and_link(self):
        theme = THEMES["default"]
        text = "前 **粗体** 与 `code` 和 [链接](https://example.com)"
        doc, _ = self._build(text)
        bold_col = text.index("粗") + 3
        self.assertEqual(self._at(doc, 0, bold_col).fontWeight(), QFont.Weight.Bold)
        code_col = text.index("`code`") + 1
        code_fmt = self._at(doc, 0, code_col)
        self.assertEqual(_color(code_fmt.foreground().color().name()),
                         _color(theme["code_fg"]))
        self.assertIn("Consolas", code_fmt.fontFamilies())
        link_col = text.index("[链接]") + 1
        link_fmt = self._at(doc, 0, link_col)
        self.assertTrue(link_fmt.fontUnderline())
        self.assertEqual(_color(link_fmt.foreground().color().name()),
                         _color(theme["accent"]))

    def test_italic_does_not_leak_into_bold(self):
        doc, _ = self._build("**粗体**")
        fmt = self._at(doc, 0, 2)
        self.assertFalse(fmt.fontItalic())

    def test_italic_works_next_to_chinese_and_not_in_snake_case(self):
        doc, _ = self._build("中文_强调_文字")
        self.assertTrue(self._at(doc, 0, 3).fontItalic())
        doc, _ = self._build("foo_bar_baz")
        self.assertIsNone(self._at(doc, 0, 4))

    def test_task_item_marks_done_line(self):
        doc, _ = self._build("- [x] 已完成")
        fmt = self._at(doc, 0, 7)
        self.assertTrue(fmt.fontStrikeOut())

    def test_rule_and_quote_get_their_formats(self):
        doc, _ = self._build("---")
        self.assertIsNotNone(self._at(doc, 0, 0))
        doc, _ = self._build("> 引用")
        self.assertEqual(_color(self._at(doc, 0, 0).foreground().color().name()),
                         _color(THEMES["default"]["quote_fg"]))

    def test_theme_switch_recolors(self):
        doc, hl = self._build("# 标题")
        hl.set_theme(THEMES["dracula"])
        fmt = self._at(doc, 0, 0)
        self.assertEqual(_color(fmt.foreground().color().name()),
                         _color(THEMES["dracula"]["accent"]))

    def test_disable_clears_existing_formats(self):
        doc, hl = self._build("# 标题")
        self.assertTrue(self._ranges(doc, 0))
        hl.set_enabled(False)
        self.assertEqual(self._ranges(doc, 0), [])
        hl.set_enabled(True)
        self.assertTrue(self._ranges(doc, 0))

    def test_build_formats_tolerates_empty_theme(self):
        formats = build_formats({})
        self.assertTrue(formats["heading"].fontWeight() == QFont.Weight.Bold)
        self.assertIn("inline_code", formats)

    def test_nested_fence_inside_quote_still_closes(self):
        doc, _ = self._build("> ```\n> code\n> ```\n正文")
        # 引用行里的围栏按围栏规则处理，正文不受影响
        self.assertEqual(self._ranges(doc, 3), [])


if __name__ == "__main__":
    unittest.main()

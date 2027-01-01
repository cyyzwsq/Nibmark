# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
"""HTML → Markdown：网页富文本粘贴的核心转换规则。"""
import unittest

from nibmark.htmlmd import html_to_markdown


class HtmlToMarkdownTests(unittest.TestCase):
    def test_paragraph_and_inline_emphasis(self):
        html = "<p>Hello <strong>world</strong> and <em>you</em></p>"
        self.assertEqual(html_to_markdown(html), "Hello **world** and *you*")

    def test_link_keeps_href_and_text(self):
        html = '<p>见 <a href="https://example.com/doc">文档</a></p>'
        self.assertEqual(html_to_markdown(html), "见 [文档](https://example.com/doc)")

    def test_javascript_link_degrades_to_text(self):
        html = '<a href="javascript:alert(1)">点我</a>'
        self.assertEqual(html_to_markdown(html), "点我")

    def test_headings_map_to_hashes(self):
        html = "<h1>标题一</h1><h3>小节</h3>"
        self.assertEqual(html_to_markdown(html), "# 标题一\n\n### 小节")

    def test_unordered_and_ordered_lists(self):
        html = "<ul><li>苹果</li><li>香蕉</li></ul>"
        self.assertEqual(html_to_markdown(html), "- 苹果\n- 香蕉")
        html = "<ol><li>第一步</li><li>第二步</li></ol>"
        self.assertEqual(html_to_markdown(html), "1. 第一步\n2. 第二步")

    def test_nested_list_is_indented(self):
        html = "<ul><li>外层<ul><li>内层</li></ul></li></ul>"
        self.assertEqual(html_to_markdown(html), "- 外层\n  - 内层")

    def test_code_block_keeps_language_and_body(self):
        html = ('<pre class="language-python"><code>def f():\n    return 1</code></pre>')
        md = html_to_markdown(html)
        self.assertTrue(md.startswith("```python"))
        self.assertIn("return 1", md)

    def test_inline_code_uses_backticks(self):
        self.assertEqual(html_to_markdown("<p>用 <code>pip install</code> 装</p>"),
                         "用 `pip install` 装")

    def test_table_becomes_gfm(self):
        html = ("<table><thead><tr><th>名称</th><th>值</th></tr></thead>"
                "<tbody><tr><td>a</td><td>1</td></tr></tbody></table>")
        self.assertEqual(html_to_markdown(html), "| 名称 | 值 |\n| --- | --- |\n| a | 1 |")

    def test_pipe_in_cell_is_escaped(self):
        html = "<table><tr><th>a|b</th></tr><tr><td>c</td></tr></table>"
        self.assertIn(r"a\|b", html_to_markdown(html))

    def test_blockquote_prefixed(self):
        self.assertEqual(html_to_markdown("<blockquote><p>引用</p></blockquote>"),
                         "> 引用")

    def test_image_keeps_src_and_alt(self):
        self.assertEqual(
            html_to_markdown('<img src="a.png" alt="示意图">'), "![示意图](a.png)")

    def test_script_and_style_are_dropped(self):
        html = ("<div><script>alert(1)</script><style>p{color:red}</style>"
                "<p>正文</p></div>")
        self.assertEqual(html_to_markdown(html), "正文")

    def test_whitespace_and_nbsp_collapsed(self):
        self.assertEqual(html_to_markdown("<p>a\n   b\u00a0c</p>"), "a b c")

    def test_line_break_kept_inside_paragraph(self):
        self.assertEqual(html_to_markdown("<p>第一行<br>第二行</p>"), "第一行\n第二行")

    def test_unknown_tags_are_transparent(self):
        self.assertEqual(html_to_markdown("<custom-tag>文字</custom-tag>"), "文字")

    def test_empty_input_returns_empty(self):
        self.assertEqual(html_to_markdown(""), "")
        self.assertEqual(html_to_markdown("   "), "")

    def test_broken_html_falls_back_to_empty(self):
        self.assertEqual(html_to_markdown("<p>未闭合"), "未闭合")


if __name__ == "__main__":
    unittest.main()

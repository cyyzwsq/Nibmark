# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
"""front matter 识别：预览不再把开头的元信息当成一条分割线。"""
import unittest

from nibmark.render import (
    front_matter_html,
    heading_lines,
    render_markdown,
    split_front_matter,
)

FM_DOC = "---\ntitle: 我的笔记\ntags: [a, b]\n---\n\n# 正文标题\n\n段落\n"


class FrontMatterSplitTests(unittest.TestCase):
    def test_split_returns_meta_and_body(self):
        meta, body = split_front_matter(FM_DOC)
        self.assertIn("title: 我的笔记", meta)
        self.assertTrue(body.startswith("\n# 正文标题"))

    def test_plain_document_untouched(self):
        meta, body = split_front_matter("# 只有标题\n")
        self.assertEqual(meta, "")
        self.assertEqual(body, "# 只有标题\n")

    def test_horizontal_rule_at_top_is_not_front_matter(self):
        # 只有分隔线、没有 key: value 时不能误判
        text = "---\n普通段落\n---\n"
        meta, body = split_front_matter(text)
        self.assertEqual(meta, "")
        self.assertEqual(body, text)

    def test_unclosed_block_is_not_front_matter(self):
        meta, _ = split_front_matter("---\ntitle: x\n没有收尾\n")
        self.assertEqual(meta, "")


class FrontMatterRenderTests(unittest.TestCase):
    def test_meta_becomes_card_not_hr(self):
        html, _ = render_markdown(FM_DOC)
        self.assertIn('class="frontmatter"', html)
        self.assertIn("title: 我的笔记", html)
        self.assertNotIn("<hr", html.split("正文标题")[0])

    def test_toc_only_contains_real_headings(self):
        _, toc = render_markdown(FM_DOC)
        titles = [name for _, name, _ in toc]
        self.assertEqual(titles, ["正文标题"])

    def test_heading_lines_skip_front_matter(self):
        # 收尾的 --- 不能被当成 setext 标题；行号要落在正文标题那一行
        lines = heading_lines(FM_DOC)
        self.assertEqual(len(lines), 1)
        level, text, line_no = lines[0]
        self.assertEqual((level, text), (1, "正文标题"))
        self.assertEqual(line_no, FM_DOC.split("\n").index("# 正文标题") + 1)

    def test_front_matter_html_escapes_content(self):
        html = front_matter_html("key: <script>")
        self.assertIn("&lt;script&gt;", html)


if __name__ == "__main__":
    unittest.main()

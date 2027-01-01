# SPDX-License-Identifier: GPL-3.0-or-later
import unittest

from nibmark.render import (
    _code_html,
    heading_lines,
    inline_katex_css,
    inline_local_images,
    page_html,
    render_markdown,
    sanitize_html,
    standalone_page_html,
)
from nibmark.themes import THEMES


class RenderSafetyTests(unittest.TestCase):
    def test_crlf_fenced_code_is_highlighted(self):
        fence = chr(96) * 3
        text = f"{fence}python\r\nprint(1)\r\n{fence}\r\n"
        body, _ = render_markdown(text)
        self.assertIn('class="code-wrap"', body)

    def test_script_and_event_handlers_are_removed(self):
        body = sanitize_html(
            '<script>alert(1)</script>'
            '<img src="javascript:alert(1)" onerror="alert(1)">'
            '<button onclick="alert(1)">click</button>'
        )
        self.assertNotIn("<script", body.lower())
        self.assertNotIn("javascript:", body.lower())
        self.assertNotIn("onclick", body.lower())
        self.assertNotIn("<button", body.lower())

    def test_dangerous_links_and_file_urls_are_removed(self):
        body = sanitize_html(
            '<a href="javascript:alert(1)">bad</a>'
            '<img src="file:///C:/Windows/win.ini">'
        )
        self.assertNotIn("javascript:", body.lower())
        self.assertNotIn("file:", body.lower())

    def test_table_attributes_and_classes_survive(self):
        body = sanitize_html(
            '<table><tr><th colspan="2" class="h">标题</th></tr></table>'
        )
        self.assertIn('colspan="2"', body)
        self.assertIn('class="h"', body)

    def test_image_data_uri_is_allowed_but_script_data_is_not(self):
        ok = sanitize_html('<img src="data:image/png;base64,AAAA">')
        bad = sanitize_html('<a href="data:text/html,<script>">x</a>')
        self.assertIn("data:image/png", ok)
        self.assertNotIn("data:text/html", bad)


class MathAndCodeTests(unittest.TestCase):
    def test_block_math_forms(self):
        for src in ("$$\nx^2\n$$", "\\[\nx^2\n\\]"):
            body, _ = render_markdown(src)
            self.assertIn('class="math-block"', body)
            self.assertIn("x^2", body)

    def test_inline_math_forms(self):
        body, _ = render_markdown("行内 $a^2$ 与 \\(b^2\\) 两种写法")
        self.assertEqual(body.count('class="math-inline"'), 2)

    def test_math_inside_inline_code_is_left_alone(self):
        body, _ = render_markdown("`a $x$ b` and $y^2$")
        self.assertIn("<code>a $x$ b</code>", body)
        self.assertEqual(body.count('class="math-inline"'), 1)

    def test_placeholder_never_leaks_into_paragraph(self):
        body, _ = render_markdown("```python\nprint(1)\n```")
        self.assertNotIn("@@CB", body)
        self.assertNotIn("<p><div", body)

    def test_mermaid_fence_becomes_mermaid_div(self):
        body, _ = render_markdown("```mermaid\ngraph TD; A-->B;\n```")
        self.assertIn('<div class="mermaid">', body)
        self.assertIn("A--&gt;B", body)

    def test_code_lang_badge_and_alias(self):
        body, _ = render_markdown("```py\nprint(1)\n```")
        self.assertIn('<span class="code-lang">py</span>', body)
        self.assertIn('class="highlight"', body)

    def test_unknown_language_falls_back_to_plain(self):
        body, _ = render_markdown("```nosuchlang\nhello\n```")
        self.assertIn("hello", body)


class OutlineTests(unittest.TestCase):
    def test_nested_headings_become_flat_outline(self):
        _, toc = render_markdown("# 一\n\n## 一点一\n\n### 更深\n\n## 一点二\n")
        self.assertEqual([(lv, t) for lv, t, _ in toc],
                         [(1, "一"), (2, "一点一"), (3, "更深"), (2, "一点二")])
        self.assertTrue(all(anchor for _, _, anchor in toc))

    def test_no_headings_gives_empty_outline(self):
        _, toc = render_markdown("只有正文，没有标题。")
        self.assertEqual(toc, [])


class SanitizeTextTests(unittest.TestCase):
    def test_plain_text_is_escaped(self):
        body = sanitize_html("<p>a &lt; b</p>")
        self.assertIn("a &lt; b", body)

    def test_unclosed_blocked_tag_does_not_swallow_rest(self):
        body = sanitize_html("<p>keep</p><script>bad")
        self.assertIn("keep", body)
        self.assertNotIn("bad", body)


class RegressionPipelineTests(unittest.TestCase):
    def test_literal_placeholder_text_is_not_replaced(self):
        text = "正文里写了 @@CB0@@ 这个字符串\n\n```python\nprint(1)\n```"
        body, _ = render_markdown(text)
        self.assertIn("@@CB0@@", body)
        self.assertEqual(body.count('class="code-wrap"'), 1)

    def test_tilde_fence_is_highlighted_like_backticks(self):
        body, _ = render_markdown("~~~python\nprint(1)\n~~~")
        self.assertIn('class="code-wrap"', body)
        self.assertIn('class="highlight"', body)

    def test_currency_dollar_is_not_treated_as_math(self):
        body, _ = render_markdown("价格是 $5 和 $10 美元")
        self.assertNotIn("math-inline", body)
        self.assertIn("$5 和 $10", body)

    def test_real_inline_math_still_works_next_to_currency(self):
        body, _ = render_markdown("单价 $5，公式 $a+b$ 或 \\(x+y\\)")
        self.assertEqual(body.count('class="math-inline"'), 2)

    def test_tab_inside_javascript_scheme_is_blocked(self):
        body = sanitize_html('<a href="java\tscript:alert(1)">x</a>')
        self.assertNotIn("href", body.lower())

    def test_svg_data_uri_blocked_but_png_kept(self):
        svg = sanitize_html('<img src="data:image/svg+xml;base64,AAAA">')
        png = sanitize_html('<img src="data:image/png;base64,AAAA">')
        self.assertNotIn("src=", svg)
        self.assertIn('src="data:image/png;base64,AAAA"', png)

    def test_double_backtick_code_protects_inner_dollar_and_backtick(self):
        body, _ = render_markdown("``a `b` $x$`` and $y$")
        self.assertIn("<code>a `b` $x$</code>", body)
        self.assertEqual(body.count('class="math-inline"'), 1)

    def test_heading_id_survives_sanitizer_for_anchor_jump(self):
        body, toc = render_markdown("# 你好世界")
        self.assertTrue(toc)
        self.assertIn(f'id="{toc[0][2]}"', body)

    def test_code_highlight_lru_cache_hits_on_unchanged_block(self):
        _code_html.cache_clear()
        src = "```python\nx = 42\nprint(x)\n```"
        render_markdown(src)
        hits_before = _code_html.cache_info().hits
        render_markdown(src + "\n\n改了别的段落")
        self.assertGreater(_code_html.cache_info().hits, hits_before)


class PreviewWidthTests(unittest.TestCase):
    """预览宽度只改屏幕版心，不能影响打印 / 导出。"""

    def setUp(self):
        self.assets = {"katex_css": "k.css", "katex_js": "k.js",
                       "mermaid_js": "m.js"}

    def _html(self, width):
        return page_html("<p>x</p>", THEMES["default"], self.assets,
                         content_width=width)

    def test_screen_width_override(self):
        html = self._html(680)
        self.assertIn("@media screen{article{max-width:680px;}}", html)
        self.assertIn("@media print", html)

    def test_full_width_uses_none(self):
        html = self._html(0)
        self.assertIn("@media screen{article{max-width:none;}}", html)

    def test_default_has_no_width_override(self):
        html = page_html("<p>x</p>", THEMES["default"], self.assets)
        self.assertNotIn("@media screen{article{max-width:", html)

    def test_invalid_width_is_ignored(self):
        html = page_html("<p>x</p>", THEMES["default"], self.assets,
                         content_width="wide")
        self.assertNotIn("@media screen{article{max-width:", html)


class StandaloneExportTests(unittest.TestCase):
    def test_export_inlines_scripts_styles_and_fonts(self):
        body, _ = render_markdown("# 标题\n\n$a^2$\n\n```mermaid\ngraph TD; A-->B;\n```\n")
        doc = standalone_page_html(body, THEMES["default"])
        self.assertNotIn("file://", doc)
        self.assertNotIn("fonts/", doc)
        self.assertNotIn('src="http', doc)
        self.assertIn("data:font/woff2;base64,", doc)
        self.assertEqual(doc.count("<script>"), 3)
        self.assertIn('class="math-inline"', doc)

    def test_export_escapes_closing_script_sequence(self):
        body, _ = render_markdown("正文")
        doc = standalone_page_html(body, THEMES["default"])
        self.assertEqual(doc.count("</script>"), 3)

    def test_missing_font_format_is_dropped_not_left_dangling(self):
        css = ('@font-face{src:url(fonts/A.woff2) format("woff2"),'
               'url(fonts/A.woff) format("woff")}')
        out = inline_katex_css(css, __import__("pathlib").Path("no-such-dir"))
        self.assertNotIn("fonts/", out)

    def test_missing_offline_libs_raises_for_caller_fallback(self):
        body, _ = render_markdown("正文")
        with self.assertRaises(OSError):
            standalone_page_html(body, THEMES["default"], libs_dir="no-such-dir")

    def test_local_images_are_inlined_and_remote_images_are_left_alone(self):
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "a.png").write_bytes(b"\x89PNG\r\n")
            body = ('<p><img src="a.png"><img src="https://example.com/x.png">'
                    '<img src="data:image/png;base64,AAAA"></p>')
            out, count, skipped = inline_local_images(body, tmp)
            self.assertEqual(count, 1)
            self.assertEqual(skipped, 2)
            self.assertIn("data:image/png;base64,", out)
            self.assertIn('src="https://example.com/x.png"', out)
            self.assertIn('src="data:image/png;base64,AAAA"', out)

    def test_missing_and_oversized_images_are_left_as_original_src(self):
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "big.png").write_bytes(b"x" * 9)
            body = '<img src="missing.png"><img src="big.png">'
            out, count, skipped = inline_local_images(body, tmp, max_bytes=8)
            self.assertEqual((count, skipped), (0, 2))
            self.assertIn('src="missing.png"', out)
            self.assertIn('src="big.png"', out)


class HeadingLineTests(unittest.TestCase):
    """大纲跳源码依赖 heading_lines 的行号，必须与 toc 一一对上。"""

    def test_atx_headings_report_source_lines(self):
        src = "# 一级\n\n正文\n\n## 二级\n\n### 三级\n"
        self.assertEqual(
            [(lv, t, ln) for lv, t, ln in heading_lines(src)],
            [(1, "一级", 1), (2, "二级", 5), (3, "三级", 7)],
        )

    def test_fenced_and_indented_code_are_skipped(self):
        fence = chr(96) * 3
        src = (f"# 真标题\n\n{fence}bash\n# 注释不是标题\n{fence}\n\n"
               "    # 缩进代码也不是\n")
        self.assertEqual([t for _, t, _ in heading_lines(src)], ["真标题"])

    def test_setext_headings_are_counted(self):
        src = "大标题\n===\n\n小标题\n---\n\n正文\n"
        self.assertEqual([(lv, t) for lv, t, _ in heading_lines(src)],
                         [(1, "大标题"), (2, "小标题")])

    def test_trailing_hashes_and_empty_heading(self):
        src = "## 带井号 ##\n\n#\n\n#正常\n"
        self.assertEqual([t for _, t, _ in heading_lines(src)],
                         ["带井号", "", "正常"])

    def test_line_numbers_match_toc_order_for_sample(self):
        src = ("# 一\n\n## 一甲\n\n正文\n\n## 一乙\n\n正文\n\n"
               "# 二\n\n### 二甲\n\n正文\n")
        _, toc = render_markdown(src)
        heads = heading_lines(src)
        self.assertEqual(len(heads), len(toc))
        self.assertEqual([t for _, t, _ in heads], [t for _, t, _ in toc])


if __name__ == "__main__":
    unittest.main()

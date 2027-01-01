# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
"""规模基线：10 万字上下的大文档不能让渲染、大纲、定位慢到卡手。

报告里 R5 提到"没有性能基线"，这里不追求精确 benchmark（机器差异太大），
只钉一条很松的上限：一旦哪天改出 O(n²) 的写法，耗时会被放大到秒级，
这条用例就会失败。阈值故意给得宽松，避免在慢机器上误报。
"""
import os
import sys
import time
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from nibmark.locate import SourceIndex  # noqa: E402
from nibmark.render import heading_lines, render_markdown  # noqa: E402

# 100 段 × 25 行，约 10 万汉字量级
SECTIONS = 100
PARAS_PER_SECTION = 13
SENTENCE = "这是一段用来压测的正文，包含**加粗**、`行内代码` 和一个 [链接](https://example.com)。"


def build_doc():
    lines = []
    for i in range(SECTIONS):
        lines.append(f"## 第 {i + 1} 节 标题{i + 1}")
        lines.append("")
        for j in range(PARAS_PER_SECTION):
            lines.append(f"段落 {i + 1}-{j + 1}：{SENTENCE}")
            lines.append("")
        lines.append("- 列表项 A")
        lines.append("- 列表项 B")
        lines.append("")
        lines.append("```python")
        lines.append("def demo(n):")
        lines.append("    return n * 2")
        lines.append("```")
        lines.append("")
    return "\n".join(lines)


class ScaleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.doc = build_doc()
        cls.char_count = len(cls.doc)

    def test_document_is_actually_large(self):
        self.assertGreater(self.char_count, 90000)

    def test_render_large_document_under_seconds(self):
        start = time.perf_counter()
        html, toc = render_markdown(self.doc)
        elapsed = time.perf_counter() - start
        self.assertIn("<h2", html)
        self.assertEqual(len(toc), SECTIONS)
        self.assertLess(elapsed, 3.0, f"渲染 {self.char_count} 字花了 {elapsed:.2f}s")

    def test_heading_scan_matches_toc(self):
        start = time.perf_counter()
        lines = heading_lines(self.doc)
        elapsed = time.perf_counter() - start
        self.assertEqual(len(lines), SECTIONS)
        self.assertLess(elapsed, 1.5, f"标题扫描花了 {elapsed:.2f}s")

    def test_source_index_build_and_lookup(self):
        start = time.perf_counter()
        idx = SourceIndex(self.doc)
        build_elapsed = time.perf_counter() - start
        self.assertLess(build_elapsed, 1.5, f"建索引花了 {build_elapsed:.2f}s")

        start = time.perf_counter()
        hit = idx.find("段落 100-5")
        lookup_elapsed = (time.perf_counter() - start) * 1000
        self.assertIsNotNone(hit)
        self.assertLess(lookup_elapsed, 200, f"单次定位花了 {lookup_elapsed:.0f}ms")

    def test_repeated_lookup_stays_cheap(self):
        idx = SourceIndex(self.doc)
        start = time.perf_counter()
        for i in range(20):
            idx.find(f"段落 {i + 1}-1")
        elapsed = (time.perf_counter() - start) * 1000
        self.assertLess(elapsed / 20, 200, "重复定位平均耗时过高")


if __name__ == "__main__":
    unittest.main()

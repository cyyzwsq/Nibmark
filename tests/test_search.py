# SPDX-License-Identifier: GPL-3.0-or-later
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from nibmark.search import (  # noqa: E402
    MAX_HITS,
    build_pattern,
    excerpt,
    iter_documents,
    relative_label,
    search_folder,
)


class TempTreeCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def write(self, rel, text):
        p = self.root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
        return p


class PatternTests(unittest.TestCase):
    def test_literal_is_case_insensitive_by_default(self):
        rx = build_pattern("Hello")
        self.assertTrue(rx.search("say hello there"))

    def test_case_sensitive_mode(self):
        rx = build_pattern("Hello", case_sensitive=True)
        self.assertFalse(rx.search("say hello there"))
        self.assertTrue(rx.search("Hello!"))

    def test_special_characters_are_escaped(self):
        rx = build_pattern("a.b*c")
        self.assertTrue(rx.search("x a.b*c y"))
        self.assertFalse(rx.search("axbbc"))

    def test_whole_word_ignores_english_substring(self):
        rx = build_pattern("cat", whole_word=True)
        self.assertFalse(rx.search("concatenate"))
        self.assertTrue(rx.search("a cat, and a cat."))

    def test_whole_word_keeps_chinese_contiguous(self):
        rx = build_pattern("笔锋", whole_word=True)
        self.assertTrue(rx.search("中文可叫「笔锋」。"))

    def test_regex_mode_uses_raw_expression(self):
        rx = build_pattern(r"\bTODO\b", regex=True)
        self.assertTrue(rx.search("TODO: 写文档"))
        self.assertFalse(rx.search("TODOS"))

    def test_invalid_regex_raises_readable_error(self):
        with self.assertRaises(ValueError) as ctx:
            build_pattern("(unclosed", regex=True)
        self.assertIn("正则表达式", str(ctx.exception))

    def test_empty_query_rejected(self):
        with self.assertRaises(ValueError):
            build_pattern("")


class FolderSearchTests(TempTreeCase):
    def test_hits_carry_line_and_column(self):
        self.write("a.md", "# 标题\n\n第二行有 关键词 啊\n再来一次 关键词\n")
        res = search_folder(self.root, "关键词")
        self.assertEqual(len(res.hits), 2)
        first, second = res.hits
        self.assertEqual((first.line, first.column), (3, 6))
        self.assertEqual((second.line, second.column), (4, 6))
        self.assertTrue(first.path.endswith("a.md"))
        self.assertIn("关键词", first.text)
        self.assertEqual(first.text[first.start:first.end], "关键词")

    def test_cancel_callback_stops_search(self):
        self.write("a.md", "needle\n")
        res = search_folder(self.root, "needle", cancel=lambda: True)
        self.assertEqual(res.hits, [])
        self.assertEqual(res.files_scanned, 0)

    def test_only_markdown_and_text_files(self):
        self.write("a.md", "needle")
        self.write("b.txt", "needle")
        self.write("c.markdown", "needle")
        self.write("d.py", "needle")
        self.write("e.png", "needle")
        res = search_folder(self.root, "needle")
        names = sorted(Path(h.path).name for h in res.hits)
        self.assertEqual(names, ["a.md", "b.txt", "c.markdown"])
        self.assertEqual(res.files_scanned, 3)

    def test_hidden_and_dependency_dirs_are_skipped(self):
        self.write("keep.md", "needle")
        self.write(".git/config.md", "needle")
        self.write("node_modules/pkg/readme.md", "needle")
        self.write(".obsidian/workspace.md", "needle")
        res = search_folder(self.root, "needle")
        self.assertEqual([Path(h.path).name for h in res.hits], ["keep.md"])

    def test_binary_content_is_skipped(self):
        p = self.root / "fake.md"
        p.write_bytes(b"needle\0\0\0needle")
        res = search_folder(self.root, "needle")
        self.assertEqual(res.hits, [])
        self.assertEqual(res.files_skipped, 1)

    def test_truncates_at_hit_cap(self):
        self.write("big.md", "hit\n" * (MAX_HITS + 25))
        res = search_folder(self.root, "hit")
        self.assertEqual(len(res.hits), MAX_HITS)
        self.assertTrue(res.truncated)

    def test_zero_width_regex_does_not_hang(self):
        self.write("a.md", "one\ntwo\n")
        res = search_folder(self.root, "^", regex=True)
        self.assertEqual(len(res.hits), 2)
        self.assertEqual([h.line for h in res.hits], [1, 2])

    def test_missing_folder_returns_empty_result(self):
        res = search_folder(self.root / "nope", "x")
        self.assertEqual(res.hits, [])
        self.assertEqual(res.files_scanned, 0)

    def test_crlf_line_numbers_stay_correct(self):
        (self.root / "win.md").write_bytes("第一行\r\n第二行 needle\r\n".encode("utf-8"))
        res = search_folder(self.root, "needle")
        self.assertEqual([(h.line, h.column) for h in res.hits], [(2, 5)])

    def test_results_sorted_by_path_then_line(self):
        self.write("b.md", "x\nx\n")
        self.write("a.md", "x\n")
        res = search_folder(self.root, "x")
        self.assertEqual([Path(h.path).name for h in res.hits], ["a.md", "b.md", "b.md"])
        self.assertEqual([h.line for h in res.hits], [1, 1, 2])


class HelperTests(TempTreeCase):
    def test_iter_documents_skips_big_files(self):
        self.write("small.md", "a" * 10)
        self.write("big.md", "a" * 5000)
        names = [p.name for p in iter_documents(self.root, max_bytes=1000)]
        self.assertEqual(names, ["small.md"])

    def test_relative_label(self):
        p = self.write("docs/a.md", "x")
        self.assertEqual(relative_label(p, self.root), "docs/a.md")
        self.assertEqual(relative_label("/other/a.md", self.root), "a.md")

    def test_excerpt_marks_match_and_trims_long_lines(self):
        line = "前" * 100 + "needle" + "后" * 100
        self.write("a.md", line)
        hit = search_folder(self.root, "needle").hits[0]
        text = excerpt(hit, width=10)
        self.assertIn("「needle」", text)
        self.assertTrue(text.startswith("…"))
        self.assertTrue(text.endswith("…"))
        self.assertLess(len(text), 40)


if __name__ == "__main__":
    unittest.main()

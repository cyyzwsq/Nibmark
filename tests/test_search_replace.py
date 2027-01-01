# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
"""文件夹级替换：先出计划、再写盘、可撤销，且不破坏原文件编码。"""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from nibmark.search import (  # noqa: E402
    replace_in_folder,
    undo_replace,
    write_replace_plans,
)


class ReplaceCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def write(self, rel, text, encoding="utf-8"):
        p = self.root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding=encoding)
        return p

    def run_replace(self, query, replacement, **kwargs):
        return replace_in_folder(self.root, query, replacement, **kwargs)


class LiteralReplaceTests(ReplaceCase):
    def test_plan_reports_files_and_counts(self):
        self.write("a.md", "nibmark 与 nibmark 都出现在这里")
        self.write("sub/b.md", "只有一处 nibmark")
        plan = self.run_replace("nibmark", "笔锋")
        self.assertEqual(len(plan.plans), 2)
        self.assertEqual(plan.total, 3)
        counts = {Path(p.path).name: p.count for p in plan.plans}
        self.assertEqual(counts, {"a.md": 2, "b.md": 1})
        # 计划阶段不写盘
        self.assertIn("nibmark", (self.root / "a.md").read_text(encoding="utf-8"))

    def test_write_then_undo_restores_text(self):
        path = self.write("a.md", "旧词 旧词")
        plan = self.run_replace("旧词", "新词")
        write_replace_plans(plan.plans)
        self.assertEqual(path.read_text(encoding="utf-8"), "新词 新词")
        self.assertEqual(undo_replace(plan.plans), 1)
        self.assertEqual(path.read_text(encoding="utf-8"), "旧词 旧词")

    def test_empty_replacement_deletes_text(self):
        path = self.write("a.md", "保留(删除我)保留")
        plan = self.run_replace("(删除我)", "")
        write_replace_plans(plan.plans)
        self.assertEqual(path.read_text(encoding="utf-8"), "保留保留")

    def test_case_insensitive_by_default(self):
        self.write("a.md", "Nibmark nibmark")
        self.assertEqual(self.run_replace("NIBMARK", "x").total, 2)
        self.assertEqual(
            self.run_replace("NIBMARK", "x", case_sensitive=True).total, 0)

    def test_whole_word_skips_partial_match(self):
        self.write("a.md", "nibmark nibmarks")
        plan = self.run_replace("nibmark", "x", whole_word=True)
        self.assertEqual(plan.total, 1)

    def test_replacement_is_literal_not_a_template(self):
        path = self.write("a.md", "cat")
        plan = self.run_replace("cat", r"\1 与 $1")
        write_replace_plans(plan.plans)
        self.assertEqual(path.read_text(encoding="utf-8"), r"\1 与 $1")


class RegexReplaceTests(ReplaceCase):
    def test_group_reference_expands(self):
        path = self.write("a.md", "第 12 页，第 7 页")
        plan = self.run_replace(r"第 (\d+) 页", r"page \1", regex=True)
        write_replace_plans(plan.plans)
        self.assertEqual(path.read_text(encoding="utf-8"), "page 12，page 7")

    def test_invalid_group_reference_is_reported_not_written(self):
        path = self.write("a.md", "第 12 页")
        plan = self.run_replace(r"第 (\d+) 页", r"page \9", regex=True)
        self.assertEqual(plan.plans, [])
        self.assertTrue(plan.errors)
        self.assertEqual(path.read_text(encoding="utf-8"), "第 12 页")

    def test_zero_width_pattern_is_rejected(self):
        self.write("a.md", "abc")
        with self.assertRaises(ValueError):
            self.run_replace("^", "x", regex=True)
        with self.assertRaises(ValueError):
            self.run_replace("a*", "x", regex=True)

    def test_invalid_regex_raises_value_error(self):
        with self.assertRaises(ValueError):
            self.run_replace("(", "x", regex=True)


class EncodingTests(ReplaceCase):
    def test_utf8_bom_is_preserved(self):
        path = self.root / "bom.md"
        path.write_bytes("\ufeff旧词".encode("utf-8"))
        plan = self.run_replace("旧词", "新词")
        self.assertEqual(plan.plans[0].encoding, "utf-8-sig")
        write_replace_plans(plan.plans)
        raw = path.read_bytes()
        self.assertTrue(raw.startswith(b"\xef\xbb\xbf"))
        self.assertEqual(raw.decode("utf-8-sig"), "新词")

    def test_gb18030_file_stays_gb18030(self):
        path = self.root / "gb.md"
        path.write_bytes("中文旧词".encode("gb18030"))
        plan = self.run_replace("旧词", "新词")
        self.assertEqual(plan.plans[0].encoding, "gb18030")
        write_replace_plans(plan.plans)
        self.assertEqual(path.read_bytes().decode("gb18030"), "中文新词")

    def test_utf16_with_bom_round_trips(self):
        path = self.root / "u16.md"
        path.write_bytes("旧词".encode("utf-16"))
        plan = self.run_replace("旧词", "新词")
        write_replace_plans(plan.plans)
        self.assertEqual(path.read_bytes().decode("utf-16"), "新词")


class ScopeTests(ReplaceCase):
    def test_binary_and_hidden_dirs_are_skipped(self):
        self.write("keep.md", "旧词")
        (self.root / "raw.txt").write_bytes(b"\x00\x01" + "旧词".encode("utf-8"))
        self.write(".git/x.md", "旧词")
        plan = self.run_replace("旧词", "新词")
        self.assertEqual([Path(p.path).name for p in plan.plans], ["keep.md"])
        self.assertGreaterEqual(plan.files_skipped, 1)

    def test_missing_root_returns_empty_plan(self):
        plan = replace_in_folder(self.root / "不存在", "a", "b")
        self.assertEqual(plan.plans, [])
        self.assertEqual(plan.total, 0)

    def test_file_limit_marks_truncated(self):
        for i in range(5):
            self.write(f"f{i}.md", "旧词")
        plan = self.run_replace("旧词", "新词", max_files=2)
        self.assertTrue(plan.truncated)
        self.assertEqual(len(plan.plans), 2)

    def test_no_match_leaves_no_plans(self):
        self.write("a.md", "无关内容")
        plan = self.run_replace("找不到的词", "x")
        self.assertEqual(plan.plans, [])
        self.assertEqual(plan.files_scanned, 1)


if __name__ == "__main__":
    unittest.main()

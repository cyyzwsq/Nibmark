# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
"""版本历史：留快照、去重、限量、按时间倒序、差异摘要、清理。

用临时目录顶替 `%APPDATA%/Nibmark/history`，不碰真实用户数据。
"""
import os
import sys
import tempfile
import time
import unittest
from datetime import datetime, timedelta
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from nibmark import history  # noqa: E402


class HistoryCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.base = Path(self._tmp.name)
        self._old = history.history_root
        history.history_root = lambda: self.base / "history"
        self.doc = self.base / "笔记.md"
        self.doc.write_text("v0", encoding="utf-8")

    def tearDown(self):
        history.history_root = self._old
        self._tmp.cleanup()


class SnapshotTests(HistoryCase):
    def test_save_and_list_newest_first(self):
        history.save_snapshot(self.doc, "v1", when=datetime(2026, 1, 1, 10, 0, 0))
        history.save_snapshot(self.doc, "v2", when=datetime(2026, 1, 1, 11, 0, 0))
        snaps = history.list_snapshots(self.doc)
        self.assertEqual(len(snaps), 2)
        self.assertEqual(history.read_snapshot(snaps[0]), "v2")
        self.assertEqual(history.read_snapshot(snaps[1]), "v1")
        self.assertEqual(snaps[0].label, "2026-01-01 11:00:00")

    def test_identical_content_is_not_stored_twice(self):
        self.assertIsNotNone(history.save_snapshot(self.doc, "同一份"))
        self.assertIsNone(history.save_snapshot(self.doc, "同一份"))
        self.assertEqual(len(history.list_snapshots(self.doc)), 1)

    def test_limit_keeps_newest_only(self):
        for i in range(14):
            history.save_snapshot(self.doc, f"v{i}",
                                  when=datetime(2026, 1, 1, 10, 0, 0) + timedelta(minutes=i))
        snaps = history.list_snapshots(self.doc)
        self.assertEqual(len(snaps), history.LIMIT)
        self.assertEqual(history.read_snapshot(snaps[0]), "v13")
        self.assertEqual(history.read_snapshot(snaps[-1]), "v4")

    def test_oversized_document_is_skipped(self):
        huge = "x" * (history.MAX_SNAPSHOT_BYTES + 10)
        self.assertIsNone(history.save_snapshot(self.doc, huge))
        self.assertEqual(history.list_snapshots(self.doc), [])

    def test_different_paths_do_not_share_history(self):
        other = self.base / "另一篇.md"
        other.write_text("x", encoding="utf-8")
        history.save_snapshot(self.doc, "A")
        history.save_snapshot(other, "B")
        self.assertEqual(history.read_snapshot(history.list_snapshots(self.doc)[0]), "A")
        self.assertEqual(history.read_snapshot(history.list_snapshots(other)[0]), "B")

    def test_missing_folder_lists_empty(self):
        self.assertEqual(history.list_snapshots(self.base / "没见过.md"), [])

    def test_same_microsecond_gets_its_own_file(self):
        when = datetime(2026, 3, 3, 9, 0, 0)
        first = history.save_snapshot(self.doc, "第一份", when=when)
        second = history.save_snapshot(self.doc, "第二份", when=when)
        self.assertNotEqual(first, second)
        self.assertEqual(len(history.list_snapshots(self.doc)), 2)

    def test_key_is_stable_and_path_specific(self):
        self.assertEqual(history.key_for(self.doc), history.key_for(str(self.doc)))
        self.assertNotEqual(history.key_for(self.doc), history.key_for(self.base / "别的.md"))

    def test_total_size_counts_files(self):
        history.save_snapshot(self.doc, "abc")
        self.assertGreater(history.total_size(), 0)


class DiffTests(unittest.TestCase):
    def test_no_difference_is_reported_plainly(self):
        lines, added, removed = history.diff_lines("a\nb", "a\nb")
        self.assertEqual(lines, [])
        self.assertEqual(history.describe(lines, added, removed), "与当前文档完全一致")

    def test_added_and_removed_counts(self):
        lines, added, removed = history.diff_lines("a\nb\nc", "a\nc\nd")
        self.assertEqual((added, removed), (1, 1))
        self.assertTrue(any(line.startswith("+d") for line in lines))
        self.assertTrue(any(line.startswith("-b") for line in lines))
        self.assertIn("新增 1 行", history.describe(lines, added, removed))

    def test_headers_are_not_counted(self):
        lines, added, removed = history.diff_lines("", "新内容")
        self.assertEqual((added, removed), (1, 0))


class RowLabelTests(HistoryCase):
    """列表行文字：同一秒内的多份快照要能区分开。"""

    def _labels(self):
        from nibmark.history_dialog import row_labels
        return row_labels(history.list_snapshots(self.doc))

    def test_plain_when_seconds_differ(self):
        history.save_snapshot(self.doc, "v1", when=datetime(2026, 1, 1, 10, 0, 0))
        history.save_snapshot(self.doc, "v2", when=datetime(2026, 1, 1, 10, 0, 1))
        self.assertEqual(self._labels(), ["2026-01-01 10:00:01", "2026-01-01 10:00:00"])

    def test_same_second_falls_back_to_milliseconds(self):
        history.save_snapshot(self.doc, "v1", when=datetime(2026, 1, 1, 10, 0, 0, 100000))
        history.save_snapshot(self.doc, "v2", when=datetime(2026, 1, 1, 10, 0, 0, 800000))
        labels = self._labels()
        self.assertEqual(labels, ["2026-01-01 10:00:00.800", "2026-01-01 10:00:00.100"])


class CleanupTests(HistoryCase):
    def test_old_history_is_removed(self):
        path = history.save_snapshot(self.doc, "旧版本")
        old = time.time() - 400 * 86400
        os.utime(path, (old, old))
        self.assertEqual(history.cleanup_stale(keep_days=180), 1)
        self.assertEqual(history.list_snapshots(self.doc), [])

    def test_recent_history_is_kept(self):
        history.save_snapshot(self.doc, "新版本")
        self.assertEqual(history.cleanup_stale(keep_days=180), 0)
        self.assertEqual(len(history.list_snapshots(self.doc)), 1)


if __name__ == "__main__":
    unittest.main()

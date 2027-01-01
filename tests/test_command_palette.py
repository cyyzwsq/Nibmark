# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
import unittest

from PyQt6.QtWidgets import QApplication

from nibmark.command_palette import Command, CommandPalette, filter_commands


def _cmds():
    return [
        Command("打开文件", "Ctrl+O", lambda: None, "文件"),
        Command("打开文件夹", "Ctrl+Shift+E", lambda: None, "文件"),
        Command("导出 PDF", "Ctrl+P", lambda: None, "文件"),
        Command("加粗", "Ctrl+B", lambda: None, "格式"),
        Command("Default", "", lambda: None, "视图 / 主题"),
    ]


class FilterTests(unittest.TestCase):
    def test_empty_needle_keeps_order(self):
        cmds = _cmds()
        self.assertEqual(filter_commands(cmds, ""), cmds)

    def test_matches_title_and_shortcut_case_insensitive(self):
        self.assertEqual(filter_commands(_cmds(), "PDF")[0].title, "导出 PDF")
        self.assertEqual(filter_commands(_cmds(), "ctrl+shift+e")[0].title, "打开文件夹")

    def test_all_tokens_must_match(self):
        hits = filter_commands(_cmds(), "文件 pdf")
        self.assertEqual([c.title for c in hits], ["导出 PDF"])
        self.assertEqual(filter_commands(_cmds(), "文件 不存在"), [])

    def test_title_prefix_ranks_before_contains(self):
        hits = filter_commands(_cmds(), "打开文件")
        self.assertEqual([c.title for c in hits], ["打开文件", "打开文件夹"])

    def test_category_is_searchable(self):
        self.assertEqual([c.title for c in filter_commands(_cmds(), "主题")], ["Default"])


class PaletteTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_typing_filters_and_enter_runs(self):
        ran = []
        pal = CommandPalette()
        pal.set_commands([
            Command("打开文件", "Ctrl+O", lambda: ran.append("open"), "文件"),
            Command("加粗", "Ctrl+B", lambda: ran.append("bold"), "格式"),
        ])
        pal.edit.setText("加粗")
        self.assertEqual(pal.list.count(), 1)
        pal._run_current()
        self.app.processEvents()
        self.assertEqual(ran, ["bold"])

    def test_no_match_is_not_runnable(self):
        pal = CommandPalette()
        pal.set_commands([Command("加粗", "Ctrl+B", lambda: None, "格式")])
        pal.edit.setText("不存在")
        self.assertEqual(pal.list.count(), 1)
        pal._run_current()  # 不应抛异常
        self.assertFalse(pal.isVisible())


if __name__ == "__main__":
    unittest.main()

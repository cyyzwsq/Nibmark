# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
import unittest

from PyQt6.QtWidgets import QApplication

from nibmark.typography import check_typography
from nibmark.typography_dialog import TypographyDialog


class TypographyTests(unittest.TestCase):
    def kinds(self, text):
        return [i.kind for i in check_typography(text)]

    def test_cjk_latin_adjacent_both_sides(self):
        issues = check_typography("我用Python写代码")
        self.assertEqual([i.kind for i in issues], ["cjk-latin", "cjk-latin"])
        self.assertEqual(issues[0].col, 2)
        self.assertEqual(issues[1].col, 8)
        self.assertIn("用 P", issues[0].message)

    def test_digits_do_not_trigger_spacing(self):
        self.assertEqual(check_typography("第3章 20:30 版本1.2"), [])

    def test_halfwidth_comma_between_chinese(self):
        issues = check_typography("你好,世界")
        self.assertEqual(issues[0].kind, "half-punct")
        self.assertEqual(issues[0].col, 2)

    def test_halfwidth_period_at_sentence_end(self):
        issues = check_typography("第一句. 第二句")
        self.assertEqual(issues[0].kind, "half-punct")

    def test_space_before_chinese_punctuation(self):
        issues = check_typography("先这样 ，再继续")
        self.assertEqual(issues[0].kind, "punct-space")

    def test_repeated_punctuation_reports_second_char(self):
        issues = check_typography("太好了！！")
        self.assertEqual(issues[0].kind, "repeat-punct")
        self.assertEqual(issues[0].col, 4)

    def test_ascii_ellipsis_after_chinese(self):
        issues = check_typography("等等...")
        self.assertEqual(issues[0].kind, "ellipsis")

    def test_inline_code_and_urls_are_ignored(self):
        self.assertEqual(check_typography("`Python写` 与 https://a.com/中文 都跳过"), [])

    def test_fenced_code_is_skipped(self):
        md = "```python\nprint('中文Python')\n```\n正常中文Python"
        issues = check_typography(md)
        self.assertEqual(len(issues), 1)
        self.assertEqual(issues[0].line, 3)

    def test_link_text_is_checked_but_destination_is_not(self):
        issues = check_typography("看[Python教程](https://a.com/中文)")
        self.assertEqual(len(issues), 1)
        self.assertEqual(issues[0].col, 8)

    def test_max_issues_caps_output(self):
        issues = check_typography("中文Python\n" * 20, max_issues=5)
        self.assertEqual(len(issues), 5)

    def test_columns_point_into_original_line(self):
        line = "标题：我用AI"
        issues = check_typography(line)
        self.assertEqual(line[issues[0].col], "A")


class TypographyDialogTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_issue_list_jumps_to_line_and_column(self):
        hits = []
        dlg = TypographyDialog(on_jump=lambda line, col: hits.append((line, col)))
        text = "中文Python"
        dlg.set_issues(check_typography(text), [text])
        self.assertEqual(dlg.list.count(), 1)
        dlg.list.setCurrentRow(0)
        dlg.jump_btn.click()
        self.assertEqual(hits, [(0, 2)])

    def test_empty_result_disables_jump(self):
        dlg = TypographyDialog()
        dlg.set_issues([], ["干净的文字"])
        self.assertFalse(dlg.jump_btn.isEnabled())
        self.assertEqual(dlg.list.count(), 1)


if __name__ == "__main__":
    unittest.main()

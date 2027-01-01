# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
"""自动配对：补齐、跳过、成对删除、选区包裹、不该插手的场合。"""
import os
import sys
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PyQt6.QtGui import QTextCursor  # noqa: E402
from PyQt6.QtWidgets import QApplication, QPlainTextEdit  # noqa: E402

from nibmark.autopair import PAIRS, handle_backspace, handle_typing  # noqa: E402


class PairCase(unittest.TestCase):
    def setUp(self):
        # 延迟到 setUp 再建 QApplication：模块导入阶段建了它，
        # 后面收集 test_editor / test_pdf_dialog 时 window 的 WebEngine 导入会报错
        self._app = QApplication.instance() or QApplication([])
        self.ed = QPlainTextEdit()

    def tearDown(self):
        self.ed.deleteLater()

    def type(self, text, at=None):
        cur = self.ed.textCursor()
        if at is not None:
            cur.setPosition(at)
        handled = handle_typing(cur, text)
        self.ed.setTextCursor(cur)
        return handled

    def body(self):
        return self.ed.toPlainText()


class InsertTests(PairCase):
    def test_open_bracket_closes_and_keeps_cursor_inside(self):
        self.assertTrue(self.type("("))
        self.assertEqual(self.body(), "()")
        self.assertEqual(self.ed.textCursor().position(), 1)

    def test_each_pair(self):
        for opener, closer in PAIRS.items():
            with self.subTest(opener=opener):
                self.ed.setPlainText("")
                self.assertTrue(self.type(opener))
                self.assertEqual(self.body(), opener + closer)

    def test_no_autoclose_before_word(self):
        self.ed.setPlainText("word")
        cur = self.ed.textCursor()
        cur.setPosition(0)
        self.assertFalse(handle_typing(cur, "("))
        self.assertEqual(self.body(), "word")

    def test_closing_bracket_skips_existing_one(self):
        self.type("(")
        self.assertEqual(self.body(), "()")
        self.assertTrue(self.type(")"))
        self.assertEqual(self.body(), "()")          # 没有变成 ())
        self.assertEqual(self.ed.textCursor().position(), 2)

    def test_closing_bracket_inserts_when_not_followed(self):
        self.ed.setPlainText("")
        self.assertFalse(self.type(")"))             # 交回给 Qt 正常插入
        self.assertEqual(self.body(), "")

    def test_backtick_fence_is_left_alone(self):
        self.type("`")                               # 先来一个：`` 光标在中间
        self.assertEqual(self.body(), "``")
        cur = self.ed.textCursor()
        cur.setPosition(2)                           # 光标挪到第二个反引号之后
        self.assertFalse(handle_typing(cur, "`"))
        self.assertEqual(self.body(), "``")

    def test_multichar_input_is_ignored(self):
        self.assertFalse(self.type("（中文括号）"))
        self.assertFalse(self.type(""))
        self.assertEqual(self.body(), "")


class WrapTests(PairCase):
    def test_selection_is_wrapped_and_stays_selected(self):
        self.ed.setPlainText("hello")
        cur = self.ed.textCursor()
        cur.select(QTextCursor.SelectionType.Document)
        self.assertTrue(handle_typing(cur, "["))
        self.ed.setTextCursor(cur)
        self.assertEqual(self.body(), "[hello]")
        self.assertEqual(cur.selectedText(), "hello")

    def test_wrap_with_backtick(self):
        self.ed.setPlainText("x=1")
        cur = self.ed.textCursor()
        cur.select(QTextCursor.SelectionType.Document)
        self.assertTrue(handle_typing(cur, "`"))
        self.assertEqual(self.body(), "`x=1`")

    def test_selection_with_other_char_is_left_to_qt(self):
        self.ed.setPlainText("abc")
        cur = self.ed.textCursor()
        cur.select(QTextCursor.SelectionType.Document)
        self.assertFalse(handle_typing(cur, "x"))


class BackspaceTests(PairCase):
    def test_backspace_between_empty_pair_removes_both(self):
        self.type("(")
        cur = self.ed.textCursor()
        self.assertTrue(handle_backspace(cur))
        self.ed.setTextCursor(cur)
        self.assertEqual(self.body(), "")

    def test_backspace_inside_non_empty_pair_normal(self):
        self.ed.setPlainText("(x)")
        cur = self.ed.textCursor()
        cur.setPosition(2)
        self.assertFalse(handle_backspace(cur))
        self.assertEqual(self.body(), "(x)")

    def test_backspace_with_selection_normal(self):
        self.ed.setPlainText("()")
        cur = self.ed.textCursor()
        cur.select(QTextCursor.SelectionType.Document)
        self.assertFalse(handle_backspace(cur))


class UndoTests(PairCase):
    def test_pair_is_one_undo_step(self):
        self.type("(")
        self.assertEqual(self.body(), "()")
        self.ed.undo()
        self.assertEqual(self.body(), "")

    def test_wrap_is_one_undo_step(self):
        self.ed.setPlainText("abc")
        cur = self.ed.textCursor()
        cur.select(QTextCursor.SelectionType.Document)
        handle_typing(cur, "(")
        self.assertEqual(self.body(), "(abc)")
        self.ed.undo()
        self.assertEqual(self.body(), "abc")


if __name__ == "__main__":
    unittest.main()

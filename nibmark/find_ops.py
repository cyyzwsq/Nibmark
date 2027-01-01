# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
"""文档内的查找与替换动作。

界面在 findbar.FindBar，纯函数在 findtools.py；这里只做“把控件状态读出来、
驱动 QTextDocument 查找、把结果写回编辑器和状态栏”。

三个不能踩的点：
- 一个匹配都没有时，从文档首/尾回绕再找一遍，避免光标在末尾时按 F3 没反应；
- 高亮用 ExtraSelection，但和“当前行底色”共用同一个通道，改完必须
  `_refresh_extra_selections()` 让两者合成，别直接 setExtraSelections；
- 大文件里搜单个常见字能匹配上万处，只建前 MAX_HIGHLIGHT 个高亮（计数仍给全量）。
"""
from PyQt6.QtGui import QColor, QTextCharFormat, QTextCursor, QTextDocument
from PyQt6.QtWidgets import QTextEdit

from .findtools import (
    checked,
    regex_from_controls,
    replacement_for,
    selection_is_full_match,
)

MAX_HIGHLIGHT = 2000


class FindMixin:
    """窗口里的查找替换动作（界面见 findbar.FindBar）。"""

    # ------------------------------------------------------------ 开关
    def open_find(self):
        self._show_find(False)

    def open_find_replace(self):
        self._show_find(True)

    def _show_find(self, replace):
        cur = self._cursor()
        if cur.hasSelection():
            sel = cur.selectedText().replace("\u2029", "\n")
            if "\n" not in sel and len(sel) < 120:
                self.find_edit.setText(sel)
        self.find_bar.show_mode(replace)
        self.highlight_matches()

    def close_find(self):
        self.find_bar.setVisible(False)
        self._find_selections = []
        self._refresh_extra_selections()
        self.editor.setFocus()

    def escape_action(self):
        if self.find_bar.isVisible():
            self.close_find()
        elif self.isFullScreen():
            self.showNormal()
        elif getattr(self, "focus_mode", False):
            self._set_focus_mode(False)
        else:
            self.editor.setFocus()

    # ------------------------------------------------------------ 查找
    def _regex(self):
        """按当前开关构建正则；表达式非法或为空返回 None。"""
        return regex_from_controls(self)

    def _find(self, backward=False):
        if not self.find_edit.text():
            self.statusBar().showMessage("请输入查找内容", 1500)
            return False
        doc = self.editor.document()
        rx = self._regex()
        if rx is None:
            self.statusBar().showMessage("正则表达式无效", 2500)
            self.highlight_matches()
            return False
        flags = (QTextDocument.FindFlag.FindBackward if backward
                 else QTextDocument.FindFlag(0))
        cur = doc.find(rx, self.editor.textCursor(), flags)
        if cur.isNull():
            edge = QTextCursor(doc)
            edge.movePosition(QTextCursor.MoveOperation.End if backward
                              else QTextCursor.MoveOperation.Start)
            cur = doc.find(rx, edge, flags)
        if cur.isNull():
            self.statusBar().showMessage("没有找到匹配项", 2000)
            self.highlight_matches()
            return False
        self.editor.setTextCursor(cur)
        self.highlight_matches()
        return True

    def find_next(self):
        self._find(False)

    def find_prev(self):
        self._find(True)

    # ------------------------------------------------------------ 替换
    def replace_one(self):
        if not self.find_edit.text():
            return
        rx = regex_from_controls(self)
        if rx is None:
            self.statusBar().showMessage("正则表达式无效", 2500)
            return
        cur = self._cursor()
        if selection_is_full_match(cur, rx):
            sel = cur.selectedText().replace("\u2029", "\n")
            repl = replacement_for(rx, sel, self.replace_edit.text(),
                                   checked(self, "regex_box"))
            cur.insertText(repl)
            self.editor.setTextCursor(cur)
        self._find(False)

    def replace_all(self):
        if not self.find_edit.text():
            return
        rx = regex_from_controls(self)
        if rx is None:
            self.statusBar().showMessage("正则表达式无效", 2500)
            return
        repl = self.replace_edit.text()
        use_regex = checked(self, "regex_box")
        doc = self.editor.document()
        cur = QTextCursor(doc)
        count = 0
        cur.beginEditBlock()          # 一次撤销就能退回替换前
        while True:
            cur = doc.find(rx, cur, QTextDocument.FindFlag(0))
            if cur.isNull():
                break
            if cur.selectionStart() == cur.selectionEnd():
                cur.movePosition(QTextCursor.MoveOperation.NextCharacter)
                continue
            matched = cur.selectedText().replace("\u2029", "\n")
            cur.insertText(replacement_for(rx, matched, repl, use_regex))
            count += 1
        cur.endEditBlock()
        self.statusBar().showMessage(f"已替换 {count} 处", 3000)
        self.highlight_matches()

    # ------------------------------------------------------------ 高亮
    def highlight_matches(self):
        """刷新全文高亮与「第几处/共几处」计数。"""
        if not self.find_bar.isVisible():
            self.find_count.setText("0/0")
            self._find_selections = []
            self._refresh_extra_selections()
            return
        if not self.find_edit.text():
            self._find_selections = []
            self._refresh_extra_selections()
            self.find_count.setText("0/0")
            return
        rx = self._regex()
        if rx is None:
            self._find_selections = []
            self._refresh_extra_selections()
            self.find_count.setText("0/0")
            return

        fmt = QTextCharFormat()
        if self.current_theme()["dark"]:
            fmt.setBackground(QColor("#5c4a12"))
            fmt.setForeground(QColor("#fff3cd"))
        else:
            fmt.setBackground(QColor("#ffe58f"))
            fmt.setForeground(QColor("#000000"))

        doc = self.editor.document()
        sels, total = [], 0
        cur = QTextCursor(doc)
        while True:
            cur = doc.find(rx, cur, QTextDocument.FindFlag(0))
            if cur.isNull():
                break
            if cur.selectionStart() == cur.selectionEnd():
                cur.movePosition(QTextCursor.MoveOperation.NextCharacter)
                continue
            total += 1
            if len(sels) < MAX_HIGHLIGHT:
                sel = QTextEdit.ExtraSelection()
                sel.format = fmt
                sel.cursor = QTextCursor(cur)
                sels.append(sel)
        self._find_selections = sels
        self._refresh_extra_selections()

        cpos = self.editor.textCursor().position()
        current = 0
        for i, sel in enumerate(sels, 1):
            if sel.cursor.selectionStart() <= cpos <= sel.cursor.selectionEnd():
                current = i
                break
        self.find_count.setText(f"{current}/{total}")

# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
"""Markdown 格式化动作（加粗、标题、列表、链接、表格、代码块……）。

以 mixin 形式挂在 NibmarkWindow 上：这些动作只依赖 `self.editor`、
`self.current_file` 和几项图片偏好，属于"把光标处的文字改成想要的 Markdown"，
和窗口生命周期无关，抽出来单独看更清楚，也方便以后补单测。
"""
import re
from pathlib import Path

from PyQt6.QtGui import QTextCursor
from PyQt6.QtWidgets import QFileDialog, QMessageBox

from .images import copy_file


class FormatMixin:
    """基于 QTextCursor 的 Markdown 格式化。"""

    # ------------------------------------------------------------ 基础工具
    def _cursor(self):
        return self.editor.textCursor()

    def _wrap(self, left, right, placeholder=""):
        cur = self._cursor()
        text = cur.selectedText().replace("\u2029", "\n")
        if text:
            cur.insertText(left + text + right)
            self.editor.setTextCursor(cur)
            return
        cur.insertText(left + placeholder + right)
        for _ in range(len(right) + len(placeholder)):
            cur.movePosition(QTextCursor.MoveOperation.Left)
        for _ in range(len(placeholder)):
            cur.movePosition(QTextCursor.MoveOperation.Right,
                             QTextCursor.MoveMode.KeepAnchor)
        self.editor.setTextCursor(cur)

    def _line_prefix(self, prefix, numbered=False):
        cur = self._cursor()
        start, end = cur.selectionStart(), cur.selectionEnd()
        doc = self.editor.document()

        first_n = doc.findBlock(start).blockNumber()
        last_n = doc.findBlock(max(start, end - 1)).blockNumber() if end > start else first_n

        def strip(line):
            return re.sub(r"^(\s*)(#{1,6}\s+|>\s?|[-*+]\s+|\d+[.)]\s+)?", r"\1", line, count=1)

        def has_prefix(text):
            body = text.lstrip()
            if numbered:
                return re.match(r"^\d+[.)]\s+", body) is not None
            return body.startswith(prefix)

        already = all(
            has_prefix(doc.findBlockByNumber(n).text()) for n in range(first_n, last_n + 1)
        )
        cur.beginEditBlock()
        for i, n in enumerate(range(first_n, last_n + 1), 1):
            blk = doc.findBlockByNumber(n)
            if not blk.isValid():
                continue
            raw = blk.text()
            line = strip(raw)
            if already:
                new_text = line
            else:
                # 保留行首缩进，把前缀插在缩进之后，避免 "  a" 变成 "##   a"
                indent = line[:len(line) - len(line.lstrip())]
                body = line[len(indent):]
                new_text = indent + (f"{i}. " if numbered else prefix) + body
            c = QTextCursor(doc)
            c.setPosition(blk.position(), QTextCursor.MoveMode.MoveAnchor)
            c.setPosition(blk.position() + len(raw), QTextCursor.MoveMode.KeepAnchor)
            c.insertText(new_text)
        cur.endEditBlock()
        self.editor.setTextCursor(cur)

    # ------------------------------------------------------------ 行内格式
    def fmt_bold(self):        self._wrap("**", "**", "粗体")
    def fmt_italic(self):      self._wrap("*", "*", "斜体")
    def fmt_strike(self):      self._wrap("~~", "~~", "删除线")
    def fmt_inline_code(self): self._wrap("`", "`", "代码")

    def fmt_code_block(self):
        cur = self._cursor()
        text = cur.selectedText().replace("\u2029", "\n")
        if text:
            cur.insertText("```python\n" + text + "\n```")
        else:
            cur.insertText("```python\n\n```")
            cur.movePosition(QTextCursor.MoveOperation.Up)
            cur.movePosition(QTextCursor.MoveOperation.EndOfLine)
        self.editor.setTextCursor(cur)

    def fmt_link(self):
        cur = self._cursor()
        text = cur.selectedText().replace("\u2029", " ")
        cur.insertText(f"[{text or '链接文字'}](https://)")
        # 跳过右括号，再选中占位的 "https://"，右括号不入选区
        cur.movePosition(QTextCursor.MoveOperation.Left)
        cur.movePosition(QTextCursor.MoveOperation.Left,
                         QTextCursor.MoveMode.KeepAnchor, len("https://"))
        self.editor.setTextCursor(cur)

    def fmt_image(self):
        """选一张本地图片，按偏好复制到目标目录再插入链接。"""
        if not self._can_save_image_here():
            self._need_doc_warning()
            return
        path, _ = QFileDialog.getOpenFileName(
            self, "选择图片", "",
            "图片 (*.png *.jpg *.jpeg *.gif *.webp *.bmp *.svg);;所有文件 (*)")
        if not path:
            return
        src = Path(path)
        # 已经在目标位置就直接引用，不重复复制
        try:
            saved_path, link = copy_file(src, self.current_file or src, self.image_mode,
                                         self.image_dir, self.image_naming)
        except Exception as e:
            QMessageBox.warning(self, "插入失败", str(e))
            return
        self._insert_image(self._adjust_link_for_unsaved(saved_path, link))
        self.statusBar().showMessage("图片已插入", 3000)

    def fmt_table(self):
        self._cursor().insertText(
            "\n| 列 1 | 列 2 | 列 3 |\n| --- | --- | --- |\n| 内容 | 内容 | 内容 |\n\n")

    # ------------------------------------------------------------ 段落
    def fmt_quote(self): self._line_prefix("> ")
    def fmt_list(self):  self._line_prefix("- ")
    def fmt_ordered_list(self): self._line_prefix("1. ", numbered=True)
    def fmt_h1(self):    self._line_prefix("# ")
    def fmt_h2(self):    self._line_prefix("## ")
    def fmt_h3(self):    self._line_prefix("### ")

    def fmt_paragraph(self):
        cur = self._cursor()
        start, end = cur.selectionStart(), cur.selectionEnd()
        doc = self.editor.document()
        first_n = doc.findBlock(start).blockNumber()
        last_n = doc.findBlock(max(start, end - 1)).blockNumber() if end > start else first_n
        cur.beginEditBlock()
        for n in range(first_n, last_n + 1):
            blk = doc.findBlockByNumber(n)
            if not blk.isValid():
                continue
            raw = blk.text()
            new_text = re.sub(
                r"^(\s*)(?:#{1,6}\s+|>\s?|[-*+]\s+|\d+[.)]\s+)", r"\1", raw, count=1)
            if new_text == raw:
                continue
            c = QTextCursor(doc)
            c.setPosition(blk.position(), QTextCursor.MoveMode.MoveAnchor)
            c.setPosition(blk.position() + len(raw), QTextCursor.MoveMode.KeepAnchor)
            c.insertText(new_text)
        cur.endEditBlock()
        self.editor.setTextCursor(cur)

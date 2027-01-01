# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
"""源码编辑区：行号栏、行距、居中版心、列表续号与多行缩进。

这里只放"编辑器自己"的行为；粘贴图片、拖入文件、保存等业务动作仍然通过
`self._window` 回调给主窗口，所以这个类可以脱离窗口单独测（见 tests/test_editor.py）。
"""
import re

from PyQt6.QtCore import QRect, QSize, Qt
from PyQt6.QtGui import QColor, QPainter, QTextBlockFormat, QTextCursor
from PyQt6.QtWidgets import QPlainTextEdit, QWidget

from .autopair import handle_backspace, handle_typing
from .themes import is_dark_color


class LineNumberArea(QWidget):
    """编辑器左侧行号栏：自身不存状态，绘制全部交给编辑器。"""

    def __init__(self, editor):
        super().__init__(editor)
        self._editor = editor

    def sizeHint(self):                       # noqa: N802
        return QSize(self._editor.line_number_area_width(), 0)

    def paintEvent(self, event):               # noqa: N802
        self._editor.paint_line_numbers(event)


# 旧名保留：外部与测试里有按 _LineNumberArea 引用的地方
_LineNumberArea = LineNumberArea


class Editor(QPlainTextEdit):
    """粘贴 / 拖入交给主窗口处理（图片落盘），另外处理列表回车续号与多行缩进。

    canInsertFromMimeData / insertFromMimeData 是 C++ 侧的虚函数，
    必须在类上重写才会被 Qt 调到；给实例挂属性是无效的。

    行号栏用 viewportMargins 让出左侧一条，宽度随字号与总行数变化；
    只用 QWidget 自绘，不改文档内容，所以不会被当成"未保存"。
    """

    def __init__(self, window, parent=None):
        super().__init__(parent)
        self._window = window
        self._line_numbers = True
        self._auto_pair = True
        self._centered = False
        self._gutter_bg = QColor("#f6f8fa")
        self._gutter_line = QColor("#e5e7eb")
        self._gutter_fg = QColor("#8b949e")
        self._gutter_cur = QColor("#0969da")
        self._line_band = QColor(9, 105, 218, 20)
        self._gutter = LineNumberArea(self)
        self.blockCountChanged.connect(self._update_gutter_width)
        self.updateRequest.connect(self._on_update_request)
        self.cursorPositionChanged.connect(self._gutter.update)
        self._update_gutter_width()

    # ---- 行号栏
    def line_number_area_width(self):
        if not self._line_numbers:
            return 0
        digits = max(2, len(str(max(1, self.blockCount()))))
        return 16 + self.fontMetrics().horizontalAdvance("0") * digits

    def set_line_numbers_visible(self, on):
        self._line_numbers = bool(on)
        self._gutter.setVisible(self._line_numbers)
        self._update_gutter_width()

    def line_numbers_visible(self):
        return self._line_numbers

    def set_auto_pair(self, on):
        self._auto_pair = bool(on)

    def auto_pair_enabled(self):
        return self._auto_pair

    def line_band_color(self):
        return QColor(self._line_band)

    def apply_gutter_theme(self, theme):
        """行号栏与当前行底色都从主题派生，换主题一起换。"""
        self._gutter_bg = QColor(theme["panel"])
        self._gutter_line = QColor(theme["line"])
        self._gutter_fg = QColor(theme["sub"])
        self._gutter_cur = QColor(theme["accent"])
        self._line_band = QColor(theme["accent"])
        self._line_band.setAlpha(26 if is_dark_color(theme["bg"]) else 20)
        self._gutter.update()

    def refresh_line_numbers(self):
        self._update_gutter_width()

    # ---- 居中书写（专注模式）
    MAX_TEXT_WIDTH = 980     # 版心最宽多少像素，超过就两侧留白

    def set_centered(self, on):
        self._centered = bool(on)
        self._update_gutter_width()

    def is_centered(self):
        return self._centered

    def _text_insets(self):
        """返回 (左, 右) 边距：行号栏在最左，居中时两侧再各加一段等宽留白。"""
        gutter = self.line_number_area_width()
        if not self._centered:
            return gutter, 0
        extra = max(0, (self.width() - gutter - self.MAX_TEXT_WIDTH) // 2)
        return gutter + extra, extra

    def _update_gutter_width(self, *_):
        left, right = self._text_insets()
        self.setViewportMargins(left, 0, right, 0)
        self._place_gutter()

    def _place_gutter(self):
        cr = self.contentsRect()
        width = self.line_number_area_width()
        left, _ = self._text_insets()
        self._gutter.setGeometry(
            QRect(cr.left() + left - width, cr.top(), width, cr.height()))

    def resizeEvent(self, event):              # noqa: N802
        super().resizeEvent(event)
        self._update_gutter_width()

    def _on_update_request(self, rect, dy):
        if self._line_numbers:
            if dy:
                self._gutter.scroll(0, dy)
            else:
                self._gutter.update(0, rect.y(), self._gutter.width(), rect.height())

    def paint_line_numbers(self, event):
        painter = QPainter(self._gutter)
        painter.fillRect(event.rect(), self._gutter_bg)

        block = self.firstVisibleBlock()
        number = block.blockNumber()
        offset = self.contentOffset()
        top = self.blockBoundingGeometry(block).translated(offset).top()
        bottom = top + self.blockBoundingRect(block).height()
        cursor_block = self.textCursor().blockNumber()
        metrics = self.fontMetrics()
        painter.setFont(self.font())
        text_width = self._gutter.width() - 16

        while block.isValid() and top <= event.rect().bottom():
            if block.isVisible() and bottom >= event.rect().top():
                painter.setPen(self._gutter_cur if number == cursor_block
                               else self._gutter_fg)
                painter.drawText(0, int(top), text_width, int(metrics.height()),
                                 Qt.AlignmentFlag.AlignRight, str(number + 1))
            block = block.next()
            top = bottom
            bottom = top + self.blockBoundingRect(block).height()
            number += 1

        painter.setPen(self._gutter_line)
        right = self._gutter.width() - 1
        painter.drawLine(right, event.rect().top(), right, event.rect().bottom())

    # ---- 排版
    LINE_SPACING = 145       # 百分比行距。预览正文是 1.75，源码区取略紧的 1.45

    def setPlainText(self, text):            # noqa: N802
        super().setPlainText(text)
        self.apply_line_spacing()
        self.document().setModified(False)

    def clear(self):                         # noqa: N802
        # clear() 会重置文档格式，单独补一次行距，否则新建文档会回到 1.0 行距
        super().clear()
        self.apply_line_spacing()

    def apply_line_spacing(self):
        """统一行距：块格式重设一次，不改文本、不产生"未保存"。"""
        fmt = QTextBlockFormat()
        fmt.setLineHeight(
            self.LINE_SPACING,
            QTextBlockFormat.LineHeightTypes.ProportionalHeight.value)
        cursor = QTextCursor(self.document())
        cursor.select(QTextCursor.SelectionType.Document)
        cursor.mergeBlockFormat(fmt)
        cursor.clearSelection()
        self.document().clearUndoRedoStacks()

    # ---- 文本交互
    def canInsertFromMimeData(self, source):        # noqa: N802 (Qt 命名)
        return self._window._can_insert_mime(source)

    def insertFromMimeData(self, source):           # noqa: N802
        self._window._insert_mime(source)

    def dragEnterEvent(self, event):               # noqa: N802
        if self._window._doc_drop_paths(event.mimeData()):
            event.acceptProposedAction()
            return
        super().dragEnterEvent(event)

    def dropEvent(self, event):                    # noqa: N802
        paths = self._window._doc_drop_paths(event.mimeData())
        if paths:
            event.acceptProposedAction()
            self._window._open_dropped_docs(paths)
            return
        super().dropEvent(event)

    def keyPressEvent(self, event):                # noqa: N802
        key = event.key()
        mods = event.modifiers()
        # 只认"纯打字"：带 Ctrl / Alt 的组合键一律交给 Qt
        plain = not (mods & (Qt.KeyboardModifier.ControlModifier
                             | Qt.KeyboardModifier.AltModifier
                             | Qt.KeyboardModifier.MetaModifier))
        if self._auto_pair and plain:
            cur = self.textCursor()
            if key == Qt.Key.Key_Backspace:
                if handle_backspace(cur):
                    self.setTextCursor(cur)   # textCursor() 是副本，改完要还回去
                    self.ensureCursorVisible()
                    return
            else:
                text = event.text()
                if text and text.isprintable() and handle_typing(cur, text):
                    self.setTextCursor(cur)
                    self.ensureCursorVisible()
                    return
        if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and not (mods & Qt.KeyboardModifier.ShiftModifier):
            if self._continue_list_or_quote():
                return
        if key in (Qt.Key.Key_Tab, Qt.Key.Key_Backtab):
            cur = self.textCursor()
            if key == Qt.Key.Key_Backtab or (mods & Qt.KeyboardModifier.ShiftModifier):
                if self._indent_selected_lines(-4):
                    return
            elif cur.hasSelection():
                # Qt 的 selectedText() 用 U+2029 分段，不能靠 "\n" 判断是否多行
                if self._indent_selected_lines(4):
                    return
        super().keyPressEvent(event)

    def _indent_selected_lines(self, spaces):
        cur = self.textCursor()
        start, end = cur.selectionStart(), cur.selectionEnd()
        doc = self.document()
        first_n = doc.findBlock(start).blockNumber()
        last_n = doc.findBlock(max(start, end - 1)).blockNumber() if end > start else first_n
        cur.beginEditBlock()
        for n in range(first_n, last_n + 1):
            b = doc.findBlockByNumber(n)
            if not b.isValid():
                continue
            line = b.text()
            new_line = " " * spaces + line if spaces > 0 else re.sub(
                r"^ {1,%d}" % abs(spaces), "", line, count=1)
            c = QTextCursor(doc)
            c.setPosition(b.position(), QTextCursor.MoveMode.MoveAnchor)
            c.setPosition(b.position() + len(line), QTextCursor.MoveMode.KeepAnchor)
            c.insertText(new_line)
        cur.endEditBlock()
        return True

    def _continue_list_or_quote(self):
        cur = self.textCursor()
        if cur.hasSelection():
            return False
        block = cur.block()
        text = block.text()
        m = re.match(r"^([ \t]*)(?:(>\s*)|([-*+]|\d+[.)])([ \t]+))(.*)$", text)
        if not m:
            return False
        prefix_len = len(m.group(1)) + (
            len(m.group(2)) if m.group(2) is not None
            else len(m.group(3)) + len(m.group(4))
        )
        col = cur.positionInBlock()
        if col < prefix_len:
            return False
        if m.group(5).strip() == "" and col == len(text):
            # 空列表项 / 空引用回车：去掉前缀退出列表
            edit = QTextCursor(block)
            edit.setPosition(block.position())
            edit.setPosition(block.position() + prefix_len,
                             QTextCursor.MoveMode.KeepAnchor)
            edit.insertText("")
            return True

        indent = m.group(1)
        if m.group(2) is not None:
            marker = m.group(2)
            if not marker.endswith(" "):
                marker += " "
        else:
            raw_marker, ws = m.group(3), m.group(4)
            num = re.match(r"(\d+)([.)])", raw_marker)
            marker = (f"{int(num.group(1)) + 1}{num.group(2)}" if num else raw_marker) + ws
        tail = text[col:]
        cur.setPosition(block.position() + len(text),
                        QTextCursor.MoveMode.KeepAnchor)
        cur.insertText("\n" + indent + marker + tail)
        if tail:
            cur.movePosition(QTextCursor.MoveOperation.Left,
                             QTextCursor.MoveMode.MoveAnchor, len(tail))
        self.setTextCursor(cur)
        return True


# 旧名保留：window.py 与测试里都按 _Editor 引用
_Editor = Editor

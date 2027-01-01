# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
"""编辑器外观：字号缩放、换行、行号、自动配对、当前行底色。

缩放同时作用于源码字号和预览页，两边视觉大小保持一致；字号上下限、
缩放上下限都夹在 config.py 的常量里。

一个容易踩的坑：`extraSelections` 是查找高亮和「当前行底色」共用的通道，
任何一方改动都要走 `_refresh_extra_selections()` 合成后再设置，直接
`setExtraSelections` 会把另一方清掉。
"""
from PyQt6.QtGui import QFont, QTextCursor, QTextFormat
from PyQt6.QtWidgets import QPlainTextEdit, QTextEdit

from .config import (
    KEY_AUTO_PAIR,
    KEY_LINE_NUMBERS,
    KEY_WORD_WRAP,
    KEY_ZOOM,
    ZOOM_MAX,
    ZOOM_MIN,
)


class ViewMixin:
    """编辑器外观：字号缩放、换行、行号、自动配对、当前行底色。"""

    def _scaled_font(self):
        font = QFont("Consolas")
        font.setStyleHint(QFont.StyleHint.Monospace)
        font.setPointSizeF(max(6.0, min(40.0, self.font_size * self.zoom)))
        return font

    def _apply_editor_font(self):
        font = self._scaled_font()
        self.editor.setFont(font)
        width = self.editor.fontMetrics().horizontalAdvance(" ")
        self.editor.setTabStopDistance(max(8, width * 4))
        self.editor.refresh_line_numbers()

    def apply_zoom(self):
        """缩放同时作用于源码字号与预览页，两个面板的视觉大小保持一致。"""
        self._apply_editor_font()
        try:
            self.preview.setZoomFactor(self.zoom)
        except Exception:
            pass

    def _set_zoom(self, value, announce=True):
        value = max(ZOOM_MIN, min(ZOOM_MAX, round(float(value), 2)))
        if value != self.zoom:
            self.zoom = value
            self.settings.setValue(KEY_ZOOM, value)
            self.settings.sync()
            self.apply_zoom()
        if announce:
            self.statusBar().showMessage(f"缩放 {int(round(value * 100))}%", 1500)

    def zoom_in(self):
        self._set_zoom(self.zoom + 0.1)

    def zoom_out(self):
        self._set_zoom(self.zoom - 0.1)

    def zoom_reset(self):
        self._set_zoom(1.0)

    def toggle_line_numbers(self, checked=None):
        if checked is None:
            checked = not getattr(self, "line_numbers", True)
        self.line_numbers = bool(checked)
        act = getattr(self, "act_line_numbers", None)
        if act is not None:
            act.blockSignals(True)
            act.setChecked(self.line_numbers)
            act.blockSignals(False)
        self.settings.setValue(KEY_LINE_NUMBERS, self.line_numbers)
        self.settings.sync()
        self.editor.set_line_numbers_visible(self.line_numbers)
        self._refresh_extra_selections()
        self.statusBar().showMessage(
            "行号与当前行：" + ("显示" if self.line_numbers else "隐藏"), 1500)

    def toggle_auto_pair(self, checked=None):
        if checked is None:
            checked = not getattr(self, "auto_pair", True)
        self.auto_pair = bool(checked)
        act = getattr(self, "act_auto_pair", None)
        if act is not None:
            act.blockSignals(True)
            act.setChecked(self.auto_pair)
            act.blockSignals(False)
        self.settings.setValue(KEY_AUTO_PAIR, self.auto_pair)
        self.settings.sync()
        self.editor.set_auto_pair(self.auto_pair)
        self.statusBar().showMessage(
            "括号自动配对：" + ("开启" if self.auto_pair else "关闭"), 1500)

    def toggle_word_wrap(self, checked=None):
        if checked is None:
            checked = not getattr(self, "word_wrap", True)
        self.word_wrap = bool(checked)
        act = getattr(self, "act_wrap", None)
        if act is not None:
            act.blockSignals(True)
            act.setChecked(self.word_wrap)
            act.blockSignals(False)
        self.settings.setValue(KEY_WORD_WRAP, self.word_wrap)
        self.settings.sync()
        self._apply_word_wrap()
        self.statusBar().showMessage(
            "自动换行：" + ("开启" if self.word_wrap else "关闭"), 1500)

    def _apply_word_wrap(self):
        self.editor.setLineWrapMode(
            QPlainTextEdit.LineWrapMode.WidgetWidth if self.word_wrap
            else QPlainTextEdit.LineWrapMode.NoWrap)

    def apply_editor_options(self):
        """设置确认后统一生效：字号、换行、语法高亮、行号。"""
        self._apply_editor_font()
        self._apply_word_wrap()
        self.editor.set_line_numbers_visible(self.line_numbers)
        self.editor.set_auto_pair(self.auto_pair)
        self._refresh_extra_selections()
        highlighter = getattr(self, "highlighter", None)
        if highlighter is not None:
            highlighter.set_theme(self.current_theme())
            highlighter.set_enabled(self.syntax_highlight)

    def _refresh_extra_selections(self):
        """把"查找命中"和"当前行底色"合成一次设置，避免互相清掉。"""
        sels = list(getattr(self, "_find_selections", []))
        color = getattr(self, "_band_color", None)
        if color is not None and color.alpha() and self.line_numbers:
            band = QTextEdit.ExtraSelection()
            band.format.setBackground(color)
            band.format.setProperty(QTextFormat.Property.FullWidthSelection, True)
            # 跟随真实光标：早前这里从文档开头新建光标，当前行永远停在第一行
            cursor = QTextCursor(self.editor.textCursor())
            cursor.clearSelection()
            cursor.movePosition(QTextCursor.MoveOperation.StartOfBlock)
            band.cursor = cursor
            sels.append(band)
        self.editor.setExtraSelections(sels)


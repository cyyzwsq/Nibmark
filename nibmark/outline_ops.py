# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
"""大纲面板：把渲染出的标题列表变成可点的目录，并跟随光标/滚动高亮当前章节。

两个容易踩的点在这里集中处理：

1. 只增删正文不增删标题时，块号会整体漂移，所以有标题集合不变就只重算行号的快路径
   （`_remap_outline_rows`），避免每敲一个字就重建列表、丢掉选中项和滚动位置；
2. 跳转要同时压住两边的滚动同步（`_sync_guard`），否则预览的按比例滚动会把
   锚点滚动覆盖掉，看起来像"跳了又弹回去"。
"""
import json
import time

from PyQt6.QtCore import QPoint, Qt
from PyQt6.QtGui import QFont, QTextCursor
from PyQt6.QtWidgets import QListWidgetItem

from .render import heading_lines


class OutlineMixin:
    """大纲列表的刷新、高亮与跳转。"""

    def _outline_block_map(self, toc):
        """按标题顺序给出每个标题的源码块号；口径对不上时全给 None（宁可不跳）。"""
        heads = heading_lines(self.current_text())
        if len(heads) != len(toc):
            return [None] * len(toc)
        return [line - 1 for _, _, line in heads]

    def _refresh_outline(self, toc):
        # 标题没变就只更新行号：避免每敲一个字都重建列表、丢掉选中与滚动位置
        if toc and self._outline_toc == list(toc):
            self._remap_outline_rows(toc)
            self._sync_outline_selection()
            return
        self._outline_toc = list(toc) if toc else None
        self.outline.clear()
        self._outline_rows = []
        if not toc:
            item = QListWidgetItem("还没有标题")
            item.setFlags(Qt.ItemFlag.NoItemFlags)
            self.outline.addItem(item)
            return
        blocks = self._outline_block_map(toc)
        for idx, (level, title, anchor) in enumerate(toc):
            label = title or "（空标题）"
            item = QListWidgetItem("    " * (level - 1) + label)
            block_no = blocks[idx]
            item.setData(Qt.ItemDataRole.UserRole, (anchor, block_no))
            item.setToolTip(title or "这一行只有井号，补个标题更好找")
            f = QFont()
            f.setBold(level == 1)
            f.setPointSize(10 if level <= 2 else 9)
            item.setFont(f)
            self.outline.addItem(item)
            if block_no is not None:
                self._outline_rows.append((item, block_no))
        self._sync_outline_selection()

    def _remap_outline_rows(self, toc):
        """标题集合不变，但上下增删行会移动块号，这里把映射重算一遍。"""
        blocks = self._outline_block_map(toc)
        rows = []
        for idx, item in enumerate(self._outline_items()):
            anchor = item.data(Qt.ItemDataRole.UserRole)
            anchor = anchor[0] if isinstance(anchor, tuple) else anchor
            block_no = blocks[idx] if idx < len(blocks) else None
            item.setData(Qt.ItemDataRole.UserRole, (anchor, block_no))
            if block_no is not None:
                rows.append((item, block_no))
        self._outline_rows = rows

    def _outline_items(self):
        out = []
        for i in range(self.outline.count()):
            item = self.outline.item(i)
            if item.data(Qt.ItemDataRole.UserRole) is not None:
                out.append(item)
        return out

    def _outline_active_row(self, block):
        """当前章节：源码行号不超过 block 的最后一个标题。"""
        active = None
        for item, block_no in getattr(self, "_outline_rows", []):
            if block_no <= block:
                active = item
            else:
                break
        return active

    def _sync_outline_selection(self, from_viewport=False):
        """让大纲高亮当前章节；from_viewport 时跟随滚动。

        光标仍在视野内时以光标为准（正在写作），滚离视野后以视口顶部为准。
        """
        if not getattr(self, "_outline_rows", None):
            return
        block = self.editor.textCursor().blockNumber()
        if from_viewport:
            vp = self.editor.viewport()
            top = self.editor.cursorForPosition(QPoint(4, 4)).blockNumber()
            bottom = self.editor.cursorForPosition(
                QPoint(4, max(4, vp.height() - 4))).blockNumber()
            if not (top <= block <= bottom):
                block = top
        active = self._outline_active_row(block)
        if active is self.outline.currentItem():
            return
        self.outline.blockSignals(True)
        try:
            if active is None:
                self.outline.setCurrentRow(-1)
            else:
                self.outline.setCurrentItem(active)
                self.outline.scrollToItem(active)
        finally:
            self.outline.blockSignals(False)

    # ------------------------------------------------------------ 跳转
    def _on_outline_row_changed(self, row):
        """键盘 / 点击改变选中行时跳转；程序内同步高亮已用 blockSignals 屏蔽。"""
        item = self.outline.item(row) if row >= 0 else None
        if item is None or item.data(Qt.ItemDataRole.UserRole) is None:
            return
        self._jump_to_outline(item, focus_editor=False)

    def on_outline_click(self, item):
        self._jump_to_outline(item, focus_editor=True)

    def _jump_to_outline(self, item, focus_editor):
        data = item.data(Qt.ItemDataRole.UserRole)
        anchor, block_no = data if isinstance(data, tuple) else (data, None)
        # 跳转期间同时压住两边的滚动同步，避免预览被比例滚动覆盖掉锚点位置
        self._sync_guard = time.monotonic()
        if block_no is not None:
            block = self.editor.document().findBlockByNumber(block_no)
            if block.isValid():
                # 只放光标、不选中整行：避免顺手打字把标题覆盖掉
                cur = QTextCursor(self.editor.document())
                cur.setPosition(block.position())
                self.editor.setTextCursor(cur)
                self.editor.centerCursor()
                if focus_editor:
                    self.editor.setFocus()
                self._sync_outline_selection()
        if anchor and getattr(self, "_page_ready", False):
            self.preview.page().runJavaScript(
                "var el=document.getElementById(%s);"
                "if(el){el.scrollIntoView({behavior:'smooth',block:'start'});}"
                % json.dumps(str(anchor)))

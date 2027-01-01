# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
"""命令面板：一个输入框搜所有菜单命令，回车执行。"""
from collections import namedtuple

from PyQt6.QtCore import QEvent, Qt, QTimer
from PyQt6.QtWidgets import (
    QDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QVBoxLayout,
)

Command = namedtuple("Command", "title shortcut action category")

# 列表里显示的名字 + 快捷键，搜索时也算上分类
_DISPLAY = "{title}    {shortcut}"


def _haystack(cmd):
    return " ".join((cmd.title, cmd.shortcut, cmd.category)).lower()


def filter_commands(commands, needle):
    """按空格分词全部命中来过滤；标题开头命中的排前面。"""
    text = (needle or "").strip().lower()
    if not text:
        return list(commands)
    tokens = text.split()
    hits = []
    for order, cmd in enumerate(commands):
        hay = _haystack(cmd)
        if not all(token in hay for token in tokens):
            continue
        title = cmd.title.lower()
        if title.startswith(text):
            rank = 0
        elif all(token in title for token in tokens):
            rank = 1
        else:
            rank = 2
        hits.append((rank, order, cmd))
    hits.sort(key=lambda row: (row[0], row[1]))
    return [cmd for _rank, _order, cmd in hits]


class CommandPalette(QDialog):
    """非模态小窗：输入即筛，↑↓ 选，回车执行，Esc 关。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._commands = []
        self.setWindowTitle("命令面板")
        self.setModal(False)
        self.setMinimumSize(560, 380)

        root = QVBoxLayout(self)
        root.setContentsMargins(12, 12, 12, 10)
        root.setSpacing(8)

        self.edit = QLineEdit()
        self.edit.setPlaceholderText("输入命令名称，回车执行…")
        self.edit.setClearButtonEnabled(True)
        self.edit.textChanged.connect(self._refresh)
        self.edit.returnPressed.connect(self._run_current)
        self.edit.installEventFilter(self)
        root.addWidget(self.edit)

        self.list = QListWidget()
        self.list.itemActivated.connect(lambda _item: self._run_current())
        root.addWidget(self.list, 1)

        self.hint = QLabel("↑↓ 选择 · Enter 执行 · Esc 关闭")
        self.hint.setObjectName("hintLabel")
        root.addWidget(self.hint)

    def set_commands(self, commands):
        self._commands = list(commands or [])
        self.edit.clear()
        self._refresh("")
        self.edit.setFocus()

    def _refresh(self, text):
        hits = filter_commands(self._commands, text)
        self.list.clear()
        for cmd in hits:
            label = _DISPLAY.format(title=cmd.title,
                                    shortcut=cmd.shortcut).rstrip()
            item = QListWidgetItem(label)
            item.setData(Qt.ItemDataRole.UserRole, cmd)
            item.setToolTip(cmd.category)
            self.list.addItem(item)
        if hits:
            self.list.setCurrentRow(0)
        else:
            item = QListWidgetItem("没有匹配的命令")
            item.setFlags(Qt.ItemFlag.NoItemFlags)
            self.list.addItem(item)

    def _run_current(self):
        item = self.list.currentItem()
        if item is None:
            return
        cmd = item.data(Qt.ItemDataRole.UserRole)
        if not isinstance(cmd, Command):
            return
        self.close()
        # 菜单动作里可能有打开对话框的，等面板收起来再执行
        QTimer.singleShot(0, cmd.action)

    def eventFilter(self, obj, event):
        if obj is self.edit and event.type() == QEvent.Type.KeyPress:
            key = event.key()
            if key == Qt.Key.Key_Down:
                self._move(1)
                return True
            if key == Qt.Key.Key_Up:
                self._move(-1)
                return True
            if key == Qt.Key.Key_Escape:
                self.close()
                return True
        return super().eventFilter(obj, event)

    def _move(self, delta):
        count = self.list.count()
        if not count:
            return
        row = self.list.currentRow()
        self.list.setCurrentRow(max(0, min(count - 1, row + delta)))

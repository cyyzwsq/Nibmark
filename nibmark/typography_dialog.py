# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
"""中文排版检查结果面板：列问题、跳源码，不改稿。"""
from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
)


class TypographyDialog(QDialog):
    """非模态：可以一边看清单一边回编辑器改字。"""

    def __init__(self, parent=None, on_jump=None, on_rescan=None):
        super().__init__(parent)
        self._on_jump = on_jump
        self._on_rescan = on_rescan
        self._issues = []
        self.setWindowTitle("中文排版检查")
        self.setModal(False)
        self.setMinimumSize(620, 440)

        root = QVBoxLayout(self)
        root.setContentsMargins(16, 14, 16, 12)
        root.setSpacing(8)

        self.title_label = QLabel("")
        self.title_label.setObjectName("dialogTitle")
        self.title_label.setStyleSheet("font-size: 15px; font-weight: 600;")
        root.addWidget(self.title_label)

        hint = QLabel("只提示可能更顺眼的地方，不会自动改稿；双击某一条，源码跳到对应位置。")
        hint.setObjectName("hintLabel")
        hint.setWordWrap(True)
        root.addWidget(hint)

        self.list = QListWidget()
        self.list.setWordWrap(True)
        self.list.setAlternatingRowColors(True)
        self.list.itemActivated.connect(self._jump_item)
        root.addWidget(self.list, 1)

        row = QHBoxLayout()
        self.jump_btn = QPushButton("跳到这一处")
        self.jump_btn.clicked.connect(lambda: self._jump_item(self.list.currentItem()))
        self.rescan_btn = QPushButton("重新检查")
        self.rescan_btn.clicked.connect(self._rescan)
        close_btn = QPushButton("关闭")
        close_btn.clicked.connect(self.close)
        row.addWidget(self.jump_btn)
        row.addStretch(1)
        row.addWidget(self.rescan_btn)
        row.addWidget(close_btn)
        root.addLayout(row)

    def set_issues(self, issues, lines):
        self._issues = list(issues or [])
        self.list.clear()
        if not self._issues:
            self.title_label.setText("没发现需要提醒的排版问题")
            item = QListWidgetItem("文档读起来挺整齐，没有发现中英文间距或中文标点的问题。")
            item.setFlags(Qt.ItemFlag.NoItemFlags)
            self.list.addItem(item)
            self.jump_btn.setEnabled(False)
            return

        self.title_label.setText(f"发现 {len(self._issues)} 处可以商量的地方")
        self.jump_btn.setEnabled(True)
        for issue in self._issues:
            snippet = lines[issue.line].strip() if issue.line < len(lines) else ""
            if len(snippet) > 90:
                snippet = snippet[:90] + "…"
            item = QListWidgetItem(
                f"第 {issue.line + 1} 行 · {issue.message}\n    {snippet}")
            item.setData(Qt.ItemDataRole.UserRole, (issue.line, issue.col))
            self.list.addItem(item)
        self.list.setCurrentRow(0)

    def _jump_item(self, item):
        if item is None or not self._on_jump:
            return
        pos = item.data(Qt.ItemDataRole.UserRole)
        if pos:
            self._on_jump(int(pos[0]), int(pos[1]))

    def _rescan(self):
        if self._on_rescan:
            self._on_rescan()

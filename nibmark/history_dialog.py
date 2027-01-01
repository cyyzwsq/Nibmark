# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
"""版本历史对话框：左边列快照，右边看与当前文档的差异，选中后可恢复。"""
from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPlainTextEdit,
    QVBoxLayout,
    QWidget,
)

from .history import describe, diff_lines, list_snapshots, read_snapshot


def row_labels(snapshots):
    """列表行的时间文字；同一秒内的多份快照补上毫秒，否则看起来一模一样。"""
    counts = {}
    for snap in snapshots:
        counts[snap.label] = counts.get(snap.label, 0) + 1
    labels = []
    for snap in snapshots:
        label = snap.label
        if counts[label] > 1:
            label = f"{label}.{snap.when.microsecond // 1000:03d}"
        labels.append(label)
    return labels


class HistoryDialog(QDialog):
    """选中一份快照 → 确认恢复；只读展示，不动磁盘。"""

    def __init__(self, parent, doc_path, current_text, limit=10):
        super().__init__(parent)
        self.setWindowTitle("版本历史")
        self.setModal(True)
        self.resize(880, 560)
        self._snapshots = list_snapshots(doc_path)
        self._current = current_text or ""
        self._chosen = None

        root = QVBoxLayout(self)
        root.setContentsMargins(14, 12, 14, 12)
        root.setSpacing(8)

        head = QLabel(
            f"每次保存都会留一份，最多 {limit} 份。" if self._snapshots
            else "这个文档还没有历史版本。保存一次之后再来看看。")
        head.setObjectName("hintLabel")
        head.setWordWrap(True)
        root.addWidget(head)

        body = QHBoxLayout()
        body.setSpacing(10)

        self.list = QListWidget()
        self.list.setObjectName("historyList")
        self.list.setMinimumWidth(210)
        self.list.setMaximumWidth(280)
        for snap, label in zip(self._snapshots, row_labels(self._snapshots)):
            item = QListWidgetItem(f"{label}   {snap.size_text}")
            item.setData(Qt.ItemDataRole.UserRole, snap)
            self.list.addItem(item)
        self.list.currentItemChanged.connect(self._on_pick)
        body.addWidget(self.list, 0)

        right = QWidget()
        rbox = QVBoxLayout(right)
        rbox.setContentsMargins(0, 0, 0, 0)
        rbox.setSpacing(6)
        tools = QHBoxLayout()
        tools.setSpacing(8)
        self.diff_check = QCheckBox("只看与当前文档的差异")
        self.diff_check.setChecked(True)
        self.diff_check.toggled.connect(self._refresh_preview)
        tools.addWidget(self.diff_check)
        tools.addStretch(1)
        self.summary = QLabel("")
        self.summary.setObjectName("hintLabel")
        tools.addWidget(self.summary)
        rbox.addLayout(tools)

        self.preview = QPlainTextEdit()
        self.preview.setReadOnly(True)
        self.preview.setObjectName("historyPreview")
        self.preview.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        rbox.addWidget(self.preview, 1)
        body.addWidget(right, 1)
        root.addLayout(body, 1)

        buttons = QDialogButtonBox()
        self.restore_btn = buttons.addButton("恢复此版本", QDialogButtonBox.ButtonRole.AcceptRole)
        self.restore_btn.setAutoDefault(False)   # 回车不该顺手把旧版本盖上来
        self.restore_btn.setDefault(False)
        buttons.addButton("关闭", QDialogButtonBox.ButtonRole.RejectRole)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        root.addWidget(buttons)

        self.restore_btn.setEnabled(bool(self._snapshots))
        if self._snapshots:
            self.list.setCurrentRow(0)
        else:
            self.preview.setPlainText("（没有可预览的内容）")

    # ------------------------------------------------------------ 内部
    def _on_pick(self, current, _previous=None):
        self.restore_btn.setEnabled(current is not None)
        self._refresh_preview()

    def _selected(self):
        item = self.list.currentItem()
        return item.data(Qt.ItemDataRole.UserRole) if item else None

    def _refresh_preview(self, _state=None):
        snap = self._selected()
        if snap is None:
            self.preview.setPlainText("（没有可预览的内容）")
            self.summary.setText("")
            return
        try:
            text = read_snapshot(snap)
        except OSError as e:
            self.preview.setPlainText(f"读取失败：{e}")
            self.summary.setText("")
            return
        if self.diff_check.isChecked():
            lines, added, removed = diff_lines(text, self._current)
            self.summary.setText(describe(lines, added, removed))
            self.preview.setPlainText("\n".join(lines) if lines else "（这个版本与当前文档一致）")
        else:
            self.summary.setText(f"{len(text)} 字符")
            self.preview.setPlainText(text)

    def chosen_text(self):
        return self._chosen

    def accept(self):
        snap = self._selected()
        if snap is None:
            super().accept()
            return
        try:
            self._chosen = read_snapshot(snap)
        except OSError:
            self._chosen = None
        super().accept()

# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
"""自定义快捷键对话框：命令表、逐条改键、恢复默认、冲突提示。"""
from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
)

from .shortcuts import conflicts, portable


class ShortcutsDialog(QDialog):
    """rows: [(命令 id, 显示名, 默认键位, 当前键位)]，按菜单顺序传进来。"""

    def __init__(self, parent=None, rows=()):
        super().__init__(parent)
        self.setWindowTitle("自定义快捷键")
        self.setModal(True)
        self.resize(620, 560)
        self._rows = list(rows)
        self._defaults = {cid: portable(seq) for cid, _l, seq, _c in self._rows}

        root = QVBoxLayout(self)
        root.setContentsMargins(14, 12, 14, 12)
        root.setSpacing(8)

        head = QLabel("改完点「确定」立刻生效，并记在设置里。"
                      "按退格或 Delete 可以取消某条命令的键位。")
        head.setObjectName("hintLabel")
        head.setWordWrap(True)
        root.addWidget(head)

        self.filter = QLineEdit()
        self.filter.setPlaceholderText("筛选命令，例如「保存」「pdf」")
        self.filter.setClearButtonEnabled(True)
        root.addWidget(self.filter)

        self.table = QTableWidget(len(self._rows), 3)
        self.table.setHorizontalHeaderLabels(["命令", "快捷键", "默认"])
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setAlternatingRowColors(True)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Fixed)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.Fixed)
        self.table.setColumnWidth(1, 170)
        self.table.setColumnWidth(2, 150)
        self._editors = {}
        for row, (cid, label, default, current) in enumerate(self._rows):
            name = QTableWidgetItem(label)
            name.setData(Qt.ItemDataRole.UserRole, cid)
            self.table.setItem(row, 0, name)
            edit = QLineEdit(portable(current))
            edit.setPlaceholderText("未绑定")
            edit.setClearButtonEnabled(True)
            self._editors[cid] = edit
            self.table.setCellWidget(row, 1, edit)
            hint = QTableWidgetItem(portable(default) or "—")
            hint.setFlags(Qt.ItemFlag.ItemIsEnabled)
            self.table.setItem(row, 2, hint)
        root.addWidget(self.table, 1)
        self.filter.textChanged.connect(self._apply_filter)

        note_row = QHBoxLayout()
        note_row.setContentsMargins(0, 4, 0, 0)
        self.note = QLabel("")
        self.note.setObjectName("hintLabel")
        self.note.setWordWrap(True)
        note_row.addWidget(self.note, 1)
        self.reset_btn = QPushButton("恢复默认")
        self.reset_btn.clicked.connect(self._reset_all)
        note_row.addWidget(self.reset_btn)
        root.addLayout(note_row)

        box = QDialogButtonBox()
        box.addButton("确定", QDialogButtonBox.ButtonRole.AcceptRole)
        box.addButton("取消", QDialogButtonBox.ButtonRole.RejectRole)
        box.accepted.connect(self.accept)
        box.rejected.connect(self.reject)
        root.addWidget(box)

        for cid, _label, _default, _current in self._rows:
            self._editors[cid].textChanged.connect(self._refresh_note)
        self._refresh_note()

    # ---------------------------------------------------------------- 内部
    def _apply_filter(self, text):
        needle = (text or "").strip().lower()
        for row in range(self.table.rowCount()):
            item = self.table.item(row, 0)
            label = item.text().lower() if item else ""
            seq = self._editors[self._rows[row][0]].text().lower()
            self.table.setRowHidden(
                row, bool(needle) and needle not in label and needle not in seq)

    def _mapping(self):
        out = {}
        for cid, _label, _default, _current in self._rows:
            out[cid] = portable(self._editors[cid].text())
        return out

    def _refresh_note(self, *_args):
        mapping = self._mapping()
        found = conflicts(mapping)
        if not found:
            changed = sum(1 for cid in mapping if mapping[cid] != self._defaults[cid])
            self.note.setText(f"已改动 {changed} 条" if changed else "还没改动任何键位")
            return
        labels = {cid: label for cid, label, _d, _c in self._rows}
        parts = [f"{seq} 绑给了 {'、'.join(labels.get(i, i) for i in ids)}"
                 for seq, ids in found]
        self.note.setText("键位重复：" + "；".join(parts))

    def _reset_all(self):
        for cid, editor in self._editors.items():
            editor.setText(self._defaults.get(cid, ""))
        self._refresh_note()

    # ---------------------------------------------------------------- 结果
    def mapping(self):
        """只返回与默认不同的那几条，存下来的设置不会越堆越大。"""
        mapping = self._mapping()
        return {cid: seq for cid, seq in mapping.items()
                if seq != self._defaults.get(cid)}

    def labels(self):
        return {cid: label for cid, label, _d, _c in self._rows}

    def conflicts_text(self):
        labels = self.labels()
        parts = [f"{seq} 同时绑给了 " + "、".join(labels.get(i, i) for i in ids)
                 for seq, ids in conflicts(self._mapping())]
        return "；".join(parts)

    def accept(self):
        if self.conflicts_text():
            # 冲突不拦着用户，但要说清楚：Qt 遇到同一键位会按动作顺序挑一个
            from PyQt6.QtWidgets import QMessageBox
            box = QMessageBox(self)
            box.setIcon(QMessageBox.Icon.Warning)
            box.setWindowTitle("键位重复")
            box.setText("有多个命令绑了同一个键位，同时生效时只有一个会触发。")
            box.setInformativeText(self.conflicts_text())
            box.setStandardButtons(QMessageBox.StandardButton.Ok
                                   | QMessageBox.StandardButton.Cancel)
            if box.exec() != QMessageBox.StandardButton.Ok:
                return
        super().accept()

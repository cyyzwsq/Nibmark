# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
"""导出 PDF 前的一张选项卡：纸张、方向、页边距、页码与页眉。

只负责"选参数"和"把参数换成 QPageLayout"，不碰渲染与写文件，
方便单独测。选择结果由调用方存进 QSettings。
"""
from PyQt6.QtCore import QMarginsF, Qt
from PyQt6.QtGui import QPageLayout, QPageSize
from PyQt6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QGridLayout,
    QLabel,
    QVBoxLayout,
    QWidget,
)

PAPERS = (
    ("A4", "A4（210 × 297 mm）"),
    ("A5", "A5（148 × 210 mm）"),
    ("B5", "B5（176 × 250 mm）"),
    ("Letter", "Letter（216 × 279 mm）"),
)
MARGINS = (12, 20, 25)
DEFAULT_OPTIONS = {
    "paper": "A4",
    "landscape": False,
    "margin": 12,
    "page_number": True,
    "title_header": False,
}
_PAGE_IDS = {
    "A4": QPageSize.PageSizeId.A4,
    "A5": QPageSize.PageSizeId.A5,
    "B5": QPageSize.PageSizeId.B5,
    "Letter": QPageSize.PageSizeId.Letter,
}


def build_layout(paper="A4", landscape=False, margin=12):
    """按选项拼出 QPageLayout；未知纸张回落 A4，非法边距回落 12 mm。"""
    size_id = _PAGE_IDS.get(str(paper), QPageSize.PageSizeId.A4)
    try:
        mm = float(margin)
    except (TypeError, ValueError):
        mm = 12.0
    mm = max(0.0, min(mm, 40.0))
    orientation = (QPageLayout.Orientation.Landscape if landscape
                   else QPageLayout.Orientation.Portrait)
    return QPageLayout(QPageSize(size_id), orientation,
                       QMarginsF(mm, mm, mm, mm), QPageLayout.Unit.Millimeter)


class PdfExportDialog(QDialog):
    """返回 options()：纸张/方向/边距/页码/页眉。"""

    def __init__(self, parent=None, paper="A4", landscape=False, margin=12,
                 page_number=True, title_header=False):
        super().__init__(parent)
        self.setWindowTitle("导出 PDF")
        self.setModal(True)
        self.setMinimumWidth(420)

        root = QVBoxLayout(self)
        root.setContentsMargins(16, 14, 16, 12)
        root.setSpacing(10)

        tip = QLabel("这里的版式只作用于导出的 PDF，屏幕上的预览宽度不变。")
        tip.setObjectName("hintLabel")
        tip.setWordWrap(True)
        root.addWidget(tip)

        grid = QGridLayout()
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(8)

        grid.addWidget(QLabel("纸张"), 0, 0)
        self.paper_combo = QComboBox()
        for key, label in PAPERS:
            self.paper_combo.addItem(label, key)
        idx = self.paper_combo.findData(paper)
        self.paper_combo.setCurrentIndex(max(idx, 0))
        grid.addWidget(self.paper_combo, 0, 1)

        grid.addWidget(QLabel("方向"), 1, 0)
        self.orient_combo = QComboBox()
        self.orient_combo.addItem("纵向", False)
        self.orient_combo.addItem("横向", True)
        self.orient_combo.setCurrentIndex(1 if landscape else 0)
        grid.addWidget(self.orient_combo, 1, 1)

        grid.addWidget(QLabel("页边距"), 2, 0)
        self.margin_combo = QComboBox()
        for mm in MARGINS:
            self.margin_combo.addItem(f"{mm} mm", mm)
        idx = self.margin_combo.findData(margin)
        self.margin_combo.setCurrentIndex(max(idx, 0))
        grid.addWidget(self.margin_combo, 2, 1)
        grid.setColumnStretch(2, 1)
        root.addLayout(grid)

        opts = QWidget()
        box = QVBoxLayout(opts)
        box.setContentsMargins(0, 4, 0, 0)
        box.setSpacing(4)
        self.page_number_check = QCheckBox("页脚显示页码（第 N / M 页）")
        self.page_number_check.setChecked(bool(page_number))
        self.header_check = QCheckBox("页眉显示文档标题")
        self.header_check.setChecked(bool(title_header))
        box.addWidget(self.page_number_check)
        box.addWidget(self.header_check)
        root.addWidget(opts)

        hint = QLabel("页码需要 pypdf（已在依赖里）。缺失时会跳过页码，PDF 照常导出。")
        hint.setObjectName("hintLabel")
        hint.setWordWrap(True)
        root.addWidget(hint)

        self.remember_check = QCheckBox("记住这些设置")
        self.remember_check.setChecked(True)
        root.addWidget(self.remember_check)

        buttons = QDialogButtonBox()
        buttons.addButton("导出…", QDialogButtonBox.ButtonRole.AcceptRole)
        buttons.addButton("取消", QDialogButtonBox.ButtonRole.RejectRole)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        root.addWidget(buttons)

        self.setWindowFlag(Qt.WindowType.WindowContextHelpButtonHint, False)

    def options(self):
        return {
            "paper": self.paper_combo.currentData() or "A4",
            "landscape": bool(self.orient_combo.currentData()),
            "margin": int(self.margin_combo.currentData() or 12),
            "page_number": self.page_number_check.isChecked(),
            "title_header": self.header_check.isChecked(),
        }

    def should_remember(self):
        return self.remember_check.isChecked()

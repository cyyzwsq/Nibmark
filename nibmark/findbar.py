# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
"""文档内查找栏：编辑器顶部那一行，只管摆控件和抛信号。

和侧栏的文件夹搜索（search_panel.py）故意共用一套交互：选项一律做成可切换的
小方块按钮（`Aa` / `全词` / `正则`），顺序、文案、tooltip 一致；输入框都带清除按钮。
这样用户在“当前文档”和“整个文件夹”之间切换时不用重新找按钮。

查找/替换的动作逻辑在 find_ops.FindMixin 里，本文件不碰文档内容。
"""
from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QToolButton,
)


class FindBar(QFrame):
    """编辑器内的查找替换条。控件名与 findtools 的读法保持一致。"""

    goto_requested = pyqtSignal(bool)      # True = 往前找
    replace_requested = pyqtSignal()
    replace_all_requested = pyqtSignal()
    close_requested = pyqtSignal()
    query_changed = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("findBar")
        self.setVisible(False)

        row = QHBoxLayout(self)
        row.setContentsMargins(12, 6, 12, 6)
        row.setSpacing(6)

        self.find_edit = QLineEdit()
        self.find_edit.setPlaceholderText("查找内容")
        self.find_edit.setMinimumWidth(150)
        self.find_edit.setClearButtonEnabled(True)
        self.find_edit.returnPressed.connect(lambda: self.goto_requested.emit(False))
        self.find_edit.textChanged.connect(self.query_changed)
        self.find_edit.textChanged.connect(self._on_query_text_changed)

        self.find_count = QLabel("0/0")
        self.find_count.setObjectName("findCount")
        self.find_count.setMinimumWidth(54)
        self.find_count.setAlignment(Qt.AlignmentFlag.AlignCenter)

        row.addWidget(QLabel("查找"))
        row.addWidget(self.find_edit)
        row.addWidget(self.find_count)
        row.addWidget(self._flat("↑", "上一个（Shift+F3）",
                                lambda: self.goto_requested.emit(True)))
        row.addWidget(self._flat("↓", "下一个（F3）",
                                lambda: self.goto_requested.emit(False)))

        row.addSpacing(10)
        row.addWidget(QLabel("替换"))
        self.replace_edit = QLineEdit()
        self.replace_edit.setPlaceholderText("替换为（正则模式下可用 \\1 引用分组）")
        self.replace_edit.setMinimumWidth(150)
        self.replace_edit.setClearButtonEnabled(True)
        self.replace_edit.returnPressed.connect(self.replace_requested)
        row.addWidget(self.replace_edit)
        row.addWidget(self._flat("替换", "替换当前这一处", self.replace_requested.emit))
        row.addWidget(self._flat("全部替换", "替换当前文档里的全部匹配",
                                 self.replace_all_requested.emit))

        self.case_box = self._opt("Aa", "区分大小写")
        self.whole_box = self._opt("全词", "只匹配完整的英文单词；正则模式下由表达式自己控制边界")
        self.regex_box = self._opt("正则", "按正则表达式查找；替换时支持 \\1 分组引用")
        self.regex_box.toggled.connect(self._on_regex_toggled)
        row.addWidget(self.case_box)
        row.addWidget(self.whole_box)
        row.addWidget(self.regex_box)

        row.addStretch(1)
        row.addWidget(self._flat("✕", "关闭（Esc）", self.close_requested.emit))

    # ------------------------------------------------------------ 内部
    def _flat(self, text, tip, emit):
        """emit 要写成 `信号.emit`，不要直接把信号对象当可调用对象传进来。"""
        b = QToolButton()
        b.setObjectName("flatBtn")
        b.setText(text)
        b.setToolTip(tip)
        b.setCursor(Qt.CursorShape.PointingHandCursor)
        b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        b.clicked.connect(lambda _=False: emit())
        return b

    def _opt(self, text, tip):
        b = QToolButton()
        b.setObjectName("searchOpt")
        b.setText(text)
        b.setToolTip(tip)
        b.setCheckable(True)
        b.setMinimumWidth(34)
        b.setCursor(Qt.CursorShape.PointingHandCursor)
        b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        b.toggled.connect(self.query_changed)
        return b

    def _on_regex_toggled(self, on):
        # 正则模式下“全词匹配”没有意义，由正则自己控制边界
        self.whole_box.setEnabled(not on)

    def _on_query_text_changed(self, _text):
        # 换了内容就重置计数，避免停在上一轮的「3/17」上误导人
        self.find_count.setText("0/0")

    # ------------------------------------------------------------ 对外
    def show_mode(self, replace=False):
        """显示查找栏，并把焦点放到对应输入框。"""
        self.setVisible(True)
        field = self.replace_edit if replace else self.find_edit
        field.setFocus()
        field.selectAll()
        return field

    def set_count(self, current=0, total=0):
        self.find_count.setText(f"{current}/{total}" if total else "0/0")

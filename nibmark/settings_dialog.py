# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
"""偏好设置对话框：外观 + 编辑器 + 图片与保存三页。"""
import os
from pathlib import Path

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QRadioButton,
    QSpinBox,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from .config import (
    DEFAULT_FONT_SIZE,
    FONT_SIZE_MAX,
    FONT_SIZE_MIN,
    PREVIEW_WIDTH_DEFAULT,
    PREVIEW_WIDTH_MAX,
    PREVIEW_WIDTH_MIN,
    PREVIEW_WIDTH_OPTIONS,
    TARGET_WORDS_MAX,
)
from .images import (
    MODE_CUSTOM,
    MODE_DOC_ASSETS,
    MODE_DOC_FOLDER,
    MODE_LABELS,
    NAMING_LABELS,
    NAMING_UUID,
)


class SettingsDialog(QDialog):
    """返回值用 image_settings() / editor_settings() / autosave_seconds() 取。"""

    def __init__(self, parent=None, mode=MODE_DOC_ASSETS, folder="",
                 naming=NAMING_UUID, autosave=30,
                 font_size=DEFAULT_FONT_SIZE, word_wrap=True, syntax_highlight=True,
                 line_numbers=True, target_words=0,
                 theme="default", themes=(), preview_width=PREVIEW_WIDTH_DEFAULT,
                 image_compress=True, auto_pair=True):
        super().__init__(parent)
        self.setWindowTitle("设置")
        self.setMinimumWidth(560)
        self.setModal(True)

        root = QVBoxLayout(self)
        root.setContentsMargins(16, 12, 16, 12)
        root.setSpacing(10)

        self.tabs = QTabWidget()
        self.tabs.addTab(
            self._build_appearance_tab(theme, themes, preview_width), "外观")
        self.tabs.addTab(
            self._build_editor_tab(font_size, word_wrap, syntax_highlight,
                                   line_numbers, target_words, auto_pair),
            "编辑器")
        self.tabs.addTab(
            self._build_image_tab(mode, folder, naming, autosave, image_compress),
            "图片与保存")
        root.addWidget(self.tabs, 1)

        box = QDialogButtonBox()
        self.reset_btn = box.addButton("恢复默认", QDialogButtonBox.ButtonRole.ResetRole)
        box.addButton("确定", QDialogButtonBox.ButtonRole.AcceptRole)
        box.addButton("取消", QDialogButtonBox.ButtonRole.RejectRole)
        self.reset_btn.clicked.connect(self._reset)
        box.accepted.connect(self.accept)
        box.rejected.connect(self.reject)
        root.addWidget(box)

        self._sync_enabled()

    # ---------------------------------------------------------------- 外观页
    def _build_appearance_tab(self, theme, themes, preview_width):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(14, 14, 14, 12)
        layout.setSpacing(8)

        layout.addWidget(self._tip("这些选项只影响屏幕上看稿的观感，"
                                   "不会改动 Markdown，也不改变导出的 PDF / HTML / Word。"))

        theme_row = QHBoxLayout()
        theme_row.setContentsMargins(0, 6, 0, 0)
        theme_row.addWidget(QLabel("主题"))
        self.theme_combo = QComboBox()
        self.theme_combo.setMinimumWidth(240)
        self.theme_combo.setMaximumWidth(380)
        entries = list(themes) or [("default", "默认", "内置主题")]
        last_group = None
        for key, label, group in entries:
            group = group or "内置主题"
            if last_group is not None and group != last_group:
                self.theme_combo.insertSeparator(self.theme_combo.count())
            if group != last_group:
                self.theme_combo.addItem(f"— {group} —", None)
                header = self.theme_combo.model().item(self.theme_combo.count() - 1)
                if header is not None:
                    header.setEnabled(False)
                last_group = group
            self.theme_combo.addItem(label, key)
            self.theme_combo.setItemData(self.theme_combo.count() - 1,
                                         f"主题标识：{key}",
                                         Qt.ItemDataRole.ToolTipRole)
        idx = self.theme_combo.findData(theme)
        self.theme_combo.setCurrentIndex(max(idx, 0))
        theme_row.addWidget(self.theme_combo)
        theme_row.addStretch(1)
        layout.addLayout(theme_row)
        layout.addWidget(self._tip("与菜单栏右上角的主题下拉同步。"
                                   "「内置」是程序自带配色，「随包」是随安装包分发的 CSS，"
                                   "「我的主题」是你自己放进主题目录的文件。"))

        width_row = QHBoxLayout()
        width_row.setContentsMargins(0, 8, 0, 0)
        width_row.addWidget(QLabel("预览宽度"))
        self.width_combo = QComboBox()
        self.width_combo.setMinimumWidth(180)
        for label, value in PREVIEW_WIDTH_OPTIONS:
            text = "铺满（随窗口）" if value <= 0 else f"{label}（{value} px）"
            self.width_combo.addItem(text, value)
        try:
            width = int(preview_width)
        except (TypeError, ValueError):
            width = PREVIEW_WIDTH_DEFAULT
        width = max(PREVIEW_WIDTH_MIN, min(PREVIEW_WIDTH_MAX, width))
        idx = self.width_combo.findData(width)
        if idx < 0:
            # 兼容旧配置或手工改过的值：留一个自定义档，不悄悄改掉
            self.width_combo.addItem(f"自定义（{width} px）", width)
            idx = self.width_combo.count() - 1
        self.width_combo.setCurrentIndex(idx)
        width_row.addWidget(self.width_combo)
        width_row.addStretch(1)
        layout.addLayout(width_row)

        self.width_note = QLabel("")
        self.width_note.setObjectName("hintLabel")
        self.width_note.setWordWrap(True)
        layout.addWidget(self.width_note)
        self.width_combo.currentIndexChanged.connect(self._sync_width_note)
        self._sync_width_note()

        layout.addStretch(1)
        return page

    def _sync_width_note(self):
        value = self.width_combo.currentData()
        try:
            width = int(value)
        except (TypeError, ValueError):
            width = PREVIEW_WIDTH_DEFAULT
        if width <= 0:
            text = "正文铺满预览区，适合宽屏对照大表格或长代码；行太长时眼睛容易跑行。"
        else:
            chars = max(1, width // 16)
            text = (f"当前版心 {width} px，约 {chars} 个汉字一行；"
                    "中文长文一般 35～60 字最舒服。窗口变窄时仍会自动收窄，不会溢出。")
        self.width_note.setText(text)

    # ---------------------------------------------------------------- 编辑器页
    def _build_editor_tab(self, font_size, word_wrap, syntax_highlight, line_numbers,
                          target_words=0, auto_pair=True):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(14, 14, 14, 12)
        layout.setSpacing(8)

        layout.addWidget(self._tip("这些选项只影响写的时候看着舒不舒服，不会改动 Markdown 内容。"))

        size_row = QHBoxLayout()
        size_row.setContentsMargins(0, 4, 0, 0)
        size_row.addWidget(QLabel("字号"))
        self.font_spin = QSpinBox()
        self.font_spin.setRange(FONT_SIZE_MIN, FONT_SIZE_MAX)
        self.font_spin.setSuffix(" pt")
        try:
            value = int(font_size)
        except (TypeError, ValueError):
            value = DEFAULT_FONT_SIZE
        self.font_spin.setValue(max(FONT_SIZE_MIN, min(FONT_SIZE_MAX, value)))
        size_row.addWidget(self.font_spin)
        size_row.addWidget(self._tip("按 Ctrl+= 放大、Ctrl+- 缩小，Ctrl+Shift+0 复原"))
        size_row.addStretch(1)
        layout.addLayout(size_row)

        self.wrap_check = QCheckBox("自动换行（Alt+Z）")
        self.wrap_check.setChecked(bool(word_wrap))
        layout.addWidget(self.wrap_check)

        self.syntax_check = QCheckBox("Markdown 语法高亮")
        self.syntax_check.setChecked(bool(syntax_highlight))
        layout.addWidget(self.syntax_check)
        layout.addWidget(self._tip("标题、引用、列表、代码块、行内代码、链接与公式会按当前主题上色。"))

        self.lineno_check = QCheckBox("显示行号与当前行底色")
        self.lineno_check.setChecked(bool(line_numbers))
        layout.addWidget(self.lineno_check)
        layout.addWidget(self._tip("行号栏随字号一起缩放；当前行用主题色的浅底色标出来。"))

        self.pair_check = QCheckBox("括号与引号自动配对")
        self.pair_check.setChecked(bool(auto_pair))
        layout.addWidget(self.pair_check)
        layout.addWidget(self._tip("敲 ( [ { ` \" ' 时自动补后半，光标停在中间；"
                                   "选中文字再敲则整体包起来。跟在文字后面的括号不补，"
                                   "以免写 (word 时被强行收尾。视图菜单里也有开关。"))

        target_row = QHBoxLayout()
        target_row.setContentsMargins(0, 6, 0, 0)
        target_row.addWidget(QLabel("写作目标"))
        self.target_spin = QSpinBox()
        self.target_spin.setRange(0, TARGET_WORDS_MAX)
        self.target_spin.setSingleStep(100)
        self.target_spin.setSuffix(" 字")
        try:
            target = int(target_words)
        except (TypeError, ValueError):
            target = 0
        self.target_spin.setValue(max(0, min(TARGET_WORDS_MAX, target)))
        target_row.addWidget(self.target_spin)
        target_row.addStretch(1)
        layout.addLayout(target_row)
        layout.addWidget(self._tip("0 表示不设目标；设了以后状态栏显示「已写 / 目标 · 百分比」。"
                                   "目标按不含空格的字数计算，只影响显示，不写进 Markdown 文件。"))

        layout.addStretch(1)
        return page

    # ---------------------------------------------------------------- 图片页
    def _build_image_tab(self, mode, folder, naming, autosave, compress=True):
        page = QWidget()
        root = QVBoxLayout(page)
        root.setContentsMargins(14, 14, 14, 12)
        root.setSpacing(10)

        root.addWidget(self._tip("插入图片（粘贴截图、拖入文件、菜单插入）时，"
                                 "图片存到哪里。"))

        grid = QGridLayout()
        grid.setContentsMargins(0, 2, 0, 0)
        grid.setVerticalSpacing(6)
        grid.setHorizontalSpacing(10)

        self._group = QButtonGroup(self)
        self._radios = {}
        for row, (key, label, desc) in enumerate(MODE_LABELS):
            rb = QRadioButton(label)
            rb.setChecked(key == mode)
            rb.toggled.connect(self._sync_enabled)
            self._group.addButton(rb)
            self._radios[key] = rb
            grid.addWidget(rb, row, 0, Qt.AlignmentFlag.AlignTop)
            hint = QLabel(desc)
            hint.setObjectName("hintLabel")
            hint.setWordWrap(True)
            grid.addWidget(hint, row, 1)

        root.addLayout(grid)

        self.folder_edit = QLineEdit(folder)
        self.folder_edit.setPlaceholderText("例如 D:/Pictures/md 或 %USERPROFILE%/图片/md")
        self.browse_btn = QPushButton("浏览…")
        self.browse_btn.clicked.connect(self._browse)
        row = QHBoxLayout()
        row.setContentsMargins(20, 0, 0, 0)
        row.addWidget(QLabel("目录"))
        row.addWidget(self.folder_edit, 1)
        row.addWidget(self.browse_btn)
        root.addLayout(row)

        name_row = QHBoxLayout()
        name_row.setContentsMargins(20, 6, 0, 0)
        name_row.addWidget(QLabel("文件名"))
        self.naming_combo = QComboBox()
        for key, label, desc in NAMING_LABELS:
            self.naming_combo.addItem(label, key)
            self.naming_combo.setItemData(self.naming_combo.count() - 1, desc,
                                          Qt.ItemDataRole.ToolTipRole)
        idx = self.naming_combo.findData(naming)
        self.naming_combo.setCurrentIndex(max(idx, 0))
        name_row.addWidget(self.naming_combo, 1)
        root.addLayout(name_row)

        self.note = QLabel("")
        self.note.setObjectName("hintLabel")
        self.note.setWordWrap(True)
        root.addWidget(self.note)

        self.compress_check = QCheckBox("粘贴 / 拖入大图时自动压缩（长边上限 1920 px）")
        self.compress_check.setChecked(bool(compress))
        root.addWidget(self.compress_check)
        root.addWidget(self._tip("只压位图（PNG / JPEG / WebP / BMP），长边超过 1920 px "
                                 "才等比缩小；GIF 动图与 SVG 不处理。"))

        root.addWidget(self._tip("自动保存：定时把已命名的文档静默写回磁盘，"
                                 "不会弹出保存对话框。"))

        save_row = QHBoxLayout()
        save_row.setContentsMargins(20, 0, 0, 0)
        self.autosave_check = QCheckBox("启用自动保存，每")
        self.autosave_spin = QSpinBox()
        self.autosave_spin.setRange(5, 600)
        self.autosave_spin.setSuffix(" 秒")
        self.autosave_spin.setValue(autosave if autosave > 0 else 30)
        self.autosave_check.setChecked(autosave > 0)
        self.autosave_spin.setEnabled(autosave > 0)
        self.autosave_check.toggled.connect(self.autosave_spin.setEnabled)
        save_row.addWidget(self.autosave_check)
        save_row.addWidget(self.autosave_spin)
        save_row.addStretch(1)
        root.addLayout(save_row)

        root.addStretch(1)
        return page

    # ---------------------------------------------------------------- 内部
    def _tip(self, text):
        lb = QLabel(text)
        lb.setObjectName("hintLabel")
        lb.setWordWrap(True)
        return lb

    def _current_mode(self):
        for key, rb in self._radios.items():
            if rb.isChecked():
                return key
        return MODE_DOC_ASSETS

    def _sync_enabled(self):
        custom = self._current_mode() == MODE_CUSTOM
        self.folder_edit.setEnabled(custom)
        self.browse_btn.setEnabled(custom)
        if custom:
            self.note.setText("链接会按图片与文档的相对关系自动计算；"
                              "如果图片在另一个盘，会自动写成绝对路径。")
        elif self._current_mode() == MODE_DOC_FOLDER:
            self.note.setText("每篇文档一个同名文件夹，把 note.md 和 note.assets "
                              "一起拷走就能移动。")
        else:
            self.note.setText("最省事的做法：图片和文档放在一起，"
                              "整个目录拷走图片也不会丢。")

    def _browse(self):
        start = self.folder_edit.text().strip() or str(Path.home())
        d = QFileDialog.getExistingDirectory(self, "选择图片目录", start)
        if d:
            self.folder_edit.setText(str(Path(d)))

    def _reset(self):
        idx = self.theme_combo.findData("default")
        if idx >= 0:
            self.theme_combo.setCurrentIndex(idx)
        idx = self.width_combo.findData(PREVIEW_WIDTH_DEFAULT)
        if idx >= 0:
            self.width_combo.setCurrentIndex(idx)
        self._sync_width_note()
        self._radios[MODE_DOC_ASSETS].setChecked(True)
        self.folder_edit.clear()
        self.naming_combo.setCurrentIndex(0)
        self.compress_check.setChecked(True)
        self.autosave_check.setChecked(True)
        self.autosave_spin.setValue(30)
        self.font_spin.setValue(DEFAULT_FONT_SIZE)
        self.wrap_check.setChecked(True)
        self.syntax_check.setChecked(True)
        self.lineno_check.setChecked(True)
        self.pair_check.setChecked(True)
        self.target_spin.setValue(0)
        self._sync_enabled()

    # ---------------------------------------------------------------- 结果
    def autosave_seconds(self):
        """返回自动保存间隔秒数；未启用返回 0。"""
        return self.autosave_spin.value() if self.autosave_check.isChecked() else 0

    def image_settings(self):
        mode = self._current_mode()
        folder = ""
        if mode == MODE_CUSTOM:
            folder = os.path.expandvars(self.folder_edit.text().strip())
        naming = self.naming_combo.currentData() or NAMING_UUID
        return mode, folder, naming

    def image_compress(self):
        return self.compress_check.isChecked()

    def editor_settings(self):
        return {
            "font_size": self.font_spin.value(),
            "word_wrap": self.wrap_check.isChecked(),
            "syntax_highlight": self.syntax_check.isChecked(),
            "line_numbers": self.lineno_check.isChecked(),
            "auto_pair": self.pair_check.isChecked(),
            "target_words": self.target_spin.value(),
        }

    def appearance_settings(self):
        theme = self.theme_combo.currentData() or "default"
        try:
            width = int(self.width_combo.currentData())
        except (TypeError, ValueError):
            width = PREVIEW_WIDTH_DEFAULT
        return {"theme": theme, "preview_width": width}

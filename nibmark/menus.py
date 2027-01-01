# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
"""菜单栏、快捷键注册表与「自定义快捷键」。

菜单是窗口状态的"接线总表"，但本身几乎不含逻辑：这里只负责建菜单项、
把带默认键位的动作登记进命令表，并在用户改过键位后统一重套一遍。
真正的动作实现都还在 NibmarkWindow 上，`build_menubar` 只做连接。
"""
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QAction, QKeySequence
from PyQt6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QToolButton,
    QWidget,
)

from .shortcuts import resolved as resolved_shortcuts
from .shortcuts import save as save_shortcuts
from .shortcuts_dialog import ShortcutsDialog

# 「快捷键一览」对话框的内容；键位是默认值，用户改过的以菜单实际绑定为准
SHORTCUT_HELP = [
    ("文件", [
        ("新建文档", "Ctrl+N"), ("打开", "Ctrl+O"),
        ("打开文件夹", "Ctrl+Shift+E"),
        ("保存", "Ctrl+S"), ("另存为", "Ctrl+Shift+S"),
        ("导出 PDF", "Ctrl+P"), ("退出", "Ctrl+Q"),
    ]),
    ("编辑", [
        ("撤销 / 重做", "Ctrl+Z / Ctrl+Y"), ("全选", "Ctrl+A"),
        ("查找", "Ctrl+F"), ("替换", "Ctrl+H"),
        ("下一个 / 上一个", "F3 / Shift+F3"),
    ]),
    ("格式", [
        ("加粗", "Ctrl+B"), ("斜体", "Ctrl+I"),
        ("删除线", "Ctrl+Shift+X"), ("行内代码", "Ctrl+E"),
        ("代码块", "Ctrl+Shift+C"), ("插入链接", "Ctrl+K"),
        ("插入图片", "Ctrl+Shift+I"), ("插入表格", "Ctrl+Shift+T"),
    ]),
    ("段落", [
        ("标题 1 / 2 / 3", "Ctrl+1 / 2 / 3"), ("正文", "Ctrl+0"),
        ("引用", "Ctrl+Shift+Q"), ("无序列表", "Ctrl+Shift+U"),
        ("有序列表", "Ctrl+Shift+O"),
    ]),
    ("视图", [
        ("侧边栏（文件树 / 大纲）", "Ctrl+Shift+1"), ("显示预览", "Ctrl+Shift+2"),
        ("在文件夹中搜索", "Ctrl+Shift+F"),
        ("命令面板", "Ctrl+Shift+P"),
        ("专注模式", "F8"),
        ("放大 / 缩小", "Ctrl+= / Ctrl+-"), ("实际大小", "Ctrl+Shift+0"),
        ("自动换行", "Alt+Z"),
        ("下一套主题", "Ctrl+Shift+]"),
        ("全屏", "F11"),
        ("查找栏开关", "Ctrl+F"),
    ]),
    ("其他", [
        ("设置", "Ctrl+,"), ("快捷键一览", "F1"), ("退出全屏 / 关闭查找", "Esc"),
    ]),
]


class MenuBuilder:
    """按窗口实例把菜单栏建起来，并维护命令表（id → QAction）。"""

    def __init__(self, window):
        self.w = window

    # ------------------------------------------------------------ 命令表
    def act(self, menu, text, slot, shortcut=None, checkable=False, checked=False):
        w = self.w
        action = QAction(text, w)
        if shortcut:
            action.setShortcut(QKeySequence(shortcut))
            action.setShortcutContext(Qt.ShortcutContext.WindowShortcut)
        action.setCheckable(checkable)
        action.setChecked(checked)
        if slot is not None:
            action.triggered.connect(slot)
        menu.addAction(action)
        self.register_command(action, text, slot, shortcut)
        return action

    def register_command(self, action, text, slot, shortcut):
        """把带键位的动作记进命令表，供「自定义快捷键」列举与改写。

        命令 id 用槽函数名，同名的只留第一条（重复菜单项不会互相盖掉键位）。
        """
        w = self.w
        if not shortcut or slot is None:
            return
        cid = getattr(slot, "__name__", "")
        if not cid or cid in w._command_actions:
            return
        default = QKeySequence(shortcut).toString(
            QKeySequence.SequenceFormat.PortableText)
        w._command_actions[cid] = action
        w._command_labels[cid] = text
        w._command_defaults[cid] = default

    # ------------------------------------------------------------ 建菜单
    def build_menubar(self):
        w = self.w
        mb = w.menuBar()
        mb.setNativeMenuBar(False)          # 用 Qt 自绘，深色主题才生效

        # ---- 文件 ----
        m = mb.addMenu("文件(&F)")
        self.act(m, "新建", w.new_file, "Ctrl+N")
        self.act(m, "新窗口", w.new_window)
        self.act(m, "新建文件夹…", w.new_folder)
        self.act(m, "打开…", w.open_file, "Ctrl+O")
        self.act(m, "打开文件夹…", w.open_folder, "Ctrl+Shift+E")
        w.workspace_menu = m.addMenu("工作区")
        w._rebuild_workspace_menu()
        w._refresh_workspace_tree()
        w.recent_menu = m.addMenu("最近打开")
        w._rebuild_recent_menu()
        m.addSeparator()
        self.act(m, "保存", w.save_file, "Ctrl+S")
        self.act(m, "另存为…", w.save_as_file, "Ctrl+Shift+S")
        m.addSeparator()
        self.act(m, "导出 PDF…", w.export_pdf, "Ctrl+P")
        self.act(m, "导出 HTML…", w.export_html)
        self.act(m, "导出 Word…", w.export_word)
        m.addSeparator()
        self.act(m, "打开主题文件夹", w.open_theme_folder)
        m.addSeparator()
        self.act(m, "设置…", w.open_settings, "Ctrl+,")
        self.act(m, "导出设置…", w.export_settings_file)
        self.act(m, "导入设置…", w.import_settings_file)
        m.addSeparator()
        self.act(m, "版本历史…", w.open_history)
        m.addSeparator()
        self.act(m, "退出", w.close, "Ctrl+Q")

        # ---- 编辑 ----
        m = mb.addMenu("编辑(&E)")
        self.act(m, "撤销", w.editor.undo, "Ctrl+Z")
        self.act(m, "重做", w.editor.redo, "Ctrl+Y")
        m.addSeparator()
        self.act(m, "剪切", w.editor.cut, "Ctrl+X")
        self.act(m, "复制", w.editor.copy, "Ctrl+C")
        self.act(m, "粘贴", w.editor.paste, "Ctrl+V")
        self.act(m, "全选", w.editor.selectAll, "Ctrl+A")
        m.addSeparator()
        self.act(m, "查找", w.open_find, "Ctrl+F")
        self.act(m, "替换", w.open_find_replace, "Ctrl+H")
        # 查找栏提示里写的是 Ctrl+G，两个键都接上
        action = self.act(m, "查找下一个", w.find_next, "F3")
        action.setShortcuts([QKeySequence("F3"), QKeySequence("Ctrl+G")])
        action = self.act(m, "查找上一个", w.find_prev, "Shift+F3")
        action.setShortcuts([QKeySequence("Shift+F3"), QKeySequence("Ctrl+Shift+G")])
        m.addSeparator()
        self.act(m, "在文件夹中搜索", w.open_search, "Ctrl+Shift+F")
        m.addSeparator()
        self.act(m, "中文排版检查", w.open_typography_check, "F7")

        # ---- 格式 ----
        m = mb.addMenu("格式(&O)")
        self.act(m, "加粗", w.fmt_bold, "Ctrl+B")
        self.act(m, "斜体", w.fmt_italic, "Ctrl+I")
        self.act(m, "删除线", w.fmt_strike, "Ctrl+Shift+X")
        m.addSeparator()
        self.act(m, "行内代码", w.fmt_inline_code, "Ctrl+E")
        self.act(m, "代码块", w.fmt_code_block, "Ctrl+Shift+C")
        m.addSeparator()
        self.act(m, "插入链接", w.fmt_link, "Ctrl+K")
        self.act(m, "插入图片", w.fmt_image, "Ctrl+Shift+I")
        self.act(m, "插入表格", w.fmt_table, "Ctrl+Shift+T")

        # ---- 段落 ----
        m = mb.addMenu("段落(&P)")
        self.act(m, "标题 1", w.fmt_h1, "Ctrl+1")
        self.act(m, "标题 2", w.fmt_h2, "Ctrl+2")
        self.act(m, "标题 3", w.fmt_h3, "Ctrl+3")
        self.act(m, "正文", w.fmt_paragraph, "Ctrl+0")
        m.addSeparator()
        self.act(m, "引用", w.fmt_quote, "Ctrl+Shift+Q")
        self.act(m, "无序列表", w.fmt_list, "Ctrl+Shift+U")
        self.act(m, "有序列表", w.fmt_ordered_list, "Ctrl+Shift+O")

        # ---- 视图 ----
        m = mb.addMenu("视图(&V)")
        self.act(m, "命令面板", w.open_command_palette, "Ctrl+Shift+P")
        m.addSeparator()
        w.act_outline = self.act(m, "侧边栏", w.toggle_outline,
                                 "Ctrl+Shift+1", checkable=True, checked=True)
        w.act_preview = self.act(m, "预览", w.toggle_preview,
                                 "Ctrl+Shift+2", checkable=True, checked=True)
        w.act_toolbar = self.act(m, "格式工具条", w.toggle_format_bar,
                                 checkable=True, checked=w.format_bar_visible)
        w.act_sync_scroll = self.act(m, "同步滚动", w.toggle_sync_scroll,
                                     checkable=True, checked=w.sync_scroll)
        m.addSeparator()
        w.theme_menu = m.addMenu("主题")
        w._rebuild_theme_menu()
        self.act(m, "下一套主题", w.next_theme, "Ctrl+Shift+]")
        self.act(m, "重新加载主题", w.refresh_themes)
        m.addSeparator()
        w.act_line_numbers = self.act(m, "行号与当前行", w.toggle_line_numbers,
                                      checkable=True, checked=w.line_numbers)
        w.act_wrap = self.act(m, "自动换行", w.toggle_word_wrap, "Alt+Z",
                              checkable=True, checked=w.word_wrap)
        w.act_auto_pair = self.act(m, "括号自动配对", w.toggle_auto_pair,
                                   checkable=True, checked=w.auto_pair)
        zoom_in = self.act(m, "放大", w.zoom_in, "Ctrl+=")
        zoom_in.setShortcuts([
            QKeySequence("Ctrl+="),
            QKeySequence(Qt.Key.Key_Plus | Qt.KeyboardModifier.ControlModifier),
        ])
        self.act(m, "缩小", w.zoom_out, "Ctrl+-")
        self.act(m, "实际大小", w.zoom_reset, "Ctrl+Shift+0")
        m.addSeparator()
        w.act_focus = self.act(m, "专注模式", w.toggle_focus_mode,
                               "F8", checkable=True)
        w.act_fullscreen = self.act(m, "全屏", w.toggle_fullscreen,
                                    "F11", checkable=True)
        self.act(m, "重置布局", w.reset_layout)

        # ---- 帮助 ----
        m = mb.addMenu("帮助(&H)")
        self.act(m, "快捷键一览", w.show_shortcuts, "F1")
        self.act(m, "自定义快捷键…", w.open_shortcut_editor)
        self.act(m, "开源组件与许可", w.show_third_party_notices)
        self.act(m, "获取源码（GPLv3 要求）", w.open_source_home)
        self.act(m, "打开日志目录", w.open_log_folder)
        self.act(m, "关于 Nibmark", w.show_about)

        # ---- 菜单栏右侧：布局开关 + 主题下拉 ----
        corner = QWidget()
        ch = QHBoxLayout(corner)
        ch.setContentsMargins(0, 2, 8, 2)
        ch.setSpacing(2)

        for attr, text, tip, slot in (
            ("btn_outline", "侧栏", "显示/隐藏左侧栏（文件树 + 大纲，Ctrl+Shift+1）",
             w.toggle_outline),
            ("btn_preview", "预览", "显示/隐藏预览（Ctrl+Shift+2）", w.toggle_preview),
        ):
            b = QToolButton()
            b.setObjectName("cornerButton")
            b.setText(text)
            b.setToolTip(tip)
            b.setCheckable(True)
            b.setChecked(True)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.clicked.connect(slot)
            ch.addWidget(b)
            setattr(w, attr, b)

        ch.addSpacing(8)
        w.theme_combo = QComboBox()
        w.theme_combo.setToolTip("切换主题")
        w.rebuild_theme_combo()
        w.theme_combo.currentIndexChanged.connect(w.on_theme_changed)
        ch.addWidget(w.theme_combo)

        mb.setCornerWidget(corner, Qt.Corner.TopRightCorner)
        self.apply_shortcuts()          # 菜单建完后统一套用户改过的键位

    # ------------------------------------------------------------ 快捷键
    def apply_shortcuts(self):
        """把「默认 + 用户覆盖」算出来的键位套到动作上。

        没被改过的命令一律不动，multi-shortcut 的备用键（查找的 F3 / Ctrl+G）
        才能留住；被改过又改回去的命令，按第一次应用时记下的原始键位还原。
        """
        w = self.w
        mapping = resolved_shortcuts(w._command_defaults, w.shortcut_overrides)
        originals = getattr(w, "_shortcut_originals", None)
        if originals is None:
            originals = {}
            w._shortcut_originals = originals
        for cid, action in w._command_actions.items():
            originals.setdefault(cid, [s.toString() for s in action.shortcuts()])
        touched = set(w.shortcut_overrides) | set(getattr(w, "_shortcut_touched", ()))
        for cid in touched:
            action = w._command_actions.get(cid)
            if action is None:
                continue
            if cid in w.shortcut_overrides:
                seq = mapping.get(cid) or ""
                action.setShortcuts([QKeySequence(seq)] if seq else [])
            else:
                keep = [QKeySequence(s) for s in originals.get(cid, ()) if s]
                action.setShortcuts(keep)
        w._shortcut_touched = set(w.shortcut_overrides)
        w._shortcut_mapping = mapping

    def open_shortcut_editor(self):
        """弹「自定义快捷键」对话框，保存后立即生效。"""
        w = self.w
        rows = []
        mapping = getattr(w, "_shortcut_mapping", None) or resolved_shortcuts(
            w._command_defaults, w.shortcut_overrides)
        for cid in w._command_defaults:         # 按菜单建立顺序列，位置稳定
            rows.append((cid, w._command_labels.get(cid, cid),
                         w._command_defaults[cid], mapping.get(cid, "")))
        if not rows:
            w.statusBar().showMessage("这个版本没有可自定义的键位", 3000)
            return
        dlg = ShortcutsDialog(w, rows)
        if not dlg.exec():
            return
        w.shortcut_overrides = dlg.mapping()
        save_shortcuts(w.settings, w.shortcut_overrides)
        self.apply_shortcuts()
        changed = len(w.shortcut_overrides)
        tip = f"已保存 {changed} 条自定义键位" if changed else "已全部恢复默认键位"
        clash = dlg.conflicts_text()
        w.statusBar().showMessage(tip + ("；注意：" + clash if clash else ""), 5000)


__all__ = ["SHORTCUT_HELP", "MenuBuilder"]

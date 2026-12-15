# -*- coding: utf-8 -*-
"""主窗口：三栏布局、菜单栏、文件树、查找替换、主题与偏好。"""
import os
import re
import subprocess
import sys
import uuid
from pathlib import Path

from PyQt6.QtCore import QDir, QSettings, QSize, Qt, QTimer, QUrl
from PyQt6.QtGui import (QAction, QActionGroup, QColor, QFileSystemModel, QFont, QIcon,
                         QImage, QKeySequence, QTextCharFormat, QTextCursor,
                         QTextDocument)
from PyQt6.QtWidgets import (QApplication, QCheckBox, QComboBox, QDialog,
                             QFileDialog, QFrame, QHBoxLayout, QLabel, QLineEdit,
                             QListWidget, QListWidgetItem, QMainWindow, QMenu,
                             QMenuBar, QMessageBox, QPlainTextEdit, QPushButton,
                             QSplitter, QStackedWidget, QTextEdit, QToolButton,
                             QTreeView, QVBoxLayout, QWidget)
from PyQt6.QtWebEngineCore import QWebEngineSettings
from PyQt6.QtWebEngineWidgets import QWebEngineView

from .config import (APP_NAME, HIGHLIGHT_DIR, KEY_IMAGE_DIR, KEY_IMAGE_MODE,
                     KEY_IMAGE_NAMING, KEY_THEME, SETTINGS_APP,
                     SETTINGS_ORG, THEME_DIR, WORK_DIR, RES_DIR, __version__)
from .images import MODE_DOC_ASSETS, copy_file, save_bytes
from .render import (HAS_PYGMENTS, page_html, render_markdown, resolve_assets,
                     theme_css)
from .sample import SAMPLE_DOC
from .settings_dialog import SettingsDialog
from .themes import THEME_ORDER, THEMES, blended, build_qss, is_dark_color

SHORTCUT_HELP = [
    ("文件", [
        ("新建文档", "Ctrl+N"), ("打开", "Ctrl+O"),
        ("打开文件夹", "Ctrl+Shift+E"),
        ("保存", "Ctrl+S"), ("另存为", "Ctrl+Shift+S"),
        ("导出 PDF", "Ctrl+Shift+P"), ("退出", "Ctrl+Q"),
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
        ("插入表格", "Ctrl+Shift+T"),
    ]),
    ("段落", [
        ("标题 1 / 2 / 3", "Ctrl+1 / 2 / 3"), ("正文", "Ctrl+0"),
        ("引用", "Ctrl+Shift+Q"), ("无序列表", "Ctrl+Shift+U"),
        ("有序列表", "Ctrl+Shift+O"),
    ]),
    ("视图", [
        ("侧边栏（文件树 / 大纲）", "Ctrl+Shift+1"), ("显示预览", "Ctrl+Shift+2"),
        ("下一套主题", "Ctrl+Shift+]"),
        ("查找栏开关", "Ctrl+F"),
    ]),
    ("其他", [
        ("设置（图片位置）", "Ctrl+,"), ("快捷键一览", "F1"),
    ]),
]


def _make_settings() -> QSettings:
    return QSettings(SETTINGS_ORG, SETTINGS_APP)


class NibmarkWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(APP_NAME)
        icon_path = RES_DIR / "app.ico"
        if icon_path.is_file():
            self.setWindowIcon(QIcon(str(icon_path)))
        elif sys.platform.startswith("win"):
            self.setWindowIcon(QIcon(sys.executable))
        self.resize(1380, 920)

        self.settings = _make_settings()
        self.current_file = None
        self._dirty = False
        self.theme_name = self.settings.value(KEY_THEME, "default")
        if self.theme_name not in THEMES:
            self.theme_name = "default"

        # 图片落盘偏好
        self.image_mode = self.settings.value(KEY_IMAGE_MODE, MODE_DOC_ASSETS)
        self.image_dir = self.settings.value(KEY_IMAGE_DIR, "")
        self.image_naming = self.settings.value(KEY_IMAGE_NAMING, "uuid")

        self.assets = resolve_assets()
        self.custom_themes = {}
        self.highlight_css = {}
        self.folder_root = None
        self._pending_html = ""
        self._pending_scroll = None

        THEME_DIR.mkdir(parents=True, exist_ok=True)
        HIGHLIGHT_DIR.mkdir(parents=True, exist_ok=True)
        self.reload_theme_files()

        self.render_timer = QTimer(self)
        self.render_timer.setSingleShot(True)
        self.render_timer.setInterval(280)
        self.render_timer.timeout.connect(self.render_preview)

        self._build_ui()
        self._build_menubar()
        self._register_shortcuts()
        self._refresh_view_actions()
        self.preview.loadFinished.connect(self._on_preview_loaded)

        self.editor.setPlainText(SAMPLE_DOC)
        self._dirty = False
        self.apply_theme()
        self.render_now()

    # ------------------------------------------------------------ 构建
    def _build_ui(self):
        self.editor = QPlainTextEdit()
        self.editor.setObjectName("editor")
        self.editor.setFrameShape(QFrame.Shape.NoFrame)
        mono = QFont("Consolas")
        mono.setStyleHint(QFont.StyleHint.Monospace)
        mono.setPointSize(11)
        self.editor.setFont(mono)
        self.editor.setTabStopDistance(32)
        self.editor.setPlaceholderText("在这里写 Markdown …")
        self.editor.textChanged.connect(self.on_text_changed)
        self.editor.canInsertFromMimeData = self._can_insert_mime
        self.editor.insertFromMimeData = self._insert_mime

        # 查找替换栏
        self.find_bar = QFrame()
        self.find_bar.setObjectName("findBar")
        self.find_bar.setVisible(False)
        fb = QHBoxLayout(self.find_bar)
        fb.setContentsMargins(12, 6, 12, 6)
        fb.setSpacing(6)

        self.find_edit = QLineEdit()
        self.find_edit.setPlaceholderText("查找内容")
        self.find_edit.setMinimumWidth(150)
        self.find_edit.returnPressed.connect(self.find_next)
        self.find_edit.textChanged.connect(self.highlight_matches)

        self.replace_edit = QLineEdit()
        self.replace_edit.setPlaceholderText("替换为")
        self.replace_edit.setMinimumWidth(150)
        self.replace_edit.returnPressed.connect(self.replace_one)

        self.case_box = QCheckBox("区分大小写")
        self.case_box.stateChanged.connect(self.highlight_matches)

        self.find_count = QLabel("0/0")
        self.find_count.setMinimumWidth(54)
        self.find_count.setAlignment(Qt.AlignmentFlag.AlignCenter)

        def mk(text, slot, tip=""):
            b = QPushButton(text)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setToolTip(tip or text)
            b.clicked.connect(slot)
            return b

        fb.addWidget(QLabel("查找"))
        fb.addWidget(self.find_edit)
        fb.addWidget(self.find_count)
        fb.addWidget(mk("↑", self.find_prev, "上一个（Ctrl+Shift+G）"))
        fb.addWidget(mk("↓", self.find_next, "下一个（Ctrl+G）"))
        fb.addSpacing(10)
        fb.addWidget(QLabel("替换"))
        fb.addWidget(self.replace_edit)
        fb.addWidget(mk("替换", self.replace_one))
        fb.addWidget(mk("全部替换", self.replace_all))
        fb.addWidget(self.case_box)
        fb.addStretch(1)
        fb.addWidget(mk("✕", self.close_find, "关闭（Esc）"))

        # ---- 左侧栏：文件树 / 大纲 两个页签 ----
        left = QWidget()
        self.sidebar = left
        self.outline_panel = left          # 兼容旧名字
        left.setObjectName("outlinePane")
        lv = QVBoxLayout(left)
        lv.setContentsMargins(0, 0, 0, 0)
        lv.setSpacing(0)

        head = QWidget()
        head.setObjectName("sideHead")
        hh = QHBoxLayout(head)
        hh.setContentsMargins(6, 4, 6, 2)
        hh.setSpacing(2)
        self.page_files_btn = QToolButton()
        self.page_files_btn.setObjectName("sideTab")
        self.page_files_btn.setText("文件")
        self.page_files_btn.setToolTip("文件树（文件 → 打开文件夹）")
        self.page_outline_btn = QToolButton()
        self.page_outline_btn.setObjectName("sideTab")
        self.page_outline_btn.setText("大纲")
        self.page_outline_btn.setToolTip("文档大纲")
        for i, b in enumerate((self.page_files_btn, self.page_outline_btn)):
            b.setCheckable(True)
            b.setAutoExclusive(True)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.clicked.connect(lambda _=False, n=i: self.show_side_page(n))
            hh.addWidget(b)
        hh.addStretch(1)
        lv.addWidget(head)

        self.side_stack = QStackedWidget()

        # 页 0：文件树
        self.file_tree = QTreeView()
        self.file_tree.setObjectName("fileTree")
        self.file_tree.setFrameShape(QFrame.Shape.NoFrame)
        self.file_tree.setHeaderHidden(True)
        self.file_tree.setAnimated(True)
        self.file_tree.setIndentation(14)
        self.fs_model = QFileSystemModel(self.file_tree)
        self.fs_model.setFilter(QDir.Filter.AllDirs | QDir.Filter.Files
                                | QDir.Filter.NoDotAndDotDot)
        self.fs_model.setNameFilters(["*.md", "*.markdown", "*.mdown", "*.txt"])
        self.fs_model.setNameFilterDisables(False)   # False = 隐藏不匹配项
        self.file_tree.setModel(self.fs_model)
        self.file_tree.doubleClicked.connect(self.on_tree_activated)
        self.file_tree.setRootIsDecorated(True)
        self.empty_hint = QLabel("还没有打开文件夹\n\n文件 → 打开文件夹…")
        self.empty_hint.setObjectName("paneTitle")
        self.empty_hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_hint.setWordWrap(True)

        files_page = QWidget()
        fp = QVBoxLayout(files_page)
        fp.setContentsMargins(0, 0, 0, 0)
        fp.setSpacing(0)
        fp.addWidget(self.file_tree, 1)
        fp.addWidget(self.empty_hint)
        self.empty_hint.setVisible(True)
        self.file_tree.setVisible(False)

        # 页 1：大纲
        self.outline = QListWidget()
        self.outline.setObjectName("outline")
        self.outline.setFrameShape(QFrame.Shape.NoFrame)
        self.outline.itemClicked.connect(self.on_outline_click)

        self.side_stack.addWidget(files_page)
        self.side_stack.addWidget(self.outline)
        lv.addWidget(self.side_stack, 1)

        self.show_side_page(1)             # 默认显示大纲
        left.setMinimumWidth(150)
        left.setMaximumWidth(340)

        self.preview = QWebEngineView()
        page = self.preview.page()
        try:
            s = page.settings()
            for attr in ("LocalContentCanAccessRemoteUrls",
                         "JavascriptEnabled"):
                if hasattr(QWebEngineSettings.WebAttribute, attr):
                    enabled = attr == "JavascriptEnabled"
                    s.setAttribute(getattr(QWebEngineSettings.WebAttribute, attr), enabled)
            if hasattr(QWebEngineSettings.WebAttribute, "LocalContentCanAccessFileUrls"):
                s.setAttribute(
                    QWebEngineSettings.WebAttribute.LocalContentCanAccessFileUrls,
                    True,
                )
        except Exception:
            pass

        top = QSplitter(Qt.Orientation.Horizontal)
        top.setChildrenCollapsible(False)
        top.addWidget(left)
        top.addWidget(self.editor)
        top.addWidget(self.preview)
        top.setSizes([200, 520, 620])
        top.setStretchFactor(0, 0)
        top.setStretchFactor(1, 1)
        top.setStretchFactor(2, 1)

        holder = QWidget()
        hv = QVBoxLayout(holder)
        hv.setContentsMargins(0, 0, 0, 0)
        hv.setSpacing(0)
        hv.addWidget(self.find_bar)
        hv.addWidget(top, 1)
        self.setCentralWidget(holder)

        self.status_label = QLabel("")
        self.statusBar().addPermanentWidget(self.status_label)

    def _act(self, menu, text, slot, shortcut=None, checkable=False, checked=False):
        act = QAction(text, self)
        if shortcut:
            act.setShortcut(QKeySequence(shortcut))
            act.setShortcutContext(Qt.ShortcutContext.WindowShortcut)
        act.setCheckable(checkable)
        act.setChecked(checked)
        if slot is not None:
            act.triggered.connect(slot)
        menu.addAction(act)
        return act

    def _build_menubar(self):
        mb = self.menuBar()
        mb.setNativeMenuBar(False)          # 用 Qt 自绘，深色主题才生效

        # ---- 文件 ----
        m = mb.addMenu("文件(&F)")
        self._act(m, "新建", self.new_file, "Ctrl+N")
        self._act(m, "打开…", self.open_file, "Ctrl+O")
        self._act(m, "打开文件夹…", self.open_folder, "Ctrl+Shift+E")
        m.addSeparator()
        self._act(m, "保存", self.save_file, "Ctrl+S")
        self._act(m, "另存为…", self.save_as_file, "Ctrl+Shift+S")
        m.addSeparator()
        self._act(m, "导出 PDF…", self.export_pdf, "Ctrl+Shift+P")
        self._act(m, "导出 HTML…", self.export_html)
        m.addSeparator()
        self._act(m, "打开主题文件夹", self.open_theme_folder)
        m.addSeparator()
        self._act(m, "设置…", self.open_settings, "Ctrl+,")
        m.addSeparator()
        self._act(m, "退出", self.close, "Ctrl+Q")

        # ---- 编辑 ----
        m = mb.addMenu("编辑(&E)")
        self._act(m, "撤销", self.editor.undo, "Ctrl+Z")
        self._act(m, "重做", self.editor.redo, "Ctrl+Y")
        m.addSeparator()
        self._act(m, "剪切", self.editor.cut, "Ctrl+X")
        self._act(m, "复制", self.editor.copy, "Ctrl+C")
        self._act(m, "粘贴", self.editor.paste, "Ctrl+V")
        self._act(m, "全选", self.editor.selectAll, "Ctrl+A")
        m.addSeparator()
        self._act(m, "查找", self.open_find, "Ctrl+F")
        self._act(m, "替换", self.open_find_replace, "Ctrl+H")
        self._act(m, "查找下一个", self.find_next, "F3")
        self._act(m, "查找上一个", self.find_prev, "Shift+F3")

        # ---- 格式 ----
        m = mb.addMenu("格式(&O)")
        self._act(m, "加粗", self.fmt_bold, "Ctrl+B")
        self._act(m, "斜体", self.fmt_italic, "Ctrl+I")
        self._act(m, "删除线", self.fmt_strike, "Ctrl+Shift+X")
        m.addSeparator()
        self._act(m, "行内代码", self.fmt_inline_code, "Ctrl+E")
        self._act(m, "代码块", self.fmt_code_block, "Ctrl+Shift+C")
        m.addSeparator()
        self._act(m, "插入链接", self.fmt_link, "Ctrl+K")
        self._act(m, "插入图片", self.fmt_image)
        self._act(m, "插入表格", self.fmt_table, "Ctrl+Shift+T")

        # ---- 段落 ----
        m = mb.addMenu("段落(&P)")
        self._act(m, "标题 1", self.fmt_h1, "Ctrl+1")
        self._act(m, "标题 2", self.fmt_h2, "Ctrl+2")
        self._act(m, "标题 3", self.fmt_h3, "Ctrl+3")
        self._act(m, "正文", self.fmt_paragraph, "Ctrl+0")
        m.addSeparator()
        self._act(m, "引用", self.fmt_quote, "Ctrl+Shift+Q")
        self._act(m, "无序列表", self.fmt_list, "Ctrl+Shift+U")
        self._act(m, "有序列表", self.fmt_ordered_list, "Ctrl+Shift+O")

        # ---- 视图 ----
        m = mb.addMenu("视图(&V)")
        self.act_outline = self._act(m, "侧边栏", self.toggle_outline,
                                     "Ctrl+Shift+1", checkable=True, checked=True)
        self.act_preview = self._act(m, "预览", self.toggle_preview,
                                     "Ctrl+Shift+2", checkable=True, checked=True)
        m.addSeparator()
        self.theme_menu = m.addMenu("主题")
        self._rebuild_theme_menu()
        self._act(m, "下一套主题", self.next_theme, "Ctrl+Shift+]")
        self._act(m, "重新加载主题", self.refresh_themes)
        m.addSeparator()
        self._act(m, "重置布局", self.reset_layout)

        # ---- 帮助 ----
        m = mb.addMenu("帮助(&H)")
        self._act(m, "快捷键一览", self.show_shortcuts, "F1")
        self._act(m, "关于 Nibmark", self.show_about)

        # ---- 菜单栏右侧：布局开关 + 主题下拉 ----
        corner = QWidget()
        ch = QHBoxLayout(corner)
        ch.setContentsMargins(0, 2, 8, 2)
        ch.setSpacing(2)

        for attr, text, tip, slot in (
            ("btn_outline", "侧栏", "显示/隐藏左侧栏（文件树 + 大纲，Ctrl+Shift+1）",
             self.toggle_outline),
            ("btn_preview", "预览", "显示/隐藏预览（Ctrl+Shift+2）", self.toggle_preview),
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
            setattr(self, attr, b)

        ch.addSpacing(8)
        self.theme_combo = QComboBox()
        self.theme_combo.setToolTip("切换主题")
        self.rebuild_theme_combo()
        self.theme_combo.currentIndexChanged.connect(self.on_theme_changed)
        ch.addWidget(self.theme_combo)

        mb.setCornerWidget(corner, Qt.Corner.TopRightCorner)

    def _register_shortcuts(self):
        act = QAction(self)
        act.setShortcut(QKeySequence("Esc"))
        act.setShortcutContext(Qt.ShortcutContext.WindowShortcut)
        act.triggered.connect(self.escape_action)
        self.addAction(act)

    # ------------------------------------------------------------ 面板与布局
    def show_side_page(self, index):
        """0 = 文件树，1 = 大纲"""
        self.side_stack.setCurrentIndex(index)
        self.page_files_btn.setChecked(index == 0)
        self.page_outline_btn.setChecked(index == 1)
        if index == 0:
            has_root = getattr(self, "folder_root", None) is not None
            self.file_tree.setVisible(has_root)
            self.empty_hint.setVisible(not has_root)

    def _refresh_view_actions(self):
        pairs = (
            (self.act_outline, self.btn_outline, self.sidebar, "侧边栏"),
            (self.act_preview, self.btn_preview, self.preview, "预览"),
        )
        for act, btn, widget, name in pairs:
            visible = not widget.isHidden()
            act.blockSignals(True)
            act.setChecked(visible)
            act.setText(("✓ " if visible else "    ") + name)
            act.blockSignals(False)
            btn.blockSignals(True)
            btn.setChecked(visible)
            btn.blockSignals(False)

    def toggle_outline(self):
        self.sidebar.setVisible(self.sidebar.isHidden())
        self._refresh_view_actions()

    def toggle_preview(self):
        show = self.preview.isHidden()
        self.preview.setVisible(show)
        if show:
            self.render_now()
        self._refresh_view_actions()

    def reset_layout(self):
        self.sidebar.setVisible(True)
        self.preview.setVisible(True)
        self._refresh_view_actions()
        self.render_now()
        self.statusBar().showMessage("布局已重置", 2000)

    # ------------------------------------------------------------ 帮助
    def show_shortcuts(self):
        rows = ["<table cellspacing='0' cellpadding='4' width='100%'>"]
        for title, items in SHORTCUT_HELP:
            rows.append(f"<tr><td colspan='2' style='padding-top:10px'><b>{title}</b></td></tr>")
            for name, keys in items:
                rows.append(
                    f"<tr><td>{name}</td>"
                    f"<td align='right'><code>{keys}</code></td></tr>")
        rows.append("</table>")
        box = QMessageBox(self)
        box.setWindowTitle("快捷键一览")
        box.setTextFormat(Qt.TextFormat.RichText)
        box.setText("".join(rows))
        box.exec()

    def show_about(self):
        QMessageBox.about(
            self, "关于 Nibmark",
            f"<b>Nibmark</b> {__version__}<br><br>"
            f"本地 Markdown 编辑器。<br>"
            f"主题 {len(self.all_themes())} 套 · Pygments 离线高亮 · KaTeX · Mermaid<br><br>"
            f"资源：{'本地离线' if self.assets['offline'] else 'CDN'}<br>"
            f"主题目录：{THEME_DIR}")

    # ------------------------------------------------------------ 设置
    def open_settings(self):
        dlg = SettingsDialog(self, mode=self.image_mode, folder=self.image_dir,
                             naming=self.image_naming)
        if not dlg.exec():
            return
        mode, folder, naming = dlg.image_settings()
        self.image_mode, self.image_dir, self.image_naming = mode, folder, naming
        self.settings.setValue(KEY_IMAGE_MODE, mode)
        self.settings.setValue(KEY_IMAGE_DIR, folder)
        self.settings.setValue(KEY_IMAGE_NAMING, naming)
        self.settings.sync()
        self.statusBar().showMessage(f"图片位置：{self.image_location_text()}", 3500)

    def image_location_text(self):
        if self.image_mode == "custom":
            return self.image_dir or "未设置，将用文档同级 assets/"
        if self.image_mode == "doc_folder":
            return "文档同名文件夹"
        return "文档同级 assets/"

    # ------------------------------------------------------------ 主题
    def reload_theme_files(self):
        """扫描 themes/*.css 与 themes/highlight/*.css（不重启即可生效）。"""
        self.custom_themes = {}
        self.highlight_css = {}

        if THEME_DIR.exists():
            for f in sorted(THEME_DIR.glob("*.css")):
                try:
                    css_text = f.read_text(encoding="utf-8", errors="replace")
                except Exception:
                    continue
                self.custom_themes[f.stem] = self._make_custom_theme(f.stem, css_text)

        if HIGHLIGHT_DIR.exists():
            for f in sorted(HIGHLIGHT_DIR.glob("*.css")):
                try:
                    self.highlight_css[f.stem] = f.read_text(encoding="utf-8", errors="replace")
                except Exception:
                    continue

    @staticmethod
    def _make_custom_theme(name: str, css_text: str) -> dict:
        bg_m = re.search(r"body\s*\{[^}]*?background(?:-color)?\s*:\s*([#\w]+)", css_text, re.S | re.I)
        fg_m = re.search(r"body\s*\{[^}]*?(?<!-)color\s*:\s*([#\w]+)", css_text, re.S | re.I)
        bg = bg_m.group(1) if bg_m else "#ffffff"
        fg = fg_m.group(1) if fg_m else "#222222"
        dark = is_dark_color(bg)
        return {
            "label": name, "dark": dark, "pyg": "monokai" if dark else "default",
            "bg": bg, "panel": blended(bg, fg, 0.04), "toolbar": blended(bg, fg, 0.07),
            "fg": fg, "sub": blended(bg, fg, 0.55), "line": blended(bg, fg, 0.16),
            "accent": "#3b82f6", "hover": blended(bg, fg, 0.10),
            "code_bg": blended(bg, fg, 0.08), "code_fg": fg,
            "quote_border": blended(bg, fg, 0.35), "quote_fg": blended(bg, fg, 0.75),
            "th_bg": blended(bg, fg, 0.06), "mermaid_bg": bg,
            "css_content": css_text,
        }

    def all_themes(self):
        merged = {k: dict(v) for k, v in THEMES.items()}
        merged.update(self.custom_themes)
        return merged

    def theme_keys(self):
        return THEME_ORDER + sorted(self.custom_themes.keys())

    def rebuild_theme_combo(self):
        self.theme_combo.blockSignals(True)
        self.theme_combo.clear()
        for key in self.theme_keys():
            label = THEMES.get(key, self.custom_themes.get(key, {})).get("label", key)
            suffix = "" if key in THEMES else "  ·自定义"
            self.theme_combo.addItem(label + suffix, key)
        idx = self.theme_combo.findData(self.theme_name)
        self.theme_combo.setCurrentIndex(max(idx, 0))
        self.theme_combo.blockSignals(False)
        if getattr(self, "theme_menu", None) is not None:
            self._rebuild_theme_menu()

    def _rebuild_theme_menu(self):
        self.theme_menu.clear()
        group = QActionGroup(self)
        group.setExclusive(True)
        for key in self.theme_keys():
            theme = THEMES.get(key) or self.custom_themes.get(key, {})
            label = theme.get("label", key)
            if key not in THEMES:
                label += "  ·自定义"
            act = QAction(("● " if key == self.theme_name else "    ") + label, self)
            act.setCheckable(True)
            act.setChecked(key == self.theme_name)
            act.triggered.connect(lambda _=False, k=key: self.set_theme(k))
            group.addAction(act)
            self.theme_menu.addAction(act)
        self.theme_menu.addSeparator()
        self.theme_menu.addAction("刷新主题列表", self.refresh_themes)
        self.theme_menu.addAction("打开主题文件夹", self.open_theme_folder)

    def current_theme(self):
        return self.all_themes().get(self.theme_name, THEMES["default"])

    def on_theme_changed(self, index):
        key = self.theme_combo.itemData(index)
        if key and key != self.theme_name:
            self.set_theme(key, from_combo=True)

    def set_theme(self, key, from_combo=False):
        if key not in self.all_themes():
            return
        self.theme_name = key
        self.settings.setValue("theme", key)
        if not from_combo and self.theme_combo.currentData() != key:
            idx = self.theme_combo.findData(key)
            if idx >= 0:
                self.theme_combo.blockSignals(True)
                self.theme_combo.setCurrentIndex(idx)
                self.theme_combo.blockSignals(False)
        self._rebuild_theme_menu()
        self.apply_theme()
        self.render_now()
        self._refresh_status(self.current_text())
        self.statusBar().showMessage(f"已切换主题：{self.current_theme()['label']}", 2000)

    def next_theme(self):
        keys = self.theme_keys()
        if not keys:
            return
        try:
            idx = keys.index(self.theme_name)
        except ValueError:
            idx = -1
        self.set_theme(keys[(idx + 1) % len(keys)])

    def apply_theme(self):
        self.setStyleSheet(build_qss(self.current_theme()))

    # ------------------------------------------------------------ 渲染
    def on_text_changed(self):
        self._dirty = True
        self.render_timer.start()
        if self.find_bar.isVisible() and self.find_edit.text():
            self.highlight_matches()

    def current_text(self):
        return self.editor.toPlainText()

    def render_now(self):
        self.render_timer.stop()
        self.render_preview()

    def highlight_css_for(self, name):
        if name in self.highlight_css:
            return self.highlight_css[name]
        return self.highlight_css.get("default", "")

    def render_preview(self):
        text = self.current_text()
        body, toc = render_markdown(text)
        self._pending_html = page_html(
            body, self.current_theme(), self.assets, self.highlight_css_for(self.theme_name))
        self._refresh_outline(toc)
        self._refresh_status(text)
        self.preview.page().runJavaScript(
            "window.scrollY || 0", self._apply_html_with_scroll)

    def _apply_html_with_scroll(self, y):
        try:
            self._pending_scroll = int(y or 0)
        except (TypeError, ValueError):
            self._pending_scroll = 0
        self.preview.setHtml(self._pending_html, self._base_url())

    def _base_url(self):
        folder = Path(self.current_file).resolve().parent if self.current_file else WORK_DIR
        return QUrl.fromLocalFile(str(folder) + os.sep)

    def _on_preview_loaded(self, ok):
        if ok and self._pending_scroll:
            self.preview.page().runJavaScript(
                "window.scrollTo(0,%d);" % int(self._pending_scroll))
        self._pending_scroll = None

    def _refresh_outline(self, toc):
        self.outline.clear()
        if not toc:
            item = QListWidgetItem("还没有标题")
            item.setFlags(Qt.ItemFlag.NoItemFlags)
            self.outline.addItem(item)
            return
        for level, title, anchor in toc:
            item = QListWidgetItem("    " * (level - 1) + title)
            item.setData(Qt.ItemDataRole.UserRole, anchor)
            item.setToolTip(title)
            f = QFont()
            f.setBold(level == 1)
            f.setPointSize(10 if level <= 2 else 9)
            item.setFont(f)
            self.outline.addItem(item)

    def _refresh_status(self, text):
        chars = len(re.sub(r"\s", "", text))
        words = len(re.findall(r"[A-Za-z0-9]+", text)) + len(re.findall(r"[\u4e00-\u9fff]", text))
        name = Path(self.current_file).name if self.current_file else "未命名.md"
        flag = "离线资源" if self.assets["offline"] else "CDN 资源"
        pyg = "Pygments" if HAS_PYGMENTS else "无高亮"
        self.status_label.setText(
            f"{name}    {chars} 字 · {words} 词    {pyg} · {flag} · 主题 {self.theme_name}")

    def on_outline_click(self, item):
        anchor = item.data(Qt.ItemDataRole.UserRole)
        if anchor:
            self.preview.page().runJavaScript(
                "var el=document.getElementById(%s);"
                "if(el){el.scrollIntoView({behavior:'smooth',block:'start'});}" % repr(anchor))

    # ------------------------------------------------------------ 格式化
    def _cursor(self):
        return self.editor.textCursor()

    def _wrap(self, left, right, placeholder=""):
        cur = self._cursor()
        text = cur.selectedText().replace("\u2029", "\n")
        if text:
            cur.insertText(left + text + right)
            self.editor.setTextCursor(cur)
            return
        cur.insertText(left + placeholder + right)
        for _ in range(len(right) + len(placeholder)):
            cur.movePosition(QTextCursor.MoveOperation.Left)
        for _ in range(len(placeholder)):
            cur.movePosition(QTextCursor.MoveOperation.Right,
                             QTextCursor.MoveMode.KeepAnchor)
        self.editor.setTextCursor(cur)

    def _line_prefix(self, prefix):
        cur = self._cursor()
        start, end = cur.selectionStart(), cur.selectionEnd()
        doc = self.editor.document()

        first = doc.findBlock(start)
        last = doc.findBlock(max(start, end - 1)) if end > start else first

        blocks, b = [], first
        while True:
            blocks.append(b)
            if b == last:
                break
            b = b.next()
            if not b.isValid():
                break

        def strip(line):
            return re.sub(r"^(\s*)(#{1,6}\s+|>\s?|[-*+]\s+|\d+[.)]\s+)?", r"\1", line, count=1)

        already = all(blk.text().startswith(prefix) for blk in blocks)
        cur.beginEditBlock()
        for blk in blocks:
            c = QTextCursor(blk)
            c.select(QTextCursor.SelectionType.BlockUnderCursor)
            line = blk.text()
            c.insertText(strip(line) if already else prefix + strip(line))
        cur.endEditBlock()
        self.editor.setTextCursor(cur)

    def fmt_bold(self):        self._wrap("**", "**", "粗体")
    def fmt_italic(self):      self._wrap("*", "*", "斜体")
    def fmt_strike(self):      self._wrap("~~", "~~", "删除线")
    def fmt_inline_code(self): self._wrap("`", "`", "代码")

    def fmt_code_block(self):
        cur = self._cursor()
        text = cur.selectedText().replace("\u2029", "\n")
        if text:
            cur.insertText("```python\n" + text + "\n```")
        else:
            cur.insertText("```python\n\n```")
            cur.movePosition(QTextCursor.MoveOperation.Up)
            cur.movePosition(QTextCursor.MoveOperation.EndOfLine)
        self.editor.setTextCursor(cur)

    def fmt_link(self):
        cur = self._cursor()
        text = cur.selectedText().replace("\u2029", " ")
        cur.insertText(f"[{text or '链接文字'}](https://)")
        for _ in range(9):
            cur.movePosition(QTextCursor.MoveOperation.Left, QTextCursor.MoveMode.KeepAnchor)
        self.editor.setTextCursor(cur)

    def fmt_image(self):
        """选一张本地图片，按偏好复制到目标目录再插入链接。"""
        if not self.current_file:
            self._need_doc_warning()
            return
        path, _ = QFileDialog.getOpenFileName(
            self, "选择图片", "",
            "图片 (*.png *.jpg *.jpeg *.gif *.webp *.bmp *.svg);;所有文件 (*)")
        if not path:
            return
        src = Path(path)
        # 已经在目标位置就直接引用，不重复复制
        try:
            _, link = copy_file(src, self.current_file, self.image_mode,
                                self.image_dir, self.image_naming)
        except Exception as e:
            QMessageBox.warning(self, "插入失败", str(e))
            return
        self._insert_image(link)
        self.statusBar().showMessage(f"已插入 {link}", 3000)

    def fmt_table(self):
        self._cursor().insertText(
            "\n| 列 1 | 列 2 | 列 3 |\n| --- | --- | --- |\n| 内容 | 内容 | 内容 |\n\n")

    def fmt_quote(self): self._line_prefix("> ")
    def fmt_list(self):  self._line_prefix("- ")
    def fmt_ordered_list(self): self._line_prefix("1. ")
    def fmt_h1(self):    self._line_prefix("# ")
    def fmt_h2(self):    self._line_prefix("## ")
    def fmt_h3(self):    self._line_prefix("### ")

    def fmt_paragraph(self):
        cur = self._cursor()
        blk = cur.block()
        c = QTextCursor(blk)
        c.select(QTextCursor.SelectionType.BlockUnderCursor)
        c.insertText(re.sub(r"^\s*(#{1,6}\s+|>\s?|[-*+]\s+|\d+[.)]\s+)", "", blk.text(), count=1))
        self.editor.setTextCursor(c)

    # ------------------------------------------------------------ 查找替换
    def open_find(self):
        self._show_find(False)

    def open_find_replace(self):
        self._show_find(True)

    def _show_find(self, replace):
        self.find_bar.setVisible(True)
        cur = self._cursor()
        if cur.hasSelection():
            sel = cur.selectedText().replace("\u2029", "\n")
            if "\n" not in sel and len(sel) < 120:
                self.find_edit.setText(sel)
        (self.replace_edit if replace else self.find_edit).setFocus()
        (self.replace_edit if replace else self.find_edit).selectAll()
        self.highlight_matches()

    def close_find(self):
        self.find_bar.setVisible(False)
        self.editor.setExtraSelections([])
        self.editor.setFocus()

    def toggle_find(self):
        self.close_find() if self.find_bar.isVisible() else self.open_find()

    def escape_action(self):
        self.close_find() if self.find_bar.isVisible() else self.editor.setFocus()

    def _flags(self, backward=False):
        flags = QTextDocument.FindFlag(0)
        if self.case_box.isChecked():
            flags |= QTextDocument.FindFlag.FindCaseSensitively
        if backward:
            flags |= QTextDocument.FindFlag.FindBackward
        return flags

    def _find(self, backward=False):
        needle = self.find_edit.text()
        if not needle:
            self.statusBar().showMessage("请输入查找内容", 1500)
            return False
        found = self.editor.find(needle, self._flags(backward))
        if not found:
            cur = self._cursor()
            cur.movePosition(QTextCursor.MoveOperation.End if backward
                             else QTextCursor.MoveOperation.Start)
            self.editor.setTextCursor(cur)
            found = self.editor.find(needle, self._flags(backward))
        if not found:
            self.statusBar().showMessage("没有找到匹配项", 2000)
        self.highlight_matches()
        return found

    def find_next(self): self._find(False)
    def find_prev(self): self._find(True)

    def replace_one(self):
        needle = self.find_edit.text()
        if not needle:
            return
        cur = self._cursor()
        if cur.hasSelection() and cur.selectedText() == needle:
            cur.insertText(self.replace_edit.text())
            self.editor.setTextCursor(cur)
        self._find(False)

    def replace_all(self):
        needle = self.find_edit.text()
        if not needle:
            return
        repl = self.replace_edit.text()
        doc = self.editor.document()
        cur = QTextCursor(doc)
        count = 0
        cur.beginEditBlock()
        while True:
            cur = doc.find(needle, cur, self._flags(False))
            if cur.isNull():
                break
            cur.insertText(repl)
            count += 1
        cur.endEditBlock()
        self.statusBar().showMessage(f"已替换 {count} 处", 3000)
        self.highlight_matches()

    def highlight_matches(self):
        needle = self.find_edit.text()
        if not needle or not self.find_bar.isVisible():
            self.editor.setExtraSelections([])
            self.find_count.setText("0/0")
            return

        doc = self.editor.document()
        fmt = QTextCharFormat()
        if self.current_theme()["dark"]:
            fmt.setBackground(QColor("#5c4a12"))
            fmt.setForeground(QColor("#fff3cd"))
        else:
            fmt.setBackground(QColor("#ffe58f"))
            fmt.setForeground(QColor("#000000"))

        sels, cur, total = [], QTextCursor(doc), 0
        while True:
            cur = doc.find(needle, cur, self._flags(False))
            if cur.isNull():
                break
            total += 1
            sel = QTextEdit.ExtraSelection()
            sel.format = fmt
            sel.cursor = QTextCursor(cur)
            sels.append(sel)
        self.editor.setExtraSelections(sels)

        cpos = self.editor.textCursor().position()
        current = 0
        for i, sel in enumerate(sels, 1):
            if sel.cursor.selectionStart() <= cpos <= sel.cursor.selectionEnd():
                current = i
                break
        self.find_count.setText(f"{current or total}/{total}")

    # ------------------------------------------------------------ 粘贴
    def _can_insert_mime(self, mime):
        return mime.hasImage() or mime.hasText() or mime.hasUrls()

    def _need_doc_warning(self):
        QMessageBox.information(
            self, "先保存文档",
            "图片要放到文档旁边（或你指定的目录），所以得先给文档取个名字。\n"
            "保存后再粘贴即可。")
        return

    def _insert_image(self, link):
        self.editor.textCursor().insertText(f"![图片]({link})")

    def _insert_mime(self, mime):
        if mime.hasImage():
            if not self.current_file:
                self._need_doc_warning()
                return
            img = mime.imageData()
            if not isinstance(img, QImage):
                return
            from PyQt6.QtCore import QBuffer, QByteArray
            buf = QByteArray()
            dev = QBuffer(buf)
            dev.open(QBuffer.OpenModeFlag.WriteOnly)
            img.save(dev, "PNG")
            dev.close()
            try:
                _, link = save_bytes(bytes(buf), ".png", self.current_file,
                                     self.image_mode, self.image_dir, self.image_naming)
            except Exception as e:
                QMessageBox.warning(self, "保存失败", f"图片写入失败：{e}")
                return
            self._insert_image(link)
            self.statusBar().showMessage(f"图片已保存 → {link}", 3000)
            return

        if mime.hasUrls():
            if not self.current_file:
                self._need_doc_warning()
                return
            for u in mime.urls():
                local = u.toLocalFile()
                if not local:
                    self._insert_image(u.toString())
                    continue
                src = Path(local)
                if src.suffix.lower() in (".png", ".jpg", ".jpeg", ".gif", ".webp",
                                          ".bmp", ".svg"):
                    try:
                        _, link = copy_file(src, self.current_file, self.image_mode,
                                            self.image_dir, self.image_naming)
                        self._insert_image(link)
                    except Exception as e:
                        self.statusBar().showMessage(f"复制失败：{e}", 4000)
                else:
                    self._insert_image(src.as_posix())
            return

        if mime.hasText():
            self.editor.textCursor().insertText(mime.text())

    # ------------------------------------------------------------ 文件
    def _confirm_discard(self):
        if not getattr(self, "_dirty", False):
            return True
        name = Path(self.current_file).name if self.current_file else "未命名文档"
        reply = QMessageBox.question(
            self,
            "保存更改？",
            f"{name} 中有未保存的更改。",
            QMessageBox.StandardButton.Save
            | QMessageBox.StandardButton.Discard
            | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Save,
        )
        if reply == QMessageBox.StandardButton.Cancel:
            return False
        if reply == QMessageBox.StandardButton.Discard:
            self._dirty = False
            return True
        return self.save_file()

    def closeEvent(self, event):
        if not self._confirm_discard():
            event.ignore()
            return
        event.accept()

    def new_file(self):
        if not self._confirm_discard():
            return
        self.editor.clear()
        self.current_file = None
        self._dirty = False
        self.setWindowTitle(APP_NAME)
        self.render_now()

    def load_path(self, path):
        if getattr(self, "_dirty", False) and not self._confirm_discard():
            return False
        try:
            with open(path, "r", encoding="utf-8") as f:
                content = f.read()
        except UnicodeDecodeError:
            with open(path, "r", encoding="gbk", errors="replace") as f:
                content = f.read()
        except Exception as e:
            QMessageBox.critical(self, "打开失败", str(e))
            return False
        self.current_file = path
        self.editor.setPlainText(content)
        self._dirty = False
        self.setWindowTitle(f"{Path(path).name} - {APP_NAME}")
        self.reveal_in_tree(path)
        self.render_now()
        return True

    def open_file(self):
        start = ""
        if getattr(self, "folder_root", None):
            start = str(self.folder_root)
        elif self.current_file:
            start = str(Path(self.current_file).parent)
        path, _ = QFileDialog.getOpenFileName(
            self, "打开 Markdown 文件", start,
            "Markdown (*.md *.markdown);;文本 (*.txt);;所有文件 (*)")
        if not path:
            return
        self.load_path(path)

    # ------------------------------------------------------------ 文件夹
    def open_folder(self):
        start = str(getattr(self, "folder_root", None) or Path.home())
        folder = QFileDialog.getExistingDirectory(self, "打开文件夹", start)
        if not folder:
            return
        self.load_folder(folder)

    def load_folder(self, folder):
        root = Path(folder)
        if not root.is_dir():
            return
        self.folder_root = root
        self.fs_model.setRootPath(str(root))
        self.file_tree.setRootIndex(self.fs_model.index(str(root)))
        for col in range(1, self.fs_model.columnCount()):
            self.file_tree.hideColumn(col)
        self.sidebar.setVisible(True)
        self.show_side_page(0)
        self._refresh_view_actions()
        self.statusBar().showMessage(f"已打开文件夹 {root.name}", 2500)

    def reveal_in_tree(self, path):
        """打开文件后，如果它在当前文件夹里，就在树里选中它。"""
        if not getattr(self, "folder_root", None):
            return
        try:
            p = Path(path).resolve()
            if self.folder_root.resolve() not in p.parents:
                return
            idx = self.fs_model.index(str(p))
            if idx.isValid():
                self.file_tree.setCurrentIndex(idx)
                self.file_tree.scrollTo(idx)
        except Exception:
            pass

    def on_tree_activated(self, index):
        raw = self.fs_model.filePath(index)
        if not raw:
            return
        path = Path(raw)
        if path.is_file():
            self.load_path(str(path))

    def save_file(self):
        if not self.current_file:
            return self.save_as_file()
        try:
            with open(self.current_file, "w", encoding="utf-8") as f:
                f.write(self.current_text())
        except Exception as e:
            QMessageBox.critical(self, "保存失败", str(e))
            return False
        self._dirty = False
        self.statusBar().showMessage(f"已保存 {Path(self.current_file).name}", 2500)
        self.render_now()
        return True

    def save_as_file(self):
        path, _ = QFileDialog.getSaveFileName(self, "另存为", "note.md", "Markdown (*.md)")
        if not path:
            return False
        if not path.lower().endswith((".md", ".markdown")):
            path += ".md"
        try:
            with open(path, "w", encoding="utf-8") as f:
                f.write(self.current_text())
        except Exception as e:
            QMessageBox.critical(self, "保存失败", str(e))
            return False
        self.current_file = path
        self._dirty = False
        self.setWindowTitle(f"{Path(path).name} - {APP_NAME}")
        self.statusBar().showMessage(f"已保存 {Path(path).name}", 2500)
        self.render_now()
        return True

    def export_pdf(self):
        path, _ = QFileDialog.getSaveFileName(self, "导出 PDF", "output.pdf", "PDF (*.pdf)")
        if not path:
            return
        self.render_now()
        self.preview.page().printToPdf(path)
        self.statusBar().showMessage("正在生成 PDF …", 2500)

    def export_html(self):
        body, _ = render_markdown(self.current_text())
        doc = page_html(body, self.current_theme(), self.assets,
                        self.highlight_css_for(self.theme_name))
        path, _ = QFileDialog.getSaveFileName(self, "导出 HTML", "output.html", "HTML (*.html)")
        if not path:
            return
        try:
            with open(path, "w", encoding="utf-8") as f:
                f.write(doc)
        except Exception as e:
            QMessageBox.critical(self, "导出失败", str(e))
            return
        self.statusBar().showMessage("已导出 HTML", 2500)

    # ------------------------------------------------------------ 主题目录
    def open_theme_folder(self):
        THEME_DIR.mkdir(parents=True, exist_ok=True)
        try:
            if sys.platform.startswith("win"):
                os.startfile(str(THEME_DIR))
            elif sys.platform == "darwin":
                subprocess.Popen(["open", str(THEME_DIR)])
            else:
                subprocess.Popen(["xdg-open", str(THEME_DIR)])
        except Exception as e:
            QMessageBox.information(self, "主题目录", f"{THEME_DIR}\n\n{e}")

    def refresh_themes(self):
        before = set(self.custom_themes)
        self.reload_theme_files()
        after = set(self.custom_themes)
        self.rebuild_theme_combo()
        if self.theme_name not in self.all_themes():
            self.theme_name = "default"
            self.rebuild_theme_combo()
        self.apply_theme()
        self.render_now()
        added = after - before
        msg = f"新增 {len(added)} 个自定义主题" if added else "主题列表已刷新"
        self.statusBar().showMessage(msg + f"（共 {len(after)} 个自定义）", 3000)

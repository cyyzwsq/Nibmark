# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
"""主窗口：三栏布局、菜单/工具条接线、偏好读写与各模块之间的协调。

窗口类本身只保留"必须知道全局状态"的部分；成块的逻辑都拆到了独立模块，
按职责分工如下（改代码前先看这里，别在窗口里再堆回去）：

- editor.py        编辑器与行号栏（列表续号、多行缩进、自动配对）
- findtools.py     查找正则、分组替换、预览链接分类等纯函数（可单测）
- menus.py         菜单栏、快捷键命令表、自定义快捷键面板
- formats.py       格式化动作（加粗/标题/列表/链接/表格/代码块）
- exporters.py     导出 PDF / HTML / Word
- preview_page.py  预览页：导航拦截与预览页上报
- preview_ops.py   渲染流水线：增量刷新、整页重载、双向滚动同步、点哪跳哪
- outline_ops.py   大纲面板：刷新、高亮、跳转
- theme_ops.py     主题：扫描 themes/*.css、分组、切换与应用
- search_panel.py  侧栏第三页：文件夹全文搜索与批量替换
- session_ops.py   会话恢复、草稿兜底、文档标签页
- fileops.py       打开 / 保存 / 拖放 / 文件树与文件夹操作
- recent_ops.py    最近打开、开始页、外部改动检测

窗口里保留的：`_build_ui`（三栏骨架）、偏好读写、版本历史/设置等对话框入口，
以及上面各模块要用到的共享状态（editor、preview、settings、folder_root…）。
"""
import os
import platform
import re
import subprocess
import sys
import time
from pathlib import Path

from PyQt6.QtCore import (
    QBuffer,
    QByteArray,
    QDir,
    QFileSystemWatcher,
    QSettings,
    Qt,
    QTimer,
    QUrl,
)
from PyQt6.QtGui import (
    QAction,
    QColor,
    QDesktopServices,
    QFileSystemModel,
    QFont,
    QIcon,
    QImage,
    QKeySequence,
    QTextCharFormat,
    QTextCursor,
    QTextDocument,
    QTextFormat,
)
from PyQt6.QtWebEngineCore import QWebEngineSettings
from PyQt6.QtWebEngineWidgets import QWebEngineView
from PyQt6.QtWidgets import (
    QApplication,
    QCheckBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSplitter,
    QStackedWidget,
    QTabBar,
    QTextEdit,
    QToolBar,
    QToolButton,
    QTreeView,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from . import prefs
from .command_palette import Command, CommandPalette
from .config import (
    APP_NAME,
    DEFAULT_FONT_SIZE,
    FONT_SIZE_MAX,
    FONT_SIZE_MIN,
    HIGHLIGHT_DIR,
    KEY_AUTO_PAIR,
    KEY_AUTO_SAVE,
    KEY_FONT_SIZE,
    KEY_IMAGE_COMPRESS,
    KEY_IMAGE_DIR,
    KEY_IMAGE_MODE,
    KEY_IMAGE_NAMING,
    KEY_LINE_NUMBERS,
    KEY_PDF_HEADER,
    KEY_PDF_LANDSCAPE,
    KEY_PDF_MARGIN,
    KEY_PDF_PAGENUM,
    KEY_PDF_PAPER,
    KEY_PREVIEW_WIDTH,
    KEY_SYNTAX_HL,
    KEY_TARGET_WORDS,
    KEY_THEME,
    KEY_TOOLBAR,
    KEY_WORD_WRAP,
    KEY_ZOOM,
    LICENSE_NAME,
    PREVIEW_WIDTH_DEFAULT,
    PREVIEW_WIDTH_MAX,
    PREVIEW_WIDTH_MIN,
    RES_DIR,
    SETTINGS_APP,
    SETTINGS_ORG,
    SOURCE_HOME,
    SOURCE_MIRROR,
    TARGET_WORDS_MAX,
    THEME_DIR,
    WORK_DIR,
    ZOOM_MAX,
    ZOOM_MIN,
    __version__,
    user_data_dir,
)
from .editor import Editor
from .errors import log_dir
from .exporters import ExportMixin
from .fileops import FileOpsMixin
from .files import (
    write_text_file,
)
from .findtools import checked, regex_from_controls, replacement_for, selection_is_full_match
from .formats import FormatMixin
from .highlight import MarkdownHighlighter
from .history import LIMIT as HISTORY_LIMIT
from .history import cleanup_stale as cleanup_history
from .history import save_snapshot
from .history_dialog import HistoryDialog
from .htmlmd import html_to_markdown
from .imageopt import optimize_bytes, optimize_image
from .images import MODE_CUSTOM, MODE_DOC_ASSETS, absolute_link, copy_file, save_bytes
from .menus import SHORTCUT_HELP, MenuBuilder
from .outline_ops import OutlineMixin
from .pdf_dialog import PAPERS as PDF_PAPERS
from .preview_ops import PreviewMixin
from .preview_page import PreviewPage
from .recent_ops import RecentMixin
from .recovery import (
    draft_dir,
)
from .render import (
    HAS_PYGMENTS,
    resolve_assets,
)
from .search_panel import SearchPanel, TreeFilter
from .session import (
    ScopedStore,
)
from .session_ops import SessionMixin
from .settings_dialog import SettingsDialog
from .shortcuts import load as load_shortcuts
from .theme_ops import ThemeMixin
from .treeinfo import normalize_needle, relative_crumb
from .typography import check_typography
from .typography_dialog import TypographyDialog


def _make_settings() -> QSettings:
    return QSettings(SETTINGS_ORG, SETTINGS_APP)


class NibmarkWindow(FormatMixin, ExportMixin, PreviewMixin, ThemeMixin,
                    OutlineMixin, SessionMixin, FileOpsMixin, RecentMixin,
                    QMainWindow):
    def __init__(self, restore_session=True, session_scope="main"):
        super().__init__()
        self.setWindowTitle(APP_NAME)
        icon_path = RES_DIR / "app.ico"
        if icon_path.is_file():
            self.setWindowIcon(QIcon(str(icon_path)))
        elif sys.platform.startswith("win"):
            self.setWindowIcon(QIcon(sys.executable))
        self.resize(1380, 920)
        self.setMinimumSize(940, 600)
        self.setAcceptDrops(True)

        self.settings = _make_settings()
        # 自定义快捷键：命令 id（槽函数名）→ 动作 / 默认键位 / 用户覆盖
        self._command_actions = {}
        self._command_labels = {}
        self._command_defaults = {}
        self.shortcut_overrides = load_shortcuts(self.settings)
        self.session_scope = session_scope
        self.session_store = ScopedStore(self.settings, session_scope)
        self._draft_folder = draft_dir(session_scope)
        self.current_file = None
        self._dirty = False
        self.theme_name = self.settings.value(KEY_THEME, "default")

        # 图片落盘偏好
        self.image_mode = self.settings.value(KEY_IMAGE_MODE, MODE_DOC_ASSETS)
        self.image_dir = self.settings.value(KEY_IMAGE_DIR, "")
        self.image_naming = self.settings.value(KEY_IMAGE_NAMING, "uuid")
        self.image_compress = self._load_flag(KEY_IMAGE_COMPRESS, True)
        self.pdf_options = self._load_pdf_options()

        # 自动保存：0 表示关闭；默认 30 秒
        self.autosave_seconds = self._load_autosave_seconds()

        # 同步滚动：默认开启；_sync_guard 是防回环时间戳
        self.sync_scroll = self._load_sync_scroll()
        self._sync_guard = 0.0
        # 大纲 ↔ 源码联动：[(QListWidgetItem, 标题所在源码块号)]
        self._outline_rows = []
        self._outline_toc = None
        # 源码区排版：字号、自动换行、语法高亮，以及视图缩放
        self.font_size = self._load_font_size()
        self.word_wrap = self._load_flag(KEY_WORD_WRAP, True)
        self.syntax_highlight = self._load_flag(KEY_SYNTAX_HL, True)
        self.line_numbers = self._load_flag(KEY_LINE_NUMBERS, True)
        self.auto_pair = self._load_flag(KEY_AUTO_PAIR, True)
        self.target_words = self._load_target_words()
        self.format_bar_visible = self._load_flag(KEY_TOOLBAR, True)
        self.focus_mode = False
        self._focus_prev = None
        self.zoom = self._load_zoom()
        self.preview_width = self._load_preview_width()

        self.assets = resolve_assets()
        self.custom_themes = {}
        self.custom_origin = {}
        self.highlight_css = {}
        self.folder_root = None
        self.workspace_file = None

        # 预览更新状态：内容 / 主题 / 基址组成签名，签名不变就走增量更新
        self._page_ready = False
        self._page_sig = None
        self._last_text = None
        self._last_sig = None
        self._force_reload = False
        self._pending_html = ""
        self._pending_scroll = None
        self._committed = False
        self._pending_pdf = None
        self._pdf_pages = 0
        self._pdf_token = 0
        self._pdf_options = None
        self._pdf_pending_after = None
        self._pdf_progress = None
        self._recovering = False
        self._skip_draft_prompt = False
        self._typography_dialog = None
        self._command_palette = None
        self._tab_seq = 0
        self._tab_states = {}
        self._tab_id = None
        self._tab_switching = False
        self._loading_tab = False
        self.folder_roots = []

        THEME_DIR.mkdir(parents=True, exist_ok=True)
        HIGHLIGHT_DIR.mkdir(parents=True, exist_ok=True)
        self.reload_theme_files()
        # 校验放在扫描自定义主题之后：否则存的是 CSS 主题名，每次启动都会被重置成 default
        if self.theme_name not in self.all_themes():
            self.theme_name = "default"

        self.render_timer = QTimer(self)
        self.render_timer.setSingleShot(True)
        self.render_timer.setInterval(280)
        self.render_timer.timeout.connect(self.render_preview)

        # setHtml 前先读滚动位置；极少数情况下 JS 回调不来，用它兜底
        self._commit_timer = QTimer(self)
        self._commit_timer.setSingleShot(True)
        self._commit_timer.timeout.connect(self._commit_html)

        # Mermaid / 字体是异步排版，轮询 window.__nib.renderDone 就绪后再打印 PDF
        self._pdf_timer = QTimer(self)
        self._pdf_timer.setSingleShot(True)
        self._pdf_timer.setInterval(150)
        self._pdf_timer.timeout.connect(self._poll_pdf_ready)
        self._pdf_deadline = 0.0

        # 最近打开文件 + 外部修改监听
        self.recent_files = self._load_recent_files()
        self.recent_folders = self._load_recent_folders()
        self.recent_workspaces = self._load_recent_workspaces()
        self._disk_mtime = None
        self._watch_timer = QTimer(self)
        self._watch_timer.setSingleShot(True)
        self._watch_timer.setInterval(300)
        self._watch_timer.timeout.connect(self._check_external_change)
        self._fs_watcher = QFileSystemWatcher(self)
        self._fs_watcher.directoryChanged.connect(self._on_dir_changed_signal)

        self._autosave_timer = QTimer(self)
        self._autosave_timer.timeout.connect(self._autosave_tick)
        self._apply_autosave_interval()

        # 未保存内容的草稿快照：比自动保存更勤，专门防进程异常退出
        self._recovery_timer = QTimer(self)
        self._recovery_timer.setInterval(15000)
        self._recovery_timer.timeout.connect(self._snapshot_draft)
        self._recovery_timer.start()

        self._build_ui()
        self._build_menubar()
        self._build_toolbar()
        self._register_shortcuts()
        self._restore_view_state()
        self._refresh_view_actions()
        self.preview.loadFinished.connect(self._on_preview_loaded)
        self.preview.page().pdfPrintingFinished.connect(self._on_pdf_written)

        # 恢复上次会话；首次运行才把示例文档当作欢迎页
        if restore_session:
            self._start_session()
        else:
            self._create_tab(None, "", False)
        self._dirty = False
        self._update_title()
        self.apply_theme()
        self.render_now()
        self.apply_zoom()
        QTimer.singleShot(0, self._maybe_recover_draft)
        QTimer.singleShot(3000, self._sweep_history)   # 顺手清掉半年前的快照

    # ------------------------------------------------------------ 构建
    def _build_ui(self):
        self.editor = Editor(self)
        self.editor.setObjectName("editor")
        self.editor.setFrameShape(QFrame.Shape.NoFrame)
        self._apply_editor_font()
        self.editor.setPlaceholderText("在这里写 Markdown …")
        self.editor.setLineWrapMode(
            QPlainTextEdit.LineWrapMode.WidgetWidth if self.word_wrap
            else QPlainTextEdit.LineWrapMode.NoWrap)
        # 只认真实文本改动：语法高亮 rehighlight 也会发 textChanged，不该算未保存
        self.editor.document().contentsChange.connect(self.on_contents_change)
        self.editor.cursorPositionChanged.connect(self._update_cursor_status)
        self.editor.selectionChanged.connect(self._update_cursor_status)
        self.highlighter = MarkdownHighlighter(
            self.editor.document(), self.current_theme(), self.syntax_highlight)
        self.editor.set_line_numbers_visible(self.line_numbers)
        self.editor.set_auto_pair(self.auto_pair)
        # 查找高亮与“当前行”底色共用 extraSelections：各存一份，合成后再设给编辑器
        self._find_selections = []
        self._band_color = self.editor.line_band_color()

        # 同步滚动：编辑器 → 预览（节流）；预览 → 编辑器走页面控制台上报
        self._scroll_sync_timer = QTimer(self)
        self._scroll_sync_timer.setSingleShot(True)
        self._scroll_sync_timer.setInterval(30)
        self._scroll_sync_timer.timeout.connect(self._push_scroll_to_preview)
        self.editor.verticalScrollBar().valueChanged.connect(self._on_editor_scrolled)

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

        self.whole_box = QCheckBox("全词匹配")
        self.whole_box.setToolTip("只匹配完整单词（英文、数字）")
        self.whole_box.stateChanged.connect(self.highlight_matches)

        self.regex_box = QCheckBox("正则")
        self.regex_box.setToolTip("按正则表达式查找；替换时支持 \\1 分组引用")
        self.regex_box.stateChanged.connect(self._on_regex_toggled)

        self.find_count = QLabel("0/0")
        self.find_count.setMinimumWidth(54)
        self.find_count.setAlignment(Qt.AlignmentFlag.AlignCenter)

        def mk(text, slot, tip=""):
            b = QPushButton(text)
            b.setObjectName("flatBtn")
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
        fb.addWidget(self.whole_box)
        fb.addWidget(self.regex_box)
        fb.addStretch(1)
        fb.addWidget(mk("✕", self.close_find, "关闭（Esc）"))

        # ---- 左侧栏：文件树 / 大纲 / 搜索 三个页签 ----
        left = QWidget()
        self.sidebar = left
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
        self.page_search_btn = QToolButton()
        self.page_search_btn.setObjectName("sideTab")
        self.page_search_btn.setText("搜索")
        self.page_search_btn.setToolTip("在文件夹中搜索（Ctrl+Shift+F）")
        self._side_buttons = [self.page_files_btn, self.page_outline_btn,
                              self.page_search_btn]
        for i, b in enumerate(self._side_buttons):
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
        self.fs_model.directoryLoaded.connect(self._on_tree_dir_loaded)
        self.tree_proxy = TreeFilter(self.file_tree)
        self.tree_proxy.setSourceModel(self.fs_model)
        self.file_tree.setModel(self.tree_proxy)
        self.file_tree.doubleClicked.connect(self.on_tree_activated)
        self.file_tree.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.file_tree.customContextMenuRequested.connect(self.show_tree_menu)
        self.file_tree.setRootIsDecorated(True)

        # 筛选行：输入即过滤文件名；右侧按钮一键折叠
        self.tree_filter = QLineEdit()
        self.tree_filter.setObjectName("treeFilter")
        self.tree_filter.setPlaceholderText("筛选文件名…")
        self.tree_filter.setClearButtonEnabled(True)
        self.tree_filter.setFixedHeight(24)
        self.tree_filter.textChanged.connect(self._on_tree_filter_changed)
        self.fold_tree_btn = QToolButton()
        self.fold_tree_btn.setObjectName("treeTool")
        self.fold_tree_btn.setText("折叠")
        self.fold_tree_btn.setToolTip("折叠全部文件夹")
        self.fold_tree_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.fold_tree_btn.clicked.connect(self._collapse_tree)
        filter_row = QWidget()
        filter_row.setObjectName("treeFilterRow")
        fr = QHBoxLayout(filter_row)
        fr.setContentsMargins(6, 4, 6, 4)
        fr.setSpacing(4)
        fr.addWidget(self.tree_filter, 1)
        fr.addWidget(self.fold_tree_btn)
        filter_row.setFixedHeight(32)
        self.tree_filter_row = filter_row

        # 面包屑：当前文件相对文件夹的位置
        self.tree_crumb = QLabel("")
        self.tree_crumb.setObjectName("treeCrumb")
        self.tree_crumb.setContentsMargins(8, 0, 8, 3)
        self.tree_crumb.setFixedHeight(20)
        self.tree_crumb.setVisible(False)

        self.empty_hint = QLabel("还没有打开文件夹\n\n文件 → 打开文件夹…")
        self.empty_hint.setObjectName("paneTitle")
        self.empty_hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_hint.setWordWrap(True)

        # 没打开文件夹时的「开始」页：新建 / 打开 + 最近文件与文件夹
        self.welcome = QWidget()
        self.welcome.setObjectName("welcomePage")
        wc = QVBoxLayout(self.welcome)
        wc.setContentsMargins(10, 12, 10, 10)
        wc.setSpacing(5)
        wc_title = QLabel("开始")
        wc_title.setObjectName("welcomeTitle")
        wc_sub = QLabel("写一份新的，或接着上次的")
        wc_sub.setObjectName("welcomeSub")
        wc_sub.setWordWrap(True)
        wc.addWidget(wc_title)
        wc.addWidget(wc_sub)

        self.welcome_new = QPushButton("新建文档")
        self.welcome_new.setObjectName("welcomePrimary")
        self.welcome_new.clicked.connect(self.new_file)
        self.welcome_open = QPushButton("打开文件…")
        self.welcome_open.setObjectName("welcomeBtn")
        self.welcome_open.clicked.connect(self.open_file)
        self.welcome_folder = QPushButton("打开文件夹…")
        self.welcome_folder.setObjectName("welcomeBtn")
        self.welcome_folder.clicked.connect(self.open_folder)
        for b in (self.welcome_new, self.welcome_open, self.welcome_folder):
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            wc.addWidget(b)

        self.welcome_files_label = QLabel("最近文件")
        self.welcome_files_label.setObjectName("welcomeLabel")
        self.welcome_files = QListWidget()
        self.welcome_files.setObjectName("welcomeList")
        self.welcome_files.setFrameShape(QFrame.Shape.NoFrame)
        self.welcome_files.itemClicked.connect(self._on_welcome_file)
        self.welcome_folders_label = QLabel("最近文件夹")
        self.welcome_folders_label.setObjectName("welcomeLabel")
        self.welcome_folders = QListWidget()
        self.welcome_folders.setObjectName("welcomeList")
        self.welcome_folders.setFrameShape(QFrame.Shape.NoFrame)
        self.welcome_folders.itemClicked.connect(self._on_welcome_folder)
        wc.addWidget(self.welcome_files_label)
        wc.addWidget(self.welcome_files)
        wc.addWidget(self.welcome_folders_label)
        wc.addWidget(self.welcome_folders)
        self.welcome_workspaces_label = QLabel("最近工作区")
        self.welcome_workspaces_label.setObjectName("welcomeLabel")
        self.welcome_workspaces = QListWidget()
        self.welcome_workspaces.setObjectName("welcomeList")
        self.welcome_workspaces.setFrameShape(QFrame.Shape.NoFrame)
        self.welcome_workspaces.itemClicked.connect(
            self._on_welcome_workspace)
        wc.addWidget(self.welcome_workspaces_label)
        wc.addWidget(self.welcome_workspaces)
        wc_hint = QLabel("也可以把 .md 文件拖进窗口")
        wc_hint.setObjectName("welcomeHint")
        wc_hint.setWordWrap(True)
        wc.addWidget(wc_hint)
        wc.addStretch(1)

        files_page = QWidget()
        fp = QVBoxLayout(files_page)
        fp.setContentsMargins(0, 0, 0, 0)
        fp.setSpacing(0)
        fp.addWidget(self.tree_filter_row)
        fp.addWidget(self.tree_crumb)
        fp.addWidget(self.welcome, 1)
        fp.addWidget(self.file_tree, 1)
        fp.addWidget(self.empty_hint, 1)
        self.tree_filter_row.setVisible(False)
        self.empty_hint.setVisible(False)
        self.file_tree.setVisible(False)

        self.workspace_tree = QTreeWidget()
        self.workspace_tree.setObjectName("workspaceTree")
        self.workspace_tree.setHeaderHidden(True)
        self.workspace_tree.setFrameShape(QFrame.Shape.NoFrame)
        self.workspace_tree.setIndentation(12)
        self.workspace_tree.setUniformRowHeights(True)
        self.workspace_tree.setMaximumHeight(180)
        self.workspace_tree.setVisible(False)
        self.workspace_tree.itemClicked.connect(self._on_workspace_tree_clicked)
        self.workspace_tree.itemActivated.connect(self._on_workspace_tree_clicked)
        self.workspace_tree.itemExpanded.connect(self._populate_workspace_item)
        self.workspace_tree.setContextMenuPolicy(
            Qt.ContextMenuPolicy.CustomContextMenu)
        self.workspace_tree.customContextMenuRequested.connect(
            self.show_workspace_menu)
        fp.addWidget(self.workspace_tree)

        # 页 1：大纲
        self.outline = QListWidget()
        self.outline.setObjectName("outline")
        self.outline.setFrameShape(QFrame.Shape.NoFrame)
        self.outline.itemClicked.connect(self.on_outline_click)
        # 键盘上下移动也直接跳源码，但把焦点留在列表里方便连续翻章节
        self.outline.currentRowChanged.connect(self._on_outline_row_changed)

        # 页 2：文件夹全文搜索
        self.search_panel = SearchPanel(self)

        self.side_stack.addWidget(files_page)
        self.side_stack.addWidget(self.outline)
        self.side_stack.addWidget(self.search_panel)
        lv.addWidget(self.side_stack, 1)

        self.show_side_page(1)             # 默认显示大纲
        left.setMinimumWidth(150)
        left.setMaximumWidth(340)

        self.preview = QWebEngineView()
        self.preview.setPage(PreviewPage(self, self.preview))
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
        top.setHandleWidth(6)          # 视觉上仍是 1px 细线，但抓取区更宽
        top.addWidget(left)
        top.addWidget(self.editor)
        top.addWidget(self.preview)
        top.setSizes([200, 520, 620])
        top.setStretchFactor(0, 0)
        top.setStretchFactor(1, 1)
        top.setStretchFactor(2, 1)
        self.splitter = top

        holder = QWidget()
        hv = QVBoxLayout(holder)
        hv.setContentsMargins(0, 0, 0, 0)
        hv.setSpacing(0)
        self.doc_tabs = QTabBar()
        self.doc_tabs.setExpanding(False)
        self.doc_tabs.setTabsClosable(True)
        self.doc_tabs.setMovable(True)
        self.doc_tabs.setDrawBase(False)
        self.doc_tabs.currentChanged.connect(self._on_tab_changed)
        self.doc_tabs.tabCloseRequested.connect(self._close_tab)
        hv.addWidget(self.doc_tabs)
        hv.addWidget(self.find_bar)
        hv.addWidget(top, 1)
        self.setCentralWidget(holder)

        # 保存状态：点一下就能存，长文档不用去翻菜单
        self.save_state = QToolButton()
        self.save_state.setObjectName("saveState")
        self.save_state.setAutoRaise(True)
        self.save_state.setCursor(Qt.CursorShape.PointingHandCursor)
        self.save_state.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.save_state.clicked.connect(self.save_file)
        self.statusBar().addPermanentWidget(self.save_state)

        self.pos_label = QLabel("行 1，列 1")
        self.pos_label.setObjectName("statusPos")
        self.statusBar().addPermanentWidget(self.pos_label)
        self.status_label = QLabel("")          # 字数与阅读时长
        self.status_label.setObjectName("statusCount")
        self.statusBar().addPermanentWidget(self.status_label)

        self.theme_label = QLabel("")
        self.theme_label.setObjectName("statusTheme")
        self.statusBar().addPermanentWidget(self.theme_label)
        self._update_cursor_status()
        self._refresh_save_state()

    # ------------------------------------------------------------ 菜单栏
    def _build_menubar(self):
        """菜单栏与快捷键注册表都在 menus.MenuBuilder 里，这里只转一手。"""
        self._menus = MenuBuilder(self)
        self._menus.build_menubar()

    def apply_shortcuts(self):
        self._menus.apply_shortcuts()

    def open_shortcut_editor(self):
        self._menus.open_shortcut_editor()

    def _build_toolbar(self):
        """菜单栏下的格式工具条：按钮不抢焦点，点完能接着打字。"""
        bar = QToolBar("格式", self)
        bar.setObjectName("formatBar")
        bar.setMovable(False)
        bar.setFloatable(False)
        bar.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
        self.addToolBar(Qt.ToolBarArea.TopToolBarArea, bar)
        self.format_bar = bar

        def add(text, slot, tip, bold=False, italic=False, strike=False):
            btn = QToolButton(bar)
            btn.setObjectName("fmtBtn")
            btn.setText(text)
            btn.setToolTip(tip)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            font = btn.font()
            font.setBold(bold)
            font.setItalic(italic)
            font.setStrikeOut(strike)
            btn.setFont(font)
            btn.clicked.connect(slot)
            bar.addWidget(btn)
            return btn

        add("加粗", self.fmt_bold, "加粗（Ctrl+B）", bold=True)
        add("斜体", self.fmt_italic, "斜体（Ctrl+I）", italic=True)
        add("删除线", self.fmt_strike, "删除线（Ctrl+Shift+X）", strike=True)
        bar.addSeparator()
        add("代码", self.fmt_inline_code, "行内代码（Ctrl+E）")
        add("代码块", self.fmt_code_block, "代码块（Ctrl+Shift+C）")
        bar.addSeparator()
        add("链接", self.fmt_link, "插入链接（Ctrl+K）")
        add("图片", self.fmt_image, "插入图片（Ctrl+Shift+I）")
        bar.addSeparator()
        add("H1", self.fmt_h1, "标题 1（Ctrl+1）")
        add("H2", self.fmt_h2, "标题 2（Ctrl+2）")
        add("引用", self.fmt_quote, "引用（Ctrl+Shift+Q）")
        add("列表", self.fmt_list, "无序列表（Ctrl+Shift+U）")
        add("表格", self.fmt_table, "插入表格（Ctrl+Shift+T）")

        bar.setVisible(self.format_bar_visible)

    def toggle_format_bar(self, checked=None):
        if checked is None:
            checked = not getattr(self, "format_bar_visible", True)
        self.format_bar_visible = bool(checked)
        act = getattr(self, "act_toolbar", None)
        if act is not None:
            act.blockSignals(True)
            act.setChecked(self.format_bar_visible)
            act.blockSignals(False)
        self.format_bar.setVisible(self.format_bar_visible)
        self.settings.setValue(KEY_TOOLBAR, self.format_bar_visible)
        self.settings.sync()
        self.statusBar().showMessage(
            "格式工具条：" + ("显示" if self.format_bar_visible else "隐藏"), 1500)

    def _register_shortcuts(self):
        act = QAction(self)
        act.setShortcut(QKeySequence("Esc"))
        act.setShortcutContext(Qt.ShortcutContext.WindowShortcut)
        act.triggered.connect(self.escape_action)
        self.addAction(act)

    # ------------------------------------------------------------ 面板与布局
    def show_side_page(self, index):
        """0 = 文件树，1 = 大纲，2 = 搜索"""
        self.side_stack.setCurrentIndex(index)
        for i, btn in enumerate(self._side_buttons):
            btn.blockSignals(True)
            btn.setChecked(i == index)
            btn.blockSignals(False)
        if index == 0:
            self._refresh_file_page_state()

    def _refresh_file_page_state(self):
        """文件页按「有没有文件夹 / 有没有内容」切换树、筛选行与空提示。"""
        has_root = getattr(self, "folder_root", None) is not None
        self.tree_filter_row.setVisible(has_root)
        self._update_tree_crumb()
        if not has_root:
            self.welcome.setVisible(True)
            self._refresh_welcome()
            self.empty_hint.setVisible(False)
            self.file_tree.setVisible(False)
            return
        self.welcome.setVisible(False)
        needle = normalize_needle(self.tree_filter.text())
        if not needle and not self._folder_has_entries():
            self.empty_hint.setText("这个文件夹里没有 Markdown 文件")
        elif needle:
            try:
                rows = self.tree_proxy.rowCount(self.file_tree.rootIndex())
            except Exception:
                rows = 0
            if rows == 0:
                self.empty_hint.setText(f"没有匹配「{needle}」的文件")
            else:
                self.empty_hint.setVisible(False)
                self.file_tree.setVisible(True)
                return
        else:
            self.empty_hint.setVisible(False)
            self.file_tree.setVisible(True)
            return
        # 空状态时把树让出来，提示才能居中显示，而不是贴在侧栏底部
        self.file_tree.setVisible(False)
        self.empty_hint.setVisible(True)

    def _folder_has_entries(self):
        """直接看文件系统，避免目录还没读完时误报「没有文件」。"""
        root = getattr(self, "folder_root", None)
        if root is None:
            return False
        try:
            with os.scandir(root) as it:
                for entry in it:
                    try:
                        if entry.is_dir():
                            return True
                    except OSError:
                        return True
                    if entry.name.lower().endswith(
                            (".md", ".markdown", ".mdown", ".txt")):
                        return True
        except OSError:
            return True
        return False

    def _on_tree_dir_loaded(self, _path):
        """目录读完一轮后重算空状态：筛选结果可能刚好补上。"""
        if getattr(self, "folder_root", None) is not None:
            if self.side_stack.currentIndex() == 0:
                self._refresh_file_page_state()

    def _update_tree_crumb(self):
        shown, full = relative_crumb(
            getattr(self, "current_file", None), getattr(self, "folder_root", None))
        if not shown:
            self.tree_crumb.setText("")
            self.tree_crumb.setVisible(False)
            return
        self.tree_crumb.setText(shown)
        self.tree_crumb.setToolTip(full)
        self.tree_crumb.setVisible(True)

    def _on_tree_filter_changed(self, _text):
        if not hasattr(self, "_tree_filter_timer"):
            self._tree_filter_timer = QTimer(self)
            self._tree_filter_timer.setSingleShot(True)
            self._tree_filter_timer.setInterval(140)
            self._tree_filter_timer.timeout.connect(self._apply_tree_filter)
        self._tree_filter_timer.start()

    def _refresh_workspace_tree(self):
        tree = getattr(self, "workspace_tree", None)
        if tree is None:
            return
        tree.clear()
        roots = list(getattr(self, "folder_roots", []))
        tree.setVisible(len(roots) > 1)
        for root in roots:
            item = QTreeWidgetItem([root.name])
            item.setData(0, Qt.ItemDataRole.UserRole, str(root))
            item.setToolTip(0, str(root))
            item.setChildIndicatorPolicy(
                QTreeWidgetItem.ChildIndicatorPolicy.ShowIndicator)
            item.addChild(QTreeWidgetItem(["…"]))
            tree.addTopLevelItem(item)
            item.setExpanded(True)
            self._populate_workspace_item(item)

    def _populate_workspace_item(self, item):
        path_text = item.data(0, Qt.ItemDataRole.UserRole)
        if not path_text:
            return
        path = Path(path_text)
        if not path.is_dir():
            return
        if item.childCount() == 1 and item.child(0).text(0) == "…":
            item.removeChild(item.child(0))
        elif item.childCount():
            return
        try:
            entries = sorted(os.scandir(path), key=lambda e: (not e.is_dir(), e.name.lower()))
        except OSError:
            return
        for entry in entries:
            try:
                is_dir = entry.is_dir()
            except OSError:
                continue
            if not is_dir and entry.name.lower().endswith(
                    (".md", ".markdown", ".mdown", ".txt")):
                pass
            elif not is_dir:
                continue
            child = QTreeWidgetItem([entry.name])
            child.setData(0, Qt.ItemDataRole.UserRole, entry.path)
            child.setToolTip(0, entry.path)
            if is_dir:
                child.setChildIndicatorPolicy(
                    QTreeWidgetItem.ChildIndicatorPolicy.ShowIndicator)
                child.addChild(QTreeWidgetItem(["…"]))
            item.addChild(child)

    def _on_workspace_tree_clicked(self, item, _column=0):
        path_text = item.data(0, Qt.ItemDataRole.UserRole)
        if not path_text:
            return
        path = Path(path_text)
        if path.is_file():
            self.load_path(str(path))
        elif path.is_dir():
            if item.parent() is None:
                self._switch_folder_root(str(path))
                self.workspace_tree.setCurrentItem(item)
            else:
                item.setExpanded(not item.isExpanded())

    def _apply_tree_filter(self):
        needle = normalize_needle(self.tree_filter.text())
        self.tree_proxy.set_needle(needle)
        root = getattr(self, "folder_root", None)
        if root is not None:
            # 过滤会让旧根索引失效，重设一次再判断行数
            self.file_tree.setRootIndex(
                self.tree_proxy.mapFromSource(self.fs_model.index(str(root))))
            if needle:
                # 命中项往往藏在折叠的目录里，直接全展开才看得见
                self.file_tree.expandAll()
        self._refresh_file_page_state()

    def _collapse_tree(self):
        self.file_tree.collapseAll()
        self._refresh_file_page_state()

    def open_typography_check(self):
        """中文排版检查：列问题清单，双击跳源码，不自动改稿。"""
        if getattr(self, "focus_mode", False):
            self._set_focus_mode(False)
        text = self.current_text()
        issues = check_typography(text)
        if self._typography_dialog is None:
            self._typography_dialog = TypographyDialog(
                self, on_jump=self._jump_to_typography_issue,
                on_rescan=self._rescan_typography)
        self._typography_dialog.set_issues(issues, text.split("\n"))
        self._typography_dialog.show()
        self._typography_dialog.raise_()
        self._typography_dialog.activateWindow()
        if not issues:
            self.statusBar().showMessage("排版检查：没发现问题", 2500)

    def _rescan_typography(self):
        text = self.current_text()
        issues = check_typography(text)
        if self._typography_dialog is not None:
            self._typography_dialog.set_issues(issues, text.split("\n"))
        self.statusBar().showMessage(
            f"排版检查：{len(issues)} 处" if issues else "排版检查：没发现问题", 2500)

    def _jump_to_typography_issue(self, line, col):
        block = self.editor.document().findBlockByNumber(int(line))
        if not block.isValid():
            return
        pos = block.position() + max(0, min(int(col), len(block.text()) - 1))
        cur = QTextCursor(self.editor.document())
        cur.setPosition(pos)
        cur.setPosition(min(pos + 1, block.position() + len(block.text())),
                        QTextCursor.MoveMode.KeepAnchor)
        self._sync_guard = time.monotonic()
        self.editor.setFocus()
        self.editor.setTextCursor(cur)
        self.editor.centerCursor()
        self.statusBar().showMessage(f"已定位到第 {int(line) + 1} 行", 1800)

    def open_command_palette(self):
        """命令面板：把菜单里的可执行项收进一个搜索框。"""
        if self._command_palette is None:
            self._command_palette = CommandPalette(self)
        self._command_palette.set_commands(self._palette_commands())
        pal = self._command_palette
        pal.resize(600, 420)
        frame = self.frameGeometry()
        pal.move(max(0, frame.center().x() - pal.width() // 2),
                 max(0, frame.top() + 70))
        pal.show()
        pal.raise_()
        pal.activateWindow()
        pal.edit.setFocus()

    def _palette_commands(self):
        commands = []

        def clean(text):
            text = (text or "").replace("&", "")
            text = re.sub(r"\s*\([A-Za-z]\)$", "", text)
            return re.sub(r"^[\s●✓✔]+", "", text).strip()

        def walk(menu, trail):
            for act in menu.actions():
                if act.isSeparator():
                    continue
                sub = act.menu()
                if sub is not None:
                    label = clean(sub.title())
                    walk(sub, trail + [label] if label else trail)
                    continue
                if not act.isVisible() or not act.isEnabled():
                    continue
                title = clean(act.text())
                if not title or title == "命令面板":
                    continue
                commands.append(Command(title, act.shortcut().toString(),
                                        act.trigger, " / ".join(trail)))

        for top in self.menuBar().actions():
            if top.menu() is not None:
                walk(top.menu(), [clean(top.text())])
        return commands

    def open_search(self):
        """侧栏搜索页 + 焦点进输入框；专注模式下先退出专注。"""
        if getattr(self, "focus_mode", False):
            self._set_focus_mode(False)
        self.sidebar.setVisible(True)
        self.show_side_page(2)
        # 侧栏太窄时结果只剩省略号，顺手放宽（分栏比例照旧可拖）
        if self.sidebar.width() < 260:
            sizes = self.splitter.sizes()
            if len(sizes) == 3:
                extra = 280 - sizes[0]
                sizes[0] = 280
                sizes[1] = max(360, sizes[1] - extra)
                self.splitter.setSizes(sizes)
        self._refresh_view_actions()
        # 有选中文字就带过来搜，省一次粘贴
        if not self.search_panel.edit.text():
            cur = self._cursor()
            if cur.hasSelection():
                sel = cur.selectedText().replace("\u2029", "\n").strip()
                if sel and "\n" not in sel and len(sel) <= 120:
                    self.search_panel.edit.setText(sel)
        self.search_panel.focus_input()

    def open_search_hit(self, path, line, column, length=0):
        """从搜索结果跳到源码：必要时先打开文件，再选中命中并处中滚动。"""
        target = Path(path)
        if not target.is_file():
            QMessageBox.information(self, "文件不存在",
                                    f"找不到文件（可能已移动或删除）：\n{path}")
            self.search_panel.run_search()
            return
        if str(target.resolve()) != (self.current_file or ""):
            if not self.load_path(str(target)):
                return
        doc = self.editor.document()
        block = doc.findBlockByNumber(max(0, line - 1))
        if not block.isValid():
            return
        line_len = len(block.text())
        start = block.position() + max(0, min(column - 1, line_len))
        end = min(start + max(0, length), block.position() + line_len)
        cur = QTextCursor(doc)
        cur.setPosition(start)
        if end > start:
            cur.setPosition(end, QTextCursor.MoveMode.KeepAnchor)
        self.editor.setTextCursor(cur)
        self.editor.centerCursor()
        self.editor.setFocus()
        self.statusBar().showMessage(f"{target.name} · 第 {line} 行", 2500)

    def open_file_paths(self):
        """返回当前窗口中所有已打开文档路径，供窗口管理器冲突检查。"""
        paths = []
        for state in self._tab_states.values():
            path = state.get("file")
            if path and path not in paths:
                paths.append(path)
        if self.current_file and self.current_file not in paths:
            paths.append(self.current_file)
        return paths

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
        if getattr(self, "focus_mode", False):
            self._set_focus_mode(False)      # 专注态下点面板开关 = 退出专注
            return
        self.sidebar.setVisible(self.sidebar.isHidden())
        self._refresh_view_actions()

    def toggle_preview(self):
        if getattr(self, "focus_mode", False):
            self._set_focus_mode(False)
            return
        show = self.preview.isHidden()
        self.preview.setVisible(show)
        if show:
            self.render_now()
        self._refresh_view_actions()

    def toggle_focus_mode(self, checked=None):
        if checked is None:
            checked = not self.focus_mode
        self._set_focus_mode(bool(checked))

    def _set_focus_mode(self, on):
        """只留源码区并把版心居中；退出时还原进入前的面板状态。"""
        if on and not self.focus_mode:
            self._focus_prev = (not self.sidebar.isHidden(),
                                not self.preview.isHidden())
        self.focus_mode = on
        if on:
            self.sidebar.setVisible(False)
            self.preview.setVisible(False)
        else:
            sidebar, preview = self._focus_prev or (True, True)
            self.sidebar.setVisible(sidebar)
            self.preview.setVisible(preview)
            if preview:
                self.render_now()
        self.editor.set_centered(on)
        self._refresh_view_actions()
        act = getattr(self, "act_focus", None)
        if act is not None:
            act.blockSignals(True)
            act.setChecked(on)
            act.blockSignals(False)
        self.statusBar().showMessage(
            "专注模式：Esc 退出" if on else "已退出专注模式", 2500)

    def reset_layout(self):
        if getattr(self, "focus_mode", False):
            self._set_focus_mode(False)
        self.sidebar.setVisible(True)
        self.preview.setVisible(True)
        self._refresh_view_actions()
        self.render_now()
        self.statusBar().showMessage("布局已重置", 2000)

    def toggle_fullscreen(self):
        """进入 / 退出全屏（F11）。"""
        self.showNormal() if self.isFullScreen() else self.showFullScreen()

    def changeEvent(self, event):                    # noqa: N802 (Qt 命名)
        if event.type() == event.Type.WindowStateChange:
            self._sync_fullscreen_action()
        super().changeEvent(event)

    def _sync_fullscreen_action(self):
        act = getattr(self, "act_fullscreen", None)
        if act is not None:
            act.blockSignals(True)
            act.setChecked(self.isFullScreen())
            act.blockSignals(False)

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
        from PyQt6.QtCore import PYQT_VERSION_STR, QT_VERSION_STR

        QMessageBox.about(
            self, "关于 Nibmark",
            f"<b>Nibmark</b> {__version__}<br><br>"
            f"本地 Markdown 编辑器，写作、预览、导出都不需要联网。<br><br>"
            f"许可：{LICENSE_NAME} · 第三方组件见「帮助 → 开源组件与许可」<br>"
            f"源码：<a href='{SOURCE_HOME}'>{SOURCE_HOME}</a><br>"
            f"镜像：<a href='{SOURCE_MIRROR}'>{SOURCE_MIRROR}</a><br><br>"
            f"主题 {len(self.all_themes())} 套 · Pygments 离线高亮 · KaTeX · Mermaid<br>"
            f"资源：{'本地离线' if self.assets['offline'] else 'CDN'}<br>"
            f"运行环境：Python {platform.python_version()} · "
            f"PyQt {PYQT_VERSION_STR} / Qt {QT_VERSION_STR}<br>"
            f"主题目录：{THEME_DIR}<br>"
            f"数据目录：{user_data_dir()}<br>"
            f"日志目录：{log_dir()}")

    def open_source_home(self):
        """GPLv3 要求随二进制给源码：菜单里留一条直达仓库的入口。"""
        QDesktopServices.openUrl(QUrl(SOURCE_HOME))

    # ------------------------------------------------------------ 设置
    def show_third_party_notices(self):
        """第三方组件与许可：安装包里同样有一份，保证二进制分发也有声明。"""
        text = ""
        for base in (RES_DIR, WORK_DIR, Path(__file__).resolve().parent.parent):
            candidate = Path(base) / "THIRD_PARTY_NOTICES.md"
            try:
                if candidate.is_file():
                    text = candidate.read_text(encoding="utf-8")
                    break
            except OSError:
                continue
        if not text:
            text = (
                f"Nibmark 以 {LICENSE_NAME} 发布，源码在 {SOURCE_HOME}\n"
                f"（镜像：{SOURCE_MIRROR}）。分发二进制时请一并提供同一版本的源码。\n\n"
                "捆绑的第三方组件：\n"
                "- Qt / PyQt6：GPLv3（本项目按其条款分发）\n"
                "- Python-Markdown：BSD-3-Clause\n"
                "- Pygments：BSD-2-Clause\n"
                "- KaTeX：MIT\n"
                "- Mermaid：MIT\n"
            )
        box = QMessageBox(self)
        box.setWindowTitle("开源组件与许可")
        box.setIcon(QMessageBox.Icon.Information)
        box.setText("Nibmark 使用以下开源组件，许可与版权归各自作者所有。")
        box.setDetailedText(text)
        box.setStandardButtons(QMessageBox.StandardButton.Ok)
        box.exec()

    def open_settings(self):
        dlg = SettingsDialog(self, mode=self.image_mode, folder=self.image_dir,
                             naming=self.image_naming,
                             autosave=self.autosave_seconds,
                             image_compress=self.image_compress,
                             font_size=self.font_size, word_wrap=self.word_wrap,
                             syntax_highlight=self.syntax_highlight,
                             line_numbers=self.line_numbers,
                             auto_pair=self.auto_pair,
                             target_words=self.target_words,
                             theme=self.theme_name,
                             themes=[(key, self._theme_label(key),
                                      self.theme_group_title(key))
                                     for key in self.theme_keys()],
                             preview_width=self.preview_width)
        if not dlg.exec():
            return
        mode, folder, naming = dlg.image_settings()
        self.image_mode, self.image_dir, self.image_naming = mode, folder, naming
        self.image_compress = dlg.image_compress()
        self.autosave_seconds = dlg.autosave_seconds()
        editor = dlg.editor_settings()
        self.font_size = editor["font_size"]
        self.word_wrap = editor["word_wrap"]
        self.syntax_highlight = editor["syntax_highlight"]
        self.line_numbers = editor["line_numbers"]
        self.auto_pair = editor["auto_pair"]
        self.target_words = editor["target_words"]
        appearance = dlg.appearance_settings()
        self.preview_width = appearance["preview_width"]
        self.settings.setValue(KEY_IMAGE_MODE, mode)
        self.settings.setValue(KEY_IMAGE_DIR, folder)
        self.settings.setValue(KEY_IMAGE_NAMING, naming)
        self.settings.setValue(KEY_IMAGE_COMPRESS, self.image_compress)
        self.settings.setValue(KEY_AUTO_SAVE, self.autosave_seconds)
        self.settings.setValue(KEY_FONT_SIZE, self.font_size)
        self.settings.setValue(KEY_WORD_WRAP, self.word_wrap)
        self.settings.setValue(KEY_SYNTAX_HL, self.syntax_highlight)
        self.settings.setValue(KEY_LINE_NUMBERS, self.line_numbers)
        self.settings.setValue(KEY_AUTO_PAIR, self.auto_pair)
        self.settings.setValue(KEY_TARGET_WORDS, self.target_words)
        self.settings.setValue(KEY_PREVIEW_WIDTH, self.preview_width)
        self.settings.sync()
        self._apply_autosave_interval()
        self.apply_editor_options()
        if appearance["theme"] != self.theme_name:
            self.set_theme(appearance["theme"])
        else:
            self.render_now(force=True)
        self._refresh_status(self.current_text())
        for attr, value in (("act_wrap", self.word_wrap),
                            ("act_line_numbers", self.line_numbers),
                            ("act_auto_pair", self.auto_pair)):
            act = getattr(self, attr, None)
            if act is not None:
                act.blockSignals(True)
                act.setChecked(value)
                act.blockSignals(False)
        width_text = "铺满" if self.preview_width <= 0 else f"{self.preview_width} px"
        self.statusBar().showMessage(
            f"图片位置：{self.image_location_text()}"
            f" · 自动保存：{self._autosave_text()}"
            f" · 字号：{self.font_size} pt"
            f" · 预览宽度：{width_text}", 3500)

    def image_location_text(self):
        if self.image_mode == "custom":
            return self.image_dir or "未设置，将用文档同级 assets/"
        if self.image_mode == "doc_folder":
            return "文档同名文件夹"
        return "文档同级 assets/"

    # ------------------------------------------------------------ 设置搬运
    def export_settings_file(self):
        """把设置导成 JSON，换机器时带过去。只含设置，不含最近文件与会话。"""
        path, _ = QFileDialog.getSaveFileName(
            self, "导出设置", "nibmark-settings.json", "JSON (*.json)")
        if not path:
            return
        if not path.lower().endswith(".json"):
            path += ".json"
        try:
            text = prefs.dump(self.settings)
            with open(path, "w", encoding="utf-8") as f:
                f.write(text)
        except Exception as e:
            QMessageBox.critical(self, "导出失败", f"设置导出失败：{e}")
            return
        self.statusBar().showMessage(
            f"已导出设置：{Path(path).name} · {prefs.summary(prefs.collect(self.settings))}",
            5000)

    def import_settings_file(self):
        """导入设置：先校验，再让用户确认覆盖范围，最后写回并提示重启。"""
        path, _ = QFileDialog.getOpenFileName(
            self, "导入设置", "", "JSON (*.json)")
        if not path:
            return
        try:
            with open(path, encoding="utf-8") as f:
                values = prefs.parse(f.read())
        except Exception as e:
            QMessageBox.warning(self, "导入失败", f"这个文件不能被识别：\n{e}")
            return
        if not values:
            QMessageBox.information(self, "没有可导入的设置", "文件里没有本程序认识的设置项。")
            return
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Question)
        box.setWindowTitle("导入设置")
        box.setText(f"将覆盖当前设置：{prefs.summary(values)}")
        box.setInformativeText("最近打开、窗口布局、会话位置不受影响。\n"
                               "字号、缩放、预览宽度和主题要重启后完全生效。")
        yes = box.addButton("导入", QMessageBox.ButtonRole.AcceptRole)
        box.addButton("取消", QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(yes)
        box.exec()
        if box.clickedButton() is not yes:
            return
        try:
            written = prefs.apply(self.settings, values)
        except Exception as e:
            QMessageBox.critical(self, "导入失败", f"写入设置失败：{e}")
            return
        self.statusBar().showMessage(
            f"已导入 {len(written)} 项设置，重启 Nibmark 后全部生效", 6000)

    # ------------------------------------------------------------ 版本历史
    def _sweep_history(self):
        """启动后台清扫：历史目录里超过 180 天的快照不再留。"""
        try:
            cleanup_history()
        except Exception:
            pass

    def _snapshot_history(self, text):
        """保存成功后留一份快照；历史目录不可写时安静跳过，不影响保存。"""
        if not self.current_file:
            return
        try:
            save_snapshot(self.current_file, text, HISTORY_LIMIT)
        except Exception:
            pass

    def open_history(self):
        if not self.current_file:
            self.statusBar().showMessage("先保存文档，才有版本历史", 3000)
            return
        dlg = HistoryDialog(self, self.current_file, self.current_text(),
                            HISTORY_LIMIT)
        if not dlg.exec():
            return
        text = dlg.chosen_text()
        if text is None or text == self.current_text():
            return
        cursor = self.editor.textCursor()
        cursor.beginEditBlock()            # 整次恢复算一步，Ctrl+Z 能整体撤掉
        cursor.select(QTextCursor.SelectionType.Document)
        cursor.insertText(text)
        cursor.endEditBlock()
        self._set_dirty(True)
        self.render_now(force=True)
        self._refresh_status(text)
        self.statusBar().showMessage(
            "已恢复历史版本，尚未保存（Ctrl+S 保存，Ctrl+Z 撤销这次恢复）", 6000)

    # ------------------------------------------------------------ 自动保存
    def _load_autosave_seconds(self):
        try:
            value = int(self.settings.value(KEY_AUTO_SAVE, 30))
        except (TypeError, ValueError):
            value = 30
        return value if value >= 0 else 0

    def _apply_autosave_interval(self):
        timer = getattr(self, "_autosave_timer", None)
        if timer is None:
            return
        timer.stop()
        if self.autosave_seconds > 0:
            timer.setInterval(int(self.autosave_seconds) * 1000)
            timer.start()

    def _autosave_text(self):
        return (f"每 {self.autosave_seconds} 秒" if self.autosave_seconds > 0
                else "关闭")

    def _autosave_tick(self):
        """只静默保存“已命名且已修改”的文档；不覆盖外部更改，不弹窗。"""
        if not getattr(self, "_dirty", False) or not self.current_file:
            return
        try:
            stat = Path(self.current_file).stat()
        except OSError:
            return
        if self._disk_mtime is not None and stat.st_mtime_ns != self._disk_mtime:
            # 磁盘已被其他程序改动：跳过本轮，交给外部修改检测流程处理
            self.statusBar().showMessage("检测到文件已被外部修改，已跳过自动保存", 3000)
            return
        try:
            write_text_file(self.current_file, self.current_text())
        except Exception:
            return
        self._set_dirty(False)
        self._record_disk_state()
        self._watch_current_file()
        self.statusBar().showMessage("已自动保存", 1500)

    # ------------------------------------------------------------ 编辑器视图
    def _load_flag(self, key, default=True):
        raw = self.settings.value(key, default)
        if isinstance(raw, bool):
            return raw
        return str(raw).strip().lower() not in ("false", "0", "no", "off", "")

    def _load_target_words(self):
        try:
            value = int(self.settings.value(KEY_TARGET_WORDS, 0))
        except (TypeError, ValueError):
            value = 0
        return max(0, min(TARGET_WORDS_MAX, value))

    def _load_font_size(self):
        try:
            value = int(self.settings.value(KEY_FONT_SIZE, DEFAULT_FONT_SIZE))
        except (TypeError, ValueError):
            value = DEFAULT_FONT_SIZE
        return max(FONT_SIZE_MIN, min(FONT_SIZE_MAX, value))

    def _load_zoom(self):
        try:
            value = float(self.settings.value(KEY_ZOOM, 1.0))
        except (TypeError, ValueError):
            value = 1.0
        return max(ZOOM_MIN, min(ZOOM_MAX, round(value, 2)))

    def _load_preview_width(self):
        try:
            value = int(self.settings.value(KEY_PREVIEW_WIDTH, PREVIEW_WIDTH_DEFAULT))
        except (TypeError, ValueError):
            value = PREVIEW_WIDTH_DEFAULT
        if value == 0:
            return 0                      # 铺满
        if value < 0:
            return PREVIEW_WIDTH_DEFAULT
        return max(PREVIEW_WIDTH_MIN, min(PREVIEW_WIDTH_MAX, value))

    def _load_pdf_options(self):
        """读回上次用的 PDF 版式；任何一项坏掉都回落默认值，不让导出失败。"""
        paper = str(self.settings.value(KEY_PDF_PAPER, "A4") or "A4")
        if paper not in {key for key, _ in PDF_PAPERS}:
            paper = "A4"
        try:
            margin = int(self.settings.value(KEY_PDF_MARGIN, 12))
        except (TypeError, ValueError):
            margin = 12
        return {
            "paper": paper,
            "landscape": self._load_flag(KEY_PDF_LANDSCAPE, False),
            "margin": margin if margin in (12, 20, 25) else 12,
            "page_number": self._load_flag(KEY_PDF_PAGENUM, True),
            "title_header": self._load_flag(KEY_PDF_HEADER, False),
        }

    def _save_pdf_options(self, options):
        self.settings.setValue(KEY_PDF_PAPER, options["paper"])
        self.settings.setValue(KEY_PDF_LANDSCAPE, options["landscape"])
        self.settings.setValue(KEY_PDF_MARGIN, options["margin"])
        self.settings.setValue(KEY_PDF_PAGENUM, options["page_number"])
        self.settings.setValue(KEY_PDF_HEADER, options["title_header"])
        self.settings.sync()

    def _scaled_font(self):
        font = QFont("Consolas")
        font.setStyleHint(QFont.StyleHint.Monospace)
        font.setPointSizeF(max(6.0, min(40.0, self.font_size * self.zoom)))
        return font

    def _apply_editor_font(self):
        font = self._scaled_font()
        self.editor.setFont(font)
        width = self.editor.fontMetrics().horizontalAdvance(" ")
        self.editor.setTabStopDistance(max(8, width * 4))
        self.editor.refresh_line_numbers()

    def apply_zoom(self):
        """缩放同时作用于源码字号与预览页，两个面板的视觉大小保持一致。"""
        self._apply_editor_font()
        try:
            self.preview.setZoomFactor(self.zoom)
        except Exception:
            pass

    def _set_zoom(self, value, announce=True):
        value = max(ZOOM_MIN, min(ZOOM_MAX, round(float(value), 2)))
        if value != self.zoom:
            self.zoom = value
            self.settings.setValue(KEY_ZOOM, value)
            self.settings.sync()
            self.apply_zoom()
        if announce:
            self.statusBar().showMessage(f"缩放 {int(round(value * 100))}%", 1500)

    def zoom_in(self):
        self._set_zoom(self.zoom + 0.1)

    def zoom_out(self):
        self._set_zoom(self.zoom - 0.1)

    def zoom_reset(self):
        self._set_zoom(1.0)

    def toggle_line_numbers(self, checked=None):
        if checked is None:
            checked = not getattr(self, "line_numbers", True)
        self.line_numbers = bool(checked)
        act = getattr(self, "act_line_numbers", None)
        if act is not None:
            act.blockSignals(True)
            act.setChecked(self.line_numbers)
            act.blockSignals(False)
        self.settings.setValue(KEY_LINE_NUMBERS, self.line_numbers)
        self.settings.sync()
        self.editor.set_line_numbers_visible(self.line_numbers)
        self._refresh_extra_selections()
        self.statusBar().showMessage(
            "行号与当前行：" + ("显示" if self.line_numbers else "隐藏"), 1500)

    def toggle_auto_pair(self, checked=None):
        if checked is None:
            checked = not getattr(self, "auto_pair", True)
        self.auto_pair = bool(checked)
        act = getattr(self, "act_auto_pair", None)
        if act is not None:
            act.blockSignals(True)
            act.setChecked(self.auto_pair)
            act.blockSignals(False)
        self.settings.setValue(KEY_AUTO_PAIR, self.auto_pair)
        self.settings.sync()
        self.editor.set_auto_pair(self.auto_pair)
        self.statusBar().showMessage(
            "括号自动配对：" + ("开启" if self.auto_pair else "关闭"), 1500)

    def toggle_word_wrap(self, checked=None):
        if checked is None:
            checked = not getattr(self, "word_wrap", True)
        self.word_wrap = bool(checked)
        act = getattr(self, "act_wrap", None)
        if act is not None:
            act.blockSignals(True)
            act.setChecked(self.word_wrap)
            act.blockSignals(False)
        self.settings.setValue(KEY_WORD_WRAP, self.word_wrap)
        self.settings.sync()
        self._apply_word_wrap()
        self.statusBar().showMessage(
            "自动换行：" + ("开启" if self.word_wrap else "关闭"), 1500)

    def _apply_word_wrap(self):
        self.editor.setLineWrapMode(
            QPlainTextEdit.LineWrapMode.WidgetWidth if self.word_wrap
            else QPlainTextEdit.LineWrapMode.NoWrap)

    def apply_editor_options(self):
        """设置确认后统一生效：字号、换行、语法高亮、行号。"""
        self._apply_editor_font()
        self._apply_word_wrap()
        self.editor.set_line_numbers_visible(self.line_numbers)
        self.editor.set_auto_pair(self.auto_pair)
        self._refresh_extra_selections()
        highlighter = getattr(self, "highlighter", None)
        if highlighter is not None:
            highlighter.set_theme(self.current_theme())
            highlighter.set_enabled(self.syntax_highlight)

    def _refresh_extra_selections(self):
        """把"查找命中"和"当前行底色"合成一次设置，避免互相清掉。"""
        sels = list(getattr(self, "_find_selections", []))
        color = getattr(self, "_band_color", None)
        if color is not None and color.alpha() and self.line_numbers:
            band = QTextEdit.ExtraSelection()
            band.format.setBackground(color)
            band.format.setProperty(QTextFormat.Property.FullWidthSelection, True)
            # 跟随真实光标：早前这里从文档开头新建光标，当前行永远停在第一行
            cursor = QTextCursor(self.editor.textCursor())
            cursor.clearSelection()
            cursor.movePosition(QTextCursor.MoveOperation.StartOfBlock)
            band.cursor = cursor
            sels.append(band)
        self.editor.setExtraSelections(sels)

    def _update_cursor_status(self):
        label = getattr(self, "pos_label", None)
        if label is None:
            return
        cur = self.editor.textCursor()
        text = f"行 {cur.blockNumber() + 1}，列 {cur.positionInBlock() + 1}"
        if cur.hasSelection():
            sel = cur.selectedText().replace("\u2029", "\n")
            chars = len(sel) - sum(sel.count(ch) for ch in " \t\r\n\u3000\f\v")
            text += f" · 已选 {chars} 字"
        label.setText(text)
        self._refresh_extra_selections()
        self._sync_outline_selection()

    def _refresh_status(self, text):
        chars = len(text) - sum(text.count(c) for c in " \t\r\n\u3000\f\v")
        words = len(re.findall(r"[A-Za-z0-9]+|[\u4e00-\u9fff]", text))
        minutes = max(1, round(chars / 400)) if chars else 0
        goal = max(0, getattr(self, "target_words", 0))
        parts = []
        if goal:
            pct = min(999, round(chars * 100 / goal))
            parts.append(f"{chars:,} / {goal:,} 字 · {pct}%")
        elif chars:
            parts.append(f"{chars:,} 字")
        else:
            parts.append("0 字")
        if chars and not goal:
            parts.append(f"约 {minutes} 分钟")
        self.status_label.setText(" · ".join(parts))
        tech = [
            f"{words} 词",
            "Pygments" if HAS_PYGMENTS else "代码不高亮",
            "离线资源" if self.assets["offline"] else "CDN 资源",
        ]
        if goal:
            tech.insert(1, f"写作目标 {goal:,} 字，已完成 {min(999, round(chars * 100 / goal))}%")
        self.status_label.setToolTip(" · ".join(tech))
        theme = self.current_theme()
        self.theme_label.setText(theme["label"])
        self.theme_label.setToolTip(f"当前主题：{theme['label']}（视图 → 主题，Ctrl+Shift+]）")

    def _set_dirty(self, flag):
        if flag == self._dirty:
            return
        self._dirty = flag
        self._update_title()
        self._update_tab_label()

    def _refresh_save_state(self):
        """状态栏上的保存状态：脏了就点亮，点一下直接存。"""
        btn = getattr(self, "save_state", None)
        if btn is None:
            return
        if self._dirty:
            text, state = "未保存 · 点此保存", "dirty"
            tip = "有未保存的修改，点击保存（Ctrl+S）"
        elif self.current_file:
            text, state = "已保存", "saved"
            tip = f"已保存：{self.current_file}"
        else:
            text, state = "尚未保存 · 点此保存", "untitled"
            tip = "还没有文件名，点击选择保存位置（Ctrl+S）"
        if btn.text() != text:
            btn.setText(text)
        btn.setToolTip(tip)
        if btn.property("state") != state:
            btn.setProperty("state", state)
            btn.style().unpolish(btn)
            btn.style().polish(btn)

    def _update_title(self):
        name = Path(self.current_file).name if self.current_file else "未命名.md"
        workspace = (Path(self.workspace_file).stem
                     if getattr(self, "workspace_file", None) else "")
        suffix = f" · {workspace}" if workspace else ""
        self.setWindowTitle(("● " if self._dirty else "")
                            + f"{name} - {APP_NAME}{suffix}")
        self._refresh_save_state()
        if hasattr(self, "tree_crumb"):
            self._update_tree_crumb()
        self._update_tab_label()

    def _update_tab_label(self):
        if not hasattr(self, "doc_tabs") or self._tab_id is None:
            return
        index = self.doc_tabs.currentIndex()
        if index < 0:
            return
        name = Path(self.current_file).name if self.current_file else "未命名.md"
        self.doc_tabs.setTabText(index, ("● " if self._dirty else "") + name)
        self.doc_tabs.setTabToolTip(index, self.current_file or "未命名文档")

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
        self._find_selections = []
        self._refresh_extra_selections()
        self.editor.setFocus()

    def escape_action(self):
        if self.find_bar.isVisible():
            self.close_find()
        elif self.isFullScreen():
            self.showNormal()
        elif getattr(self, "focus_mode", False):
            self._set_focus_mode(False)
        else:
            self.editor.setFocus()

    def _flags(self, backward=False):
        flags = QTextDocument.FindFlag(0)
        if self.case_box.isChecked():
            flags |= QTextDocument.FindFlag.FindCaseSensitively
        if backward:
            flags |= QTextDocument.FindFlag.FindBackward
        return flags

    def _on_regex_toggled(self):
        enable = self.regex_box.isChecked()
        # 正则模式下“全词匹配”没有意义，由正则自己控制边界
        self.whole_box.setEnabled(not enable)
        self.highlight_matches()

    def _regex(self):
        """按当前开关构建正则；表达式非法或为空返回 None。"""
        return regex_from_controls(self)

    def _find(self, backward=False):
        if not self.find_edit.text():
            self.statusBar().showMessage("请输入查找内容", 1500)
            return False
        doc = self.editor.document()
        rx = self._regex()
        if rx is None:
            self.statusBar().showMessage("正则表达式无效", 2500)
            self.highlight_matches()
            return False
        flags = QTextDocument.FindFlag.FindBackward if backward else QTextDocument.FindFlag(0)
        cur = doc.find(rx, self.editor.textCursor(), flags)
        if cur.isNull():
            edge = QTextCursor(doc)
            edge.movePosition(QTextCursor.MoveOperation.End if backward
                              else QTextCursor.MoveOperation.Start)
            cur = doc.find(rx, edge, flags)
        if cur.isNull():
            self.statusBar().showMessage("没有找到匹配项", 2000)
            self.highlight_matches()
            return False
        self.editor.setTextCursor(cur)
        self.highlight_matches()
        return True

    def find_next(self): self._find(False)
    def find_prev(self): self._find(True)

    def replace_one(self):
        if not self.find_edit.text():
            return
        rx = regex_from_controls(self)
        if rx is None:
            self.statusBar().showMessage("正则表达式无效", 2500)
            return
        cur = self._cursor()
        if selection_is_full_match(cur, rx):
            sel = cur.selectedText().replace("\u2029", "\n")
            repl = replacement_for(rx, sel, self.replace_edit.text(),
                                   checked(self, "regex_box"))
            cur.insertText(repl)
            self.editor.setTextCursor(cur)
        self._find(False)

    def replace_all(self):
        if not self.find_edit.text():
            return
        rx = regex_from_controls(self)
        if rx is None:
            self.statusBar().showMessage("正则表达式无效", 2500)
            return
        repl = self.replace_edit.text()
        use_regex = checked(self, "regex_box")
        doc = self.editor.document()
        cur = QTextCursor(doc)
        count = 0
        cur.beginEditBlock()
        while True:
            cur = doc.find(rx, cur, QTextDocument.FindFlag(0))
            if cur.isNull():
                break
            if cur.selectionStart() == cur.selectionEnd():
                cur.movePosition(QTextCursor.MoveOperation.NextCharacter)
                continue
            matched_text = cur.selectedText().replace("\u2029", "\n")
            cur.insertText(replacement_for(rx, matched_text, repl, use_regex))
            count += 1
        cur.endEditBlock()
        self.statusBar().showMessage(f"已替换 {count} 处", 3000)
        self.highlight_matches()

    def highlight_matches(self):
        needle = self.find_edit.text()
        if not needle or not self.find_bar.isVisible():
            self._find_selections = []
            self._refresh_extra_selections()
            self.find_count.setText("0/0")
            return
        rx = self._regex()
        if rx is None:
            self._find_selections = []
            self._refresh_extra_selections()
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

        max_highlight = 2000      # 大文件搜常见字符时不建几万个 ExtraSelection 卡死界面
        sels, total = [], 0
        cur = QTextCursor(doc)
        while True:
            cur = doc.find(rx, cur, QTextDocument.FindFlag(0))
            if cur.isNull():
                break
            if cur.selectionStart() == cur.selectionEnd():
                cur.movePosition(QTextCursor.MoveOperation.NextCharacter)
                continue
            total += 1
            if len(sels) < max_highlight:
                sel = QTextEdit.ExtraSelection()
                sel.format = fmt
                sel.cursor = QTextCursor(cur)
                sels.append(sel)
        self._find_selections = sels
        self._refresh_extra_selections()

        cpos = self.editor.textCursor().position()
        current = 0
        for i, sel in enumerate(sels, 1):
            if sel.cursor.selectionStart() <= cpos <= sel.cursor.selectionEnd():
                current = i
                break
        self.find_count.setText(f"{current}/{total}")

    # ------------------------------------------------------------ 粘贴
    _IMG_EXTS = (".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".svg")

    def _can_insert_mime(self, mime):
        return mime.hasImage() or mime.hasText() or mime.hasUrls() or mime.hasHtml()

    def _can_save_image_here(self):
        """文档未保存时，只有配好了非空的自定义目录才允许直接落盘。"""
        if self.current_file:
            return True
        return self.image_mode == MODE_CUSTOM and bool(self.image_dir.strip())

    def _need_doc_warning(self):
        QMessageBox.information(
            self, "先保存文档",
            "当前图片存放方式需要文档路径来计算位置。请先保存文档，\n"
            "或在「文件 → 设置…」里改成固定的自定义图片目录。")
        return

    def _insert_image(self, link, alt="图片"):
        label = (alt or "图片").replace("]", r"\]").replace("\n", " ")
        if any(ch.isspace() for ch in link):
            self.editor.textCursor().insertText(f"![{label}](<{link}>)")
        else:
            self.editor.textCursor().insertText(f"![{label}]({link})")

    def _insert_link(self, text, link):
        if any(ch.isspace() for ch in link):
            link = f"<{link}>"
        self.editor.textCursor().insertText(f"[{text}]({link})")

    def _adjust_link_for_unsaved(self, path, link):
        """未保存文档时相对路径没有参照目录，退用绝对路径保证能显示。"""
        return link if self.current_file else absolute_link(path)

    def _insert_mime(self, mime):
        if mime.hasImage():
            if not self._can_save_image_here():
                self._need_doc_warning()
                return
            img = mime.imageData()
            if not isinstance(img, QImage):
                return
            if self.image_compress:
                data, ext = optimize_image(img), ".png"
            else:
                buf = QByteArray()
                dev = QBuffer(buf)
                dev.open(QBuffer.OpenModeFlag.WriteOnly)
                img.save(dev, "PNG")
                dev.close()
                data, ext = bytes(buf), ".png"
            if not data:
                return
            doc_for_dir = self.current_file or str(Path(self.image_dir) / "_unsaved_.md")
            try:
                path, link = save_bytes(data, ext, doc_for_dir,
                                        self.image_mode, self.image_dir,
                                        self.image_naming)
            except Exception as e:
                QMessageBox.warning(self, "保存失败", f"图片写入失败：{e}")
                return
            self._insert_image(self._adjust_link_for_unsaved(path, link), alt="截图")
            self.statusBar().showMessage("图片已保存", 3000)
            return

        if mime.hasUrls():
            handled = False
            for u in mime.urls():
                local = u.toLocalFile()
                if not local:
                    # 网络地址：带图片后缀才按图片插入，普通网页链接插成超链接
                    if Path(u.path()).suffix.lower() in self._IMG_EXTS:
                        self._insert_image(u.toString())
                    else:
                        self._insert_link(u.toString(), u.toString())
                    handled = True
                    continue
                src = Path(local)
                if src.suffix.lower() in self._IMG_EXTS:
                    if not self._can_save_image_here():
                        self._need_doc_warning()
                        return
                    try:
                        path, link = self._store_image_file(src)
                        self._insert_image(self._adjust_link_for_unsaved(path, link),
                                           alt=src.stem)
                    except Exception as e:
                        self.statusBar().showMessage(f"复制失败：{e}", 4000)
                else:
                    # 非图片文件插入普通文件链接，不再伪装成图片
                    self._insert_link(src.name, src.as_posix())
                handled = True
            if handled:
                return

        # 从网页复制的富文本：转成等价的 Markdown，别把链接和格式一起丢掉
        if mime.hasHtml():
            markdown = html_to_markdown(mime.html())
            if markdown.strip():
                self.editor.textCursor().insertText(markdown)
                self.statusBar().showMessage("已按 Markdown 粘贴（保留链接与格式）", 3000)
                return

        if mime.hasText():
            self.editor.textCursor().insertText(mime.text())

    def _store_image_file(self, src):
        """拖入的图片：需要压缩时重新编码写入，否则保持原样复制。"""
        data = src.read_bytes()
        ext = src.suffix.lower()
        if not self.image_compress:
            return copy_file(src, self.current_file or src, self.image_mode,
                             self.image_dir, self.image_naming)
        new_data, new_ext = optimize_bytes(data, ext)
        if new_data is data:                 # 不需要压（或压不动）：走原来的复制
            return copy_file(src, self.current_file or src, self.image_mode,
                             self.image_dir, self.image_naming)
        doc_for_dir = self.current_file or str(Path(self.image_dir) / "_unsaved_.md")
        return save_bytes(new_data, new_ext, doc_for_dir, self.image_mode,
                          self.image_dir, self.image_naming, original=src.name)

    def new_window(self):
        """再开一个窗口；由 app 上的工厂决定新窗口是否需要恢复会话。"""
        factory = getattr(QApplication.instance(), "new_window", None)
        if factory:
            factory()
            return
        window = NibmarkWindow(restore_session=False)
        window.show()

    # ------------------------------------------------------------ 主题目录
    def _open_folder_in_system(self, folder, title):
        try:
            if sys.platform.startswith("win"):
                os.startfile(str(folder))
            elif sys.platform == "darwin":
                subprocess.Popen(["open", str(folder)])
            else:
                subprocess.Popen(["xdg-open", str(folder)])
        except Exception as e:
            QMessageBox.information(self, title, f"{folder}\n\n{e}")

    def open_theme_folder(self):
        THEME_DIR.mkdir(parents=True, exist_ok=True)
        self._open_folder_in_system(THEME_DIR, "主题目录")

    def open_log_folder(self):
        self._open_folder_in_system(log_dir(), "日志目录")

    def refresh_themes(self):
        before = set(self.custom_themes)
        self.reload_theme_files()
        after = set(self.custom_themes)
        self.rebuild_theme_combo()
        if self.theme_name not in self.all_themes():
            self.theme_name = "default"
            self.rebuild_theme_combo()
        self.apply_theme()
        self.render_now(force=True)
        added = after - before
        msg = f"新增 {len(added)} 个自定义主题" if added else "主题列表已刷新"
        self.statusBar().showMessage(msg + f"（共 {len(after)} 个自定义）", 3000)

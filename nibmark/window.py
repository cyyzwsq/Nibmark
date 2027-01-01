# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
"""主窗口：三栏布局、菜单栏、文件树、查找替换、主题与偏好。"""
import json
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
    QFile,
    QFileSystemWatcher,
    QPoint,
    QSettings,
    Qt,
    QTimer,
    QUrl,
)
from PyQt6.QtGui import (
    QAction,
    QActionGroup,
    QColor,
    QDesktopServices,
    QFileSystemModel,
    QFont,
    QIcon,
    QImage,
    QKeySequence,
    QPalette,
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
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMenu,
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
    BUILTIN_THEME_DIR,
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
from .files import (
    add_recent,
    create_doc_file,
    create_folder,
    doc_paths_from_drop,
    live_paths,
    normalize_doc_name,
    path_is_within,
    read_text_file,
    remove_path_prefix,
    rename_entry,
    replace_path_prefix,
    resolve_new_folder_parent,
    validate_folder_name,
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
from .pdf_dialog import PAPERS as PDF_PAPERS
from .preview_ops import PreviewMixin
from .preview_page import PreviewPage
from .recovery import (
    clear_draft,
    clear_draft_slot,
    clear_draft_slots,
    draft_cursor,
    draft_dir,
    draft_scroll,
    draft_summary,
    list_draft_slots,
    load_draft,
    load_draft_slot,
    save_draft_slot,
    should_offer_recovery,
)
from .render import (
    HAS_PYGMENTS,
    heading_lines,
    resolve_assets,
)
from .sample import SAMPLE_DOC
from .search_panel import SearchPanel, TreeFilter
from .session import (
    ScopedStore,
    SessionState,
    choose_startup,
    is_first_run,
    mark_started,
    read_session,
    write_session,
)
from .settings_dialog import SettingsDialog
from .shortcuts import load as load_shortcuts
from .themes import THEME_ORDER, THEMES, absolutize_css_urls, blended, build_qss, is_dark_color
from .treeinfo import normalize_needle, relative_crumb
from .typography import check_typography
from .typography_dialog import TypographyDialog
from .workspace import load_workspace, save_workspace

# 窗口几何 / 分栏 / 面板显隐（QSettings 键）
KEY_UI_GEOMETRY = "ui/geometry"
KEY_UI_SPLITTER = "ui/splitter"
KEY_UI_SIDEBAR = "ui/sidebar"
KEY_UI_PREVIEW = "ui/preview"
KEY_RECENT_FILES = "files/recent"
MAX_RECENT = 10
KEY_RECENT_FOLDERS = "files/recent_folders"
MAX_RECENT_FOLDERS = 6
KEY_RECENT_WORKSPACES = "files/recent_workspaces"
MAX_RECENT_WORKSPACES = 10



def _make_settings() -> QSettings:
    return QSettings(SETTINGS_ORG, SETTINGS_APP)


def _to_int(value, default=0):
    try:
        return max(0, int(value))
    except (TypeError, ValueError):
        return default


class NibmarkWindow(FormatMixin, ExportMixin, PreviewMixin, QMainWindow):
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

    # ------------------------------------------------------------ 主题
    def _theme_source_dirs(self):
        """内置主题目录 + 用户主题目录（去重，用户目录后读可覆盖同名自定义主题）。"""
        dirs = []
        for d in (BUILTIN_THEME_DIR, THEME_DIR):
            try:
                if d.exists() and all(d.resolve() != x.resolve() for x in dirs):
                    dirs.append(d)
            except OSError:
                continue
        return dirs

    def reload_theme_files(self):
        """扫描内置与用户 themes/*.css、themes/highlight/*.css（不重启即可生效）。"""
        self.custom_themes = {}
        self.custom_origin = {}
        self.highlight_css = {}
        dirs = self._theme_source_dirs()

        for d in dirs:
            try:
                bundled = d.resolve() == BUILTIN_THEME_DIR.resolve()
            except OSError:
                bundled = False
            for f in sorted(d.glob("*.css")):
                try:
                    css_text = f.read_text(encoding="utf-8", errors="replace")
                except OSError:
                    continue
                css_text = absolutize_css_urls(css_text, f.parent)
                # 不抢占内置主题 key；撞名时加 custom: 前缀单独作为一项
                key = f.stem if f.stem not in THEMES else "custom:" + f.stem
                self.custom_themes[key] = self._make_custom_theme(f.stem, css_text)
                # 随包自带的 CSS 与用户后加的 CSS 分开，选主题时不再混成一堆「自定义」
                self.custom_origin[key] = "bundled" if bundled else "user"

        for d in dirs:
            hl_dir = d / "highlight"
            if hl_dir.exists():
                for f in sorted(hl_dir.glob("*.css")):
                    try:
                        text = f.read_text(encoding="utf-8", errors="replace")
                    except OSError:
                        continue
                    self.highlight_css[f.stem] = absolutize_css_urls(text, hl_dir)

    @staticmethod
    def _make_custom_theme(name: str, css_text: str) -> dict:
        # 支持 #hex 与 rgb(...)；body 取不到时回落 :root 里的 --bg / --bg-color 变量
        color = r"(#[0-9a-fA-F]{3,8}\b|rgba?\(\s*\d+\s*,\s*\d+\s*,\s*\d+[^)]*\))"

        def match_color(pattern):
            m = re.search(pattern, css_text, re.S | re.I)
            return m.group(1).strip() if m else ""

        bg = (match_color(r"body\s*\{[^}]*?background(?:-color)?\s*:\s*" + color)
              or match_color(r"--bg(?:-color)?\s*:\s*" + color)
              or "#ffffff")
        fg = (match_color(r"body\s*\{[^}]*?(?<!-)color\s*:\s*" + color)
              or match_color(r"--fg\s*:\s*" + color)
              or match_color(r"--text-color\s*:\s*" + color)
              or "#222222")
        accent = (match_color(r"--accent\s*:\s*" + color)
                  or match_color(r"(?<!-)a\s*\{[^}]*?color\s*:\s*" + color)
                  or "#3b82f6")
        dark = is_dark_color(bg)
        return {
            "label": name, "dark": dark, "pyg": "monokai" if dark else "default",
            "bg": bg, "panel": blended(bg, fg, 0.04), "toolbar": blended(bg, fg, 0.07),
            "fg": fg, "sub": blended(bg, fg, 0.55), "line": blended(bg, fg, 0.16),
            "accent": accent, "hover": blended(bg, fg, 0.10),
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

    def theme_groups(self):
        """按来源分组：内置、随包 CSS、用户自己加的 CSS。"""
        bundled, user = [], []
        for key in sorted(self.custom_themes):
            (bundled if self.custom_origin.get(key) == "bundled" else user).append(key)
        groups = [("内置主题", list(THEME_ORDER)),
                  ("随包样式", bundled),
                  ("我的主题", user)]
        return [group for group in groups if group[1]]

    def _theme_label(self, key):
        theme = THEMES.get(key) or self.custom_themes.get(key, {})
        return theme.get("label", key)

    def theme_group_title(self, key):
        if key in THEMES:
            return "内置主题"
        return "随包样式" if self.custom_origin.get(key) == "bundled" else "我的主题"

    def rebuild_theme_combo(self):
        self.theme_combo.blockSignals(True)
        self.theme_combo.clear()
        for i, (title, keys) in enumerate(self.theme_groups()):
            if i:
                self.theme_combo.insertSeparator(self.theme_combo.count())
            self.theme_combo.addItem(f"— {title} —", None)
            header = self.theme_combo.model().item(self.theme_combo.count() - 1)
            if header is not None:            # 分组标题只是标签，点不到
                header.setEnabled(False)
            for key in keys:
                self.theme_combo.addItem(self._theme_label(key), key)
        idx = self.theme_combo.findData(self.theme_name)
        self.theme_combo.setCurrentIndex(max(idx, 0))
        self.theme_combo.blockSignals(False)
        if getattr(self, "theme_menu", None) is not None:
            self._rebuild_theme_menu()

    def _rebuild_theme_menu(self):
        self.theme_menu.clear()
        for title, keys in self.theme_groups():
            sub = self.theme_menu.addMenu(title)
            group = QActionGroup(self)
            group.setExclusive(True)
            for key in keys:
                act = QAction(
                    ("● " if key == self.theme_name else "    ") + self._theme_label(key), self)
                act.setCheckable(True)
                act.setChecked(key == self.theme_name)
                act.triggered.connect(lambda _=False, k=key: self.set_theme(k))
                group.addAction(act)
                sub.addAction(act)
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
        self.settings.setValue(KEY_THEME, key)
        self.settings.sync()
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

    @staticmethod
    def _apply_app_palette(theme):
        """QSS 管不到的原生细节（勾选框的对勾、下拉箭头、数值框按钮）也跟着主题走。"""
        app = QApplication.instance()
        if app is None:
            return
        palette = QPalette()
        role = QPalette.ColorRole
        for key, name in (
            (role.Window, "bg"), (role.WindowText, "fg"),
            (role.Base, "bg"), (role.AlternateBase, "panel"),
            (role.Text, "fg"), (role.Button, "panel"),
            (role.ButtonText, "fg"), (role.Highlight, "accent"),
            (role.HighlightedText, "bg"), (role.BrightText, "accent"),
            (role.ToolTipBase, "panel"), (role.ToolTipText, "fg"),
            (role.Link, "accent"), (role.Mid, "line"),
            (role.Dark, "line"), (role.PlaceholderText, "sub"),
        ):
            palette.setColor(key, QColor(theme[name]))
        for key in (role.WindowText, role.Text, role.ButtonText, role.PlaceholderText):
            palette.setColor(QPalette.ColorGroup.Disabled, key, QColor(theme["sub"]))
        app.setPalette(palette)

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
        theme = self.current_theme()
        self.setStyleSheet(build_qss(theme))
        self._apply_app_palette(theme)
        highlighter = getattr(self, "highlighter", None)
        if highlighter is not None:
            highlighter.set_theme(theme)
        editor = getattr(self, "editor", None)
        if editor is not None:
            editor.apply_gutter_theme(theme)
            self._band_color = editor.line_band_color()
            self._refresh_extra_selections()

    def _outline_block_map(self, toc):
        """按标题顺序给出每个标题的源码块号；口径对不上时全给 None（宁可不跳）。"""
        heads = heading_lines(self.current_text())
        if len(heads) != len(toc):
            return [None] * len(toc)
        return [line - 1 for _, _, line in heads]

    def _refresh_outline(self, toc):
        # 标题没变就只更新行号：避免每敲一个字都重建列表、丢掉选中与滚动位置
        if toc and self._outline_toc == list(toc):
            self._remap_outline_rows(toc)
            self._sync_outline_selection()
            return
        self._outline_toc = list(toc) if toc else None
        self.outline.clear()
        self._outline_rows = []
        if not toc:
            item = QListWidgetItem("还没有标题")
            item.setFlags(Qt.ItemFlag.NoItemFlags)
            self.outline.addItem(item)
            return
        blocks = self._outline_block_map(toc)
        for idx, (level, title, anchor) in enumerate(toc):
            label = title or "（空标题）"
            item = QListWidgetItem("    " * (level - 1) + label)
            block_no = blocks[idx]
            item.setData(Qt.ItemDataRole.UserRole, (anchor, block_no))
            item.setToolTip(title or "这一行只有井号，补个标题更好找")
            f = QFont()
            f.setBold(level == 1)
            f.setPointSize(10 if level <= 2 else 9)
            item.setFont(f)
            self.outline.addItem(item)
            if block_no is not None:
                self._outline_rows.append((item, block_no))
        self._sync_outline_selection()

    def _remap_outline_rows(self, toc):
        """标题集合不变，但上下增删行会移动块号，这里把映射重算一遍。"""
        blocks = self._outline_block_map(toc)
        rows = []
        for idx, item in enumerate(self._outline_items()):
            anchor = item.data(Qt.ItemDataRole.UserRole)
            anchor = anchor[0] if isinstance(anchor, tuple) else anchor
            block_no = blocks[idx] if idx < len(blocks) else None
            item.setData(Qt.ItemDataRole.UserRole, (anchor, block_no))
            if block_no is not None:
                rows.append((item, block_no))
        self._outline_rows = rows

    def _outline_items(self):
        out = []
        for i in range(self.outline.count()):
            item = self.outline.item(i)
            if item.data(Qt.ItemDataRole.UserRole) is not None:
                out.append(item)
        return out

    def _outline_active_row(self, block):
        """当前章节：源码行号不超过 block 的最后一个标题。"""
        active = None
        for item, block_no in getattr(self, "_outline_rows", []):
            if block_no <= block:
                active = item
            else:
                break
        return active

    def _sync_outline_selection(self, from_viewport=False):
        """让大纲高亮当前章节；from_viewport 时跟随滚动。

        光标仍在视野内时以光标为准（正在写作），滚离视野后以视口顶部为准。
        """
        if not getattr(self, "_outline_rows", None):
            return
        block = self.editor.textCursor().blockNumber()
        if from_viewport:
            vp = self.editor.viewport()
            top = self.editor.cursorForPosition(QPoint(4, 4)).blockNumber()
            bottom = self.editor.cursorForPosition(
                QPoint(4, max(4, vp.height() - 4))).blockNumber()
            if not (top <= block <= bottom):
                block = top
        active = self._outline_active_row(block)
        if active is self.outline.currentItem():
            return
        self.outline.blockSignals(True)
        try:
            if active is None:
                self.outline.setCurrentRow(-1)
            else:
                self.outline.setCurrentItem(active)
                self.outline.scrollToItem(active)
        finally:
            self.outline.blockSignals(False)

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

    def _on_outline_row_changed(self, row):
        """键盘 / 点击改变选中行时跳转；程序内同步高亮已用 blockSignals 屏蔽。"""
        item = self.outline.item(row) if row >= 0 else None
        if item is None or item.data(Qt.ItemDataRole.UserRole) is None:
            return
        self._jump_to_outline(item, focus_editor=False)

    def on_outline_click(self, item):
        self._jump_to_outline(item, focus_editor=True)

    def _jump_to_outline(self, item, focus_editor):
        data = item.data(Qt.ItemDataRole.UserRole)
        anchor, block_no = data if isinstance(data, tuple) else (data, None)
        # 跳转期间同时压住两边的滚动同步，避免预览被比例滚动覆盖掉锚点位置
        self._sync_guard = time.monotonic()
        if block_no is not None:
            block = self.editor.document().findBlockByNumber(block_no)
            if block.isValid():
                # 只放光标、不选中整行：避免顺手打字把标题覆盖掉
                cur = QTextCursor(self.editor.document())
                cur.setPosition(block.position())
                self.editor.setTextCursor(cur)
                self.editor.centerCursor()
                if focus_editor:
                    self.editor.setFocus()
                self._sync_outline_selection()
        if anchor and getattr(self, "_page_ready", False):
            self.preview.page().runJavaScript(
                "var el=document.getElementById(%s);"
                "if(el){el.scrollIntoView({behavior:'smooth',block:'start'});}"
                % json.dumps(str(anchor)))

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
            self._set_dirty(False)
            return True
        return self.save_file()

    def closeEvent(self, event):
        self._save_current_tab_state()
        for index in range(self.doc_tabs.count()):
            tab_id = self.doc_tabs.tabData(index)
            state = self._tab_states.get(tab_id)
            if state and state["dirty"]:
                self._activate_tab(tab_id)
                if not self._confirm_discard():
                    event.ignore()
                    return
        clear_draft()          # 走到这里说明内容已保存或用户确认丢弃
        clear_draft_slots(self._draft_folder)
        self._save_session()
        self._save_view_state()
        event.accept()

    def _save_view_state(self):
        try:
            self.session_store.setValue(KEY_UI_GEOMETRY, self.saveGeometry())
            self.session_store.setValue(KEY_UI_SPLITTER, self.splitter.saveState())
            if getattr(self, "focus_mode", False):
                # 专注模式是临时状态，别把"隐藏"写成用户的布局偏好
                sidebar, preview = self._focus_prev or (True, True)
            else:
                sidebar, preview = self.sidebar.isVisible(), self.preview.isVisible()
            self.session_store.setValue(KEY_UI_SIDEBAR, sidebar)
            self.session_store.setValue(KEY_UI_PREVIEW, preview)
            self.session_store.setValue(KEY_TOOLBAR, self.format_bar_visible)
            self.settings.setValue(KEY_THEME, self.theme_name)
            self.session_store.sync()
        except Exception:
            pass

    def _restore_view_state(self):
        """上次的窗口大小、分栏比例、面板显隐。取不到就用默认值。"""
        def as_bool(key, default=True):
            raw = self.session_store.value(key, default)
            if isinstance(raw, bool):
                return raw
            return str(raw).strip().lower() not in ("false", "0", "no", "off", "")

        try:
            geo = self.session_store.value(KEY_UI_GEOMETRY)
            if geo is not None:
                self.restoreGeometry(geo)
            state = self.session_store.value(KEY_UI_SPLITTER)
            if state is not None:
                self.splitter.restoreState(state)
            self.sidebar.setVisible(as_bool(KEY_UI_SIDEBAR))
            self.preview.setVisible(as_bool(KEY_UI_PREVIEW))
            toolbar = as_bool(KEY_TOOLBAR, self.format_bar_visible)
            self.format_bar_visible = toolbar
            self.format_bar.setVisible(toolbar)
            act = getattr(self, "act_toolbar", None)
            if act is not None:
                act.blockSignals(True)
                act.setChecked(toolbar)
                act.blockSignals(False)
        except Exception:
            pass

    # ------------------------------------------------------------ 会话与草稿
    def _start_session(self):
        """恢复上次打开的文件 / 文件夹；首次运行才把示例文档当欢迎页。"""
        session = read_session(self.session_store)
        first_run = is_first_run(self.session_store)
        kind, target = choose_startup(session)
        if session.workspace_file and Path(session.workspace_file).is_file():
            self._open_workspace(session.workspace_file)
        restored = False
        if kind == "file":
            restored = self.load_path(target, quiet=True)
        for item in session.tabs:
            path = item.get("path") if isinstance(item, dict) else item
            if path and Path(path).is_file():
                if self.load_path(path, quiet=True):
                    restored = True
                    if isinstance(item, dict):
                        for _tab_id, state in self._tab_states.items():
                            if state["file"] == str(Path(path).resolve()):
                                state["cursor"] = _to_int(item.get("cursor"))
                                state["scroll"] = _to_int(item.get("scroll"))
                                break
        if session.active and Path(session.active).is_file():
            if self.load_path(session.active, quiet=True):
                restored = True
        if session.folder and Path(session.folder).is_dir():
            self.load_folder(session.folder, reveal=False)
        for folder in session.workspace:
            if folder and Path(folder).is_dir():
                self.load_folder(folder, reveal=False)
        if session.folder and Path(session.folder).is_dir():
            self._switch_folder_root(session.folder)
        if restored and (not session.active or self.current_file == session.active):
            self._restore_cursor(session.cursor, session.scroll)
        elif first_run and self._restore_recent():
            pass
        elif first_run:
            self.editor.setPlainText(SAMPLE_DOC)
        else:
            self.editor.clear()
        if self.doc_tabs.count() == 0:
            self._create_tab(None, self.editor.toPlainText(), False)
        mark_started(self.session_store)
        self._save_session()
        if getattr(self, "folder_root", None) is None and not self.current_file:
            # 没有任何文件时，侧栏先落在「开始」页，而不是空大纲
            self.show_side_page(0)

    def _restore_recent(self):
        """从 1.0.0 升上来时没有会话记录，用最近打开的最后一个文件接上。"""
        for path in self.recent_files:
            if Path(path).is_file() and self.load_path(path, quiet=True):
                return True
        return False

    def _save_session(self):
        try:
            self._save_current_tab_state()
            tabs = []
            for index in range(self.doc_tabs.count()):
                tab_id = self.doc_tabs.tabData(index)
                state = self._tab_states.get(tab_id)
                if state and state["file"]:
                    tabs.append({
                        "path": state["file"],
                        "cursor": state["cursor"],
                        "scroll": state["scroll"],
                    })
            write_session(self.session_store, SessionState(
                file=self.current_file,
                folder=str(self.folder_root) if self.folder_root else None,
                cursor=self.editor.textCursor().position(),
                scroll=self.editor.verticalScrollBar().value(),
                tabs=tabs,
                active=self.current_file,
                workspace=[str(p) for p in self.folder_roots],
                workspace_file=self.workspace_file))
        except Exception:
            pass

    def _restore_cursor(self, position, scroll):
        doc = self.editor.document()
        limit = max(0, doc.characterCount() - 1)
        try:
            pos = int(position or 0)
        except (TypeError, ValueError):
            pos = 0
        cur = self.editor.textCursor()
        cur.setPosition(max(0, min(pos, limit)))
        self.editor.setTextCursor(cur)
        try:
            if scroll:
                self.editor.verticalScrollBar().setValue(int(scroll))
        except (TypeError, ValueError):
            pass
        self._update_cursor_status()

    def _snapshot_draft(self):
        """把未保存内容写成草稿；干净文档不动草稿，避免打断恢复提示。"""
        if getattr(self, "_recovering", False):
            return
        self._save_current_tab_state()
        for tab_id, state in self._tab_states.items():
            slot = f"tab-{tab_id}"
            if not state["dirty"] or not state["text"].strip():
                clear_draft_slot(slot, self._draft_folder)
                continue
            try:
                save_draft_slot(
                    slot, state["text"], state["file"], state["cursor"],
                    state["scroll"], self._draft_folder)
            except Exception:
                pass

    def _maybe_recover_draft(self):
        """启动时提示恢复上次未保存的内容。"""
        if getattr(self, "_skip_draft_prompt", False):
            return
        slots = list_draft_slots(self._draft_folder)
        loaded = None
        slot = None
        if slots:
            slot = slots[0]
            loaded = load_draft_slot(slot, self._draft_folder)
        else:
            loaded = load_draft()
        if not loaded:
            if slot:
                clear_draft_slot(slot, self._draft_folder)
                self._maybe_recover_draft()
            return
        text, meta = loaded
        path = str(meta.get("path") or "")
        disk_text = None
        if path and Path(path).is_file():
            try:
                disk_text = read_text_file(path)
            except Exception:
                disk_text = None
        if not should_offer_recovery(text, disk_text):
            clear_draft()
            if slot:
                clear_draft_slot(slot, self._draft_folder)
                self._maybe_recover_draft()
            return

        name, when = draft_summary(meta)
        self._recovering = True
        try:
            box = QMessageBox(self)
            box.setIcon(QMessageBox.Icon.Question)
            box.setWindowTitle("恢复未保存的内容")
            box.setText(f"上次退出前，「{name}」有未保存的内容（{when}）。")
            box.setInformativeText("恢复后可以直接继续编辑；选择丢弃会删除这份草稿。")
            restore_btn = box.addButton("恢复", QMessageBox.ButtonRole.AcceptRole)
            discard_btn = box.addButton("丢弃", QMessageBox.ButtonRole.DestructiveRole)
            box.setDefaultButton(restore_btn)
            box.exec()
            clicked = box.clickedButton()
            if clicked is restore_btn:
                self._apply_draft(text, meta)
                clear_draft()
                if slot:
                    clear_draft_slot(slot, self._draft_folder)
            elif clicked is discard_btn:
                clear_draft()
                if slot:
                    clear_draft_slot(slot, self._draft_folder)
            # 其他情况（Esc / 直接关闭对话框）不动草稿，下次启动再问
        finally:
            self._recovering = False
        if slot and clicked in (restore_btn, discard_btn):
            self._maybe_recover_draft()

    def _apply_draft(self, text, meta):
        path = str((meta or {}).get("path") or "")
        if path and Path(path).is_file():
            self.load_path(path, quiet=True)
        else:
            self._save_current_tab_state()
            self._create_tab(None, text, True)
            self.current_file = None
            self._dirty = True
            self._disk_mtime = None
            self.editor.setPlainText(text)
            self._set_dirty(True)
            self._update_title()
            self._save_current_tab_state()
            self.render_now(force=True)
            return
        self.editor.setPlainText(text)
        self._set_dirty(True)
        self._update_title()
        self._record_disk_state()
        self._watch_current_file()
        self._restore_cursor(draft_cursor(meta), draft_scroll(meta))
        if self.current_file:
            self.reveal_in_tree(self.current_file)
        self.render_now(force=True)
        self.statusBar().showMessage("已恢复未保存的内容", 3000)

    # ------------------------------------------------------------ 标签页
    def _create_tab(self, path, text, dirty=False, cursor=0, scroll=0,
                    disk_mtime=None):
        self._tab_seq += 1
        tab_id = self._tab_seq
        name = Path(path).name if path else "未命名.md"
        index = self.doc_tabs.addTab(("● " if dirty else "") + name)
        self.doc_tabs.setTabData(index, tab_id)
        self.doc_tabs.setTabToolTip(index, path or "未命名文档")
        self._tab_states[tab_id] = {
            "file": str(Path(path).resolve()) if path else None,
            "text": text or "",
            "dirty": bool(dirty),
            "cursor": int(cursor or 0),
            "scroll": int(scroll or 0),
            "disk_mtime": disk_mtime,
        }
        self.doc_tabs.setCurrentIndex(index)
        return tab_id

    def _save_current_tab_state(self):
        if self._tab_id is None:
            return
        state = self._tab_states.get(self._tab_id)
        if state is None:
            return
        state.update({
            "file": self.current_file,
            "text": self.editor.toPlainText(),
            "dirty": bool(self._dirty),
            "cursor": self.editor.textCursor().position(),
            "scroll": self.editor.verticalScrollBar().value(),
            "disk_mtime": self._disk_mtime,
        })

    def _activate_tab(self, tab_id):
        if tab_id == self._tab_id:
            return
        self._save_current_tab_state()
        state = self._tab_states.get(tab_id)
        if state is None:
            return
        self._tab_switching = True
        self._loading_tab = True
        self._tab_id = tab_id
        self.current_file = state["file"]
        self._dirty = state["dirty"]
        self._disk_mtime = state["disk_mtime"]
        self.editor.setPlainText(state["text"])
        self._loading_tab = False
        self._tab_switching = False
        self._restore_cursor(state["cursor"], state["scroll"])
        self._update_title()
        self._watch_current_file()
        self.render_now(force=True)
        self._save_session()

    def _on_tab_changed(self, index):
        if self._tab_switching or index < 0:
            return
        tab_id = self.doc_tabs.tabData(index)
        self._activate_tab(tab_id)

    def _close_tab(self, index):
        self._save_current_tab_state()
        tab_id = self.doc_tabs.tabData(index)
        state = self._tab_states.get(tab_id)
        if state and state["dirty"]:
            self._activate_tab(tab_id)
            if not self._confirm_discard():
                return
        self._save_current_tab_state()
        if tab_id == self._tab_id:
            self._tab_id = None
        self._tab_states.pop(tab_id, None)
        self.doc_tabs.removeTab(index)
        if self.doc_tabs.count() == 0:
            self._create_tab(None, "", False)
        else:
            next_index = min(index, self.doc_tabs.count() - 1)
            self.doc_tabs.setCurrentIndex(next_index)
            self._activate_tab(self.doc_tabs.tabData(next_index))

    def open_startup_target(self, path):
        """命令行 / 文件关联传进来的路径优先于会话恢复。"""
        self._skip_draft_prompt = True
        target = Path(path)
        if target.is_file():
            return self.load_path(str(target))
        if target.is_dir():
            self.load_folder(str(target))
        return False

    # ------------------------------------------------------------ 最近打开与外部修改
    def _load_recent_files(self):
        raw = self.settings.value(KEY_RECENT_FILES, [])
        if isinstance(raw, str):
            raw = [raw] if raw else []
        elif not isinstance(raw, (list, tuple)):
            raw = []
        return [str(x) for x in raw if x][:MAX_RECENT]

    def _load_recent_folders(self):
        raw = self.settings.value(KEY_RECENT_FOLDERS, [])
        if isinstance(raw, str):
            raw = [raw] if raw else []
        elif not isinstance(raw, (list, tuple)):
            raw = []
        return [str(x) for x in raw if x][:MAX_RECENT_FOLDERS]

    def _load_recent_workspaces(self):
        raw = self.settings.value(KEY_RECENT_WORKSPACES, [])
        if isinstance(raw, str):
            raw = [raw] if raw else []
        elif not isinstance(raw, (list, tuple)):
            raw = []
        return [str(x) for x in raw if x][:MAX_RECENT_WORKSPACES]

    def _remember_recent(self, path):
        self.recent_files = add_recent(self.recent_files, path, MAX_RECENT)
        self.settings.setValue(KEY_RECENT_FILES, self.recent_files)
        self._rebuild_recent_menu()
        self._refresh_welcome()

    def _remember_recent_folder(self, path):
        self.recent_folders = add_recent(self.recent_folders, path, MAX_RECENT_FOLDERS)
        self.settings.setValue(KEY_RECENT_FOLDERS, self.recent_folders)
        self._refresh_welcome()

    def _remember_recent_workspace(self, path):
        self.recent_workspaces = add_recent(
            self.recent_workspaces, path, MAX_RECENT_WORKSPACES)
        self.settings.setValue(KEY_RECENT_WORKSPACES, self.recent_workspaces)
        self.settings.sync()

    def _refresh_welcome(self):
        """把最近文件 / 文件夹填进「开始」页，只显示磁盘上还在的。"""
        if not hasattr(self, "welcome"):
            return
        self._fill_welcome_list(
            self.welcome_files, self.welcome_files_label,
            live_paths(getattr(self, "recent_files", []))[:5])
        self._fill_welcome_list(
            self.welcome_folders, self.welcome_folders_label,
            live_paths(getattr(self, "recent_folders", []), check_dir=True)[:5])
        self._fill_welcome_list(
            self.welcome_workspaces, self.welcome_workspaces_label,
            live_paths(getattr(self, "recent_workspaces", []))[:5])

    def _fill_welcome_list(self, widget, label, paths):
        widget.clear()
        for p in paths:
            name = Path(p).name or p
            item = QListWidgetItem(name)
            item.setToolTip(p)
            item.setData(Qt.ItemDataRole.UserRole, p)
            widget.addItem(item)
        if paths:
            height = sum(widget.sizeHintForRow(i) for i in range(widget.count())) + 4
            widget.setFixedHeight(height)
            widget.setVisible(True)
        else:
            widget.setFixedHeight(0)
            widget.setVisible(False)
        label.setVisible(bool(paths))

    def _on_welcome_file(self, item):
        path = item.data(Qt.ItemDataRole.UserRole)
        if path:
            self.open_recent_file(path)

    def _on_welcome_folder(self, item):
        path = item.data(Qt.ItemDataRole.UserRole)
        if path:
            self.load_folder(path)

    def _on_welcome_workspace(self, item):
        path = item.data(Qt.ItemDataRole.UserRole)
        if path:
            self._open_workspace(path)

    def _rebuild_recent_menu(self):
        if not hasattr(self, "recent_menu"):
            return
        self.recent_menu.clear()
        if not self.recent_files:
            empty = self.recent_menu.addAction("（暂无记录）")
            empty.setEnabled(False)
            return
        for p in self.recent_files:
            label = p if len(p) <= 72 else "…" + p[-71:]
            act = self.recent_menu.addAction(label)
            act.setToolTip(p)
            act.triggered.connect(lambda _=False, path=p: self.open_recent_file(path))
        self.recent_menu.addSeparator()
        self.recent_menu.addAction("清空列表", self._clear_recent_files)

    def _clear_recent_files(self):
        self.recent_files = []
        self.settings.remove(KEY_RECENT_FILES)
        self.settings.sync()
        self._rebuild_recent_menu()

    def open_recent_file(self, path):
        if not Path(path).is_file():
            QMessageBox.information(self, "文件不存在",
                                    f"找不到文件（可能已移动或删除）：\n{path}")
            self.recent_files = [p for p in self.recent_files if p != path]
            self.settings.setValue(KEY_RECENT_FILES, self.recent_files)
            self.settings.sync()
            self._rebuild_recent_menu()
            return
        self.load_path(path)

    def _record_disk_state(self):
        try:
            self._disk_mtime = (Path(self.current_file).stat().st_mtime_ns
                                if self.current_file else None)
        except OSError:
            self._disk_mtime = None

    def _watch_current_file(self):
        # 监听父目录而不是文件本身：不占文件句柄，原子替换文件后目录监听依然有效
        dirs = self._fs_watcher.directories()
        if dirs:
            self._fs_watcher.removePaths(dirs)
        self._watch_timer.stop()
        if self.current_file:
            parent = str(Path(self.current_file).resolve().parent)
            if Path(parent).is_dir():
                self._fs_watcher.addPath(parent)

    def _on_dir_changed_signal(self, _dir):
        # 目录里任何文件变动都会触发，防抖后由 mtime 比对过滤无关变化
        if not self._watch_timer.isActive():
            self._watch_timer.start()

    def _check_external_change(self):
        if not self.current_file:
            return
        p = Path(self.current_file)
        parent = str(p.resolve().parent)
        if Path(parent).is_dir() and parent not in self._fs_watcher.directories():
            self._fs_watcher.addPath(parent)
        if not p.is_file():
            return
        try:
            mtime = p.stat().st_mtime_ns
        except OSError:
            return
        if self._disk_mtime is not None and mtime == self._disk_mtime:
            return

        if not self._dirty:
            # 本地没改动：像 VS Code 一样直接静默同步外部更新
            self._reload_from_disk()
            return

        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Warning)
        box.setWindowTitle("文件已被外部修改")
        box.setText(f"{p.name} 已被其他程序修改，而这里有未保存的更改。")
        box.setInformativeText(
            "「重新加载磁盘版本」会丢弃未保存修改；「保留当前修改」则继续编辑当前内容。")
        reload_btn = box.addButton("重新加载磁盘版本", QMessageBox.ButtonRole.DestructiveRole)
        keep_btn = box.addButton("保留当前修改", QMessageBox.ButtonRole.AcceptRole)
        box.setDefaultButton(keep_btn)
        box.exec()
        if box.clickedButton() is reload_btn:
            self._reload_from_disk()
        # 选保留时故意不更新 _disk_mtime：之后按 Ctrl+S 仍会提示「覆盖外部更改」

    def _reload_from_disk(self):
        if not self.current_file:
            return
        try:
            content = read_text_file(self.current_file)
        except Exception as e:
            QMessageBox.critical(self, "重新加载失败", str(e))
            return
        self.editor.setPlainText(content)
        self._set_dirty(False)
        self._update_title()
        self._record_disk_state()
        self._watch_current_file()
        clear_draft()
        if self._tab_id is not None:
            clear_draft_slot(f"tab-{self._tab_id}", self._draft_folder)
        self.render_now()
        self.statusBar().showMessage("已同步磁盘上的外部修改", 3000)

    def _confirm_overwrite_external(self, path):
        """保存前最后防线：磁盘文件相对上次读/写又被外部改过，先问用户。"""
        try:
            disk_mtime = Path(path).stat().st_mtime_ns
        except OSError:
            return True
        if self._disk_mtime is None or disk_mtime == self._disk_mtime:
            return True
        reply = QMessageBox.question(
            self, "磁盘文件已被外部修改",
            f"{Path(path).name} 在磁盘上已被其他程序修改。\n"
            "覆盖保存会丢失那些外部更改，确定仍要保存吗？",
            QMessageBox.StandardButton.Save | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Cancel,
        )
        return reply == QMessageBox.StandardButton.Save

    def new_file(self):
        self._save_current_tab_state()
        self._create_tab(None, "", False)
        self.current_file = None
        self._dirty = False
        self._disk_mtime = None
        self.editor.clear()
        self._update_title()
        self._save_session()
        self.render_now(force=True)

    def _doc_drop_paths(self, mime):
        """只有拖入项全部是本地文档时返回路径，否则返回空列表。"""
        if mime is None or not mime.hasUrls():
            return []
        return doc_paths_from_drop([u.toLocalFile() for u in mime.urls()])

    def _open_dropped_docs(self, paths):
        if not paths:
            return
        opened = self.load_path(str(paths[0]))
        if opened and len(paths) > 1:
            self.statusBar().showMessage(
                f"已打开 {paths[0].name}；一次只能打开一个文件，其余 {len(paths) - 1} 个未处理",
                4000)

    def dragEnterEvent(self, event):                # noqa: N802
        if self._doc_drop_paths(event.mimeData()):
            event.acceptProposedAction()
            return
        super().dragEnterEvent(event)

    def dropEvent(self, event):                     # noqa: N802
        paths = self._doc_drop_paths(event.mimeData())
        if paths:
            event.acceptProposedAction()
            self._open_dropped_docs(paths)
            return
        super().dropEvent(event)

    def load_path(self, path, quiet=False):
        target = str(Path(path).resolve())
        for tab_id, state in self._tab_states.items():
            if state["file"] == target:
                self._activate_tab(tab_id)
                return True
        finder = getattr(QApplication.instance(), "find_window_for_file", None)
        if finder:
            owner = finder(target, self)
            if owner is not None:
                owner.show()
                owner.raise_()
                owner.activateWindow()
                self.statusBar().showMessage("该文件已在另一个窗口中打开", 3000)
                return False
        try:
            content = read_text_file(path)
        except Exception as e:
            if quiet:
                self.statusBar().showMessage(f"无法恢复上次的文件：{e}", 5000)
            else:
                QMessageBox.critical(self, "打开失败", f"无法读取文件（编码或权限问题）：\n{e}")
            return False
        self._save_current_tab_state()
        self._create_tab(target, content, False)
        self.current_file = target
        self._dirty = False
        self._disk_mtime = None
        self._loading_tab = True
        self.editor.setPlainText(content)
        self._loading_tab = False
        self._set_dirty(False)
        self._update_title()
        self._record_disk_state()
        self._watch_current_file()
        self._save_current_tab_state()
        self._remember_recent(self.current_file)
        if not quiet:
            clear_draft()
            if self._tab_id is not None:
                clear_draft_slot(f"tab-{self._tab_id}", self._draft_folder)
            self._save_session()
        self.reveal_in_tree(self.current_file)
        self.render_now(force=True)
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

    def new_window(self):
        factory = getattr(QApplication.instance(), "new_window", None)
        if factory:
            factory()
            return
        window = NibmarkWindow(restore_session=False)
        window.show()

    def load_folder(self, folder, reveal=True):
        root = Path(folder)
        if not root.is_dir():
            return
        self.folder_root = root
        if root not in self.folder_roots:
            self.folder_roots.append(root)
        self._rebuild_workspace_menu()
        self._refresh_workspace_tree()
        self._remember_recent_folder(root)
        self.fs_model.setRootPath(str(root))
        self.file_tree.setRootIndex(
            self.tree_proxy.mapFromSource(self.fs_model.index(str(root))))
        for col in range(1, self.fs_model.columnCount()):
            self.file_tree.hideColumn(col)
        if self.tree_filter.text():
            self.tree_filter.clear()          # 换文件夹时别让旧筛选词挡住新内容
        else:
            self._apply_tree_filter()
        if reveal:
            self.sidebar.setVisible(True)
            self.show_side_page(0)
        else:
            # 恢复会话时尊重上次的分栏显隐，只刷新文件页的空状态
            self.show_side_page(self.side_stack.currentIndex())
        self._refresh_view_actions()
        self._save_session()
        self._refresh_workspace_tree()
        if hasattr(self, "search_panel"):
            self.search_panel.on_folder_changed()
        self.statusBar().showMessage(f"已打开文件夹 {root.name}", 2500)

    def _switch_folder_root(self, folder):
        root = Path(folder)
        if not root.is_dir():
            return
        self.folder_root = root
        self.fs_model.setRootPath(str(root))
        self.file_tree.setRootIndex(
            self.tree_proxy.mapFromSource(self.fs_model.index(str(root))))
        self._refresh_file_page_state()
        self._rebuild_workspace_menu()
        if hasattr(self, "search_panel"):
            self.search_panel.on_folder_changed()
        self._save_session()

    def _rebuild_workspace_menu(self):
        menu = getattr(self, "workspace_menu", None)
        if menu is None:
            return
        menu.clear()
        menu.addAction("打开工作区…", self.open_workspace_file)
        menu.addAction("保存工作区…", self.save_workspace_file)
        menu.addSeparator()
        if not self.folder_roots:
            empty = menu.addAction("（暂无工作区目录）")
            empty.setEnabled(False)
            return
        for root in self.folder_roots:
            act = menu.addAction(root.name)
            act.setCheckable(True)
            act.setChecked(root == getattr(self, "folder_root", None))
            act.triggered.connect(
                lambda _=False, path=str(root): self._switch_folder_root(path))
        menu.addSeparator()
        recent_menu = menu.addMenu("最近工作区")
        live = live_paths(self.recent_workspaces)
        if not live:
            empty = recent_menu.addAction("（暂无记录）")
            empty.setEnabled(False)
        else:
            for path in live:
                act = recent_menu.addAction(Path(path).name)
                act.setToolTip(path)
                act.triggered.connect(
                    lambda _=False, p=path: self._open_workspace(p))

    def save_workspace_file(self):
        if not self.folder_roots:
            QMessageBox.information(self, "没有工作区目录",
                                    "请先打开至少一个文件夹，再保存工作区。")
            return
        path, _ = QFileDialog.getSaveFileName(
            self, "保存工作区", "workspace.nibmark-workspace.json",
            "Nibmark 工作区 (*.nibmark-workspace.json)")
        if not path:
            return
        if not path.lower().endswith(".nibmark-workspace.json"):
            path += ".nibmark-workspace.json"
        try:
            save_workspace(path, self.folder_roots, self.folder_root)
        except Exception as e:
            QMessageBox.critical(self, "保存工作区失败", str(e))
            return
        self.workspace_file = str(Path(path).resolve())
        self._remember_recent_workspace(path)
        self._update_title()
        self.statusBar().showMessage(f"已保存工作区：{Path(path).name}", 3000)

    def open_workspace_file(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "打开工作区", "", "Nibmark 工作区 (*.nibmark-workspace.json)")
        if not path:
            return
        self._open_workspace(path)

    def _open_workspace(self, path):
        try:
            roots, active = load_workspace(path)
        except Exception as e:
            QMessageBox.critical(self, "打开工作区失败", str(e))
            return
        valid_roots = [root for root in roots if Path(root).is_dir()]
        if not valid_roots:
            QMessageBox.warning(self, "工作区为空",
                                "工作区中的根目录都不存在或已移动。")
            return
        self.workspace_file = str(Path(path).resolve())
        self.folder_roots = []
        self.folder_root = None
        for root in valid_roots:
            self.load_folder(root, reveal=False)
        if active and Path(active).is_dir():
            self._switch_folder_root(active)
        else:
            self._switch_folder_root(valid_roots[0])
        self.sidebar.setVisible(True)
        self.show_side_page(0)
        self._refresh_workspace_tree()
        self._remember_recent_workspace(path)
        self._update_title()
        self.statusBar().showMessage(
            f"已打开工作区：{Path(path).name}", 3000)

    def _tree_path(self, index):
        """树里的索引来自筛选代理，取路径要先换回源模型。"""
        if not index or not index.isValid():
            return None
        try:
            src = self.tree_proxy.mapToSource(index)
            raw = self.fs_model.filePath(src) if src.isValid() else ""
        except Exception:
            return None
        return Path(raw) if raw else None

    def reveal_in_tree(self, path):
        """打开文件后，如果它在当前文件夹里，就在树里选中它。"""
        if not getattr(self, "folder_root", None):
            self._refresh_file_page_state()
            return
        self._update_tree_crumb()
        try:
            p = Path(path).resolve()
            if self.folder_root.resolve() not in p.parents:
                return
            src = self.fs_model.index(str(p))
            if src.isValid():
                idx = self.tree_proxy.mapFromSource(src)
                if idx.isValid():
                    self.file_tree.setCurrentIndex(idx)
                    self.file_tree.scrollTo(idx)
        except Exception:
            pass

    def on_tree_activated(self, index):
        path = self._tree_path(index)
        if path is not None and path.is_file():
            self.load_path(str(path))

    # ------------------------------------------------------------ 新建文件夹
    def _selected_tree_path(self):
        return self._tree_path(self.file_tree.currentIndex())

    def show_tree_menu(self, pos):
        """文件树右键菜单（仿 VS Code）：新建、重命名、删除、在资源管理器中显示。"""
        root = getattr(self, "folder_root", None)
        if not root:
            return
        idx = self.file_tree.indexAt(pos)
        clicked = self._tree_path(idx) if idx.isValid() else None
        target = clicked or self._selected_tree_path()
        menu = QMenu(self)
        act_new_file = menu.addAction("新建文件…")
        act_new_folder = menu.addAction("新建文件夹…")
        act_rename = act_delete = act_reveal = act_copy = None
        if target is not None:
            menu.addSeparator()
            act_rename = menu.addAction("重命名…")
            act_delete = menu.addAction("移到回收站")
            act_reveal = menu.addAction("在资源管理器中显示")
            act_copy = menu.addAction("复制路径")
        chosen = menu.exec(self.file_tree.viewport().mapToGlobal(pos))
        if chosen is None:
            return
        if chosen is act_new_file or chosen is act_new_folder:
            parent = resolve_new_folder_parent(root, clicked or target)
            if parent is None:
                parent = Path(root)
            if chosen is act_new_file:
                self.new_file_in(parent)
            else:
                self.new_folder(parent)
        elif chosen is act_rename:
            self.rename_tree_target(target)
        elif chosen is act_delete:
            self.delete_tree_target(target)
        elif chosen is act_reveal:
            self.reveal_in_explorer(target)
        elif chosen is act_copy:
            QApplication.clipboard().setText(str(target))

    def show_workspace_menu(self, pos):
        """工作区树右键菜单：对任意根目录下的文件/目录执行同一套操作。"""
        item = self.workspace_tree.itemAt(pos)
        if item is None:
            return
        target_text = item.data(0, Qt.ItemDataRole.UserRole)
        if not target_text:
            return
        target = Path(target_text)
        top = item
        while top.parent() is not None:
            top = top.parent()
        root_text = top.data(0, Qt.ItemDataRole.UserRole)
        root = Path(root_text) if root_text else None
        if root is None:
            return
        menu = QMenu(self)
        act_new_file = menu.addAction("新建文件…")
        act_new_folder = menu.addAction("新建文件夹…")
        menu.addSeparator()
        act_rename = menu.addAction("重命名…")
        act_delete = menu.addAction("移到回收站")
        act_reveal = menu.addAction("在资源管理器中显示")
        act_copy = menu.addAction("复制路径")
        chosen = menu.exec(self.workspace_tree.viewport().mapToGlobal(pos))
        if chosen is None:
            return
        if chosen is act_new_file or chosen is act_new_folder:
            parent = resolve_new_folder_parent(root, target)
            if parent is None:
                parent = root
            if chosen is act_new_file:
                self.new_file_in(parent)
            else:
                self.new_folder(parent)
            self._refresh_workspace_tree()
        elif chosen is act_rename:
            self.rename_tree_target(target)
            self._refresh_workspace_tree()
        elif chosen is act_delete:
            if self.delete_tree_target(target):
                self._remove_deleted_tabs(target)
                self._refresh_workspace_tree()
        elif chosen is act_reveal:
            self.reveal_in_explorer(target)
        elif chosen is act_copy:
            QApplication.clipboard().setText(str(target))

    def new_file_in(self, parent):
        """在指定目录下新建 Markdown 文件并打开；名称非法或重名时原地重试。"""
        parent = Path(parent)
        name = ""
        while True:
            where = parent.name or str(parent)
            name, ok = QInputDialog.getText(
                self, "新建文件", f"在「{where}」中新建文件：",
                QLineEdit.EchoMode.Normal, name)
            if not ok:
                return None
            try:
                filename = normalize_doc_name(name)
            except ValueError as e:
                QMessageBox.warning(self, "名称不可用", str(e))
                continue
            target = parent / filename
            if target.exists():
                QMessageBox.warning(
                    self, "名称不可用", f"「{filename}」已存在，请换一个名称。")
                name = ""
                continue
            try:
                created = create_doc_file(parent, name)
            except ValueError as e:
                QMessageBox.warning(self, "名称不可用", str(e))
                continue
            except OSError as e:
                QMessageBox.critical(self, "新建文件失败", str(e))
                return None
            break
        self.load_path(str(created))
        self._reveal_folder(created)
        self.statusBar().showMessage(f"已创建 {created.name}", 2500)
        return created

    def rename_tree_target(self, target):
        """重命名文件树里选中的文件或文件夹，并同步当前文档与最近打开列表。"""
        target = Path(target)
        if not target.exists():
            return None
        old = str(target)
        new_name, ok = QInputDialog.getText(
            self, "重命名", f"将「{target.name}」重命名为：",
            QLineEdit.EchoMode.Normal, target.name)
        if not ok:
            return None
        try:
            new_path = rename_entry(target, new_name)
        except ValueError as e:
            QMessageBox.warning(self, "名称不可用", str(e))
            return None
        except FileExistsError as e:
            QMessageBox.warning(self, "名称不可用", str(e))
            return None
        except OSError as e:
            QMessageBox.critical(self, "重命名失败", str(e))
            return None
        if str(new_path) == old:
            return new_path
        self._sync_paths_after_move(old, str(new_path))
        self._reveal_folder(new_path)
        self.statusBar().showMessage(f"已重命名为 {new_path.name}", 2500)
        return new_path

    def delete_tree_target(self, target):
        """把文件或文件夹移到回收站（可恢复）。删除前先确认。"""
        target = Path(target)
        if not target.exists():
            return False
        if target.resolve() == Path(self.folder_root).resolve():
            QMessageBox.information(self, "不能删除", "不能删除当前打开的根文件夹。")
            return False
        kind = "文件夹" if target.is_dir() else "文件"
        reply = QMessageBox.question(
            self, f"删除{kind}",
            f"要把{kind}「{target.name}」移到回收站吗？\n"
            "（在系统回收站里可以恢复）",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if reply != QMessageBox.StandardButton.Yes:
            return False
        dirty_tabs = []
        for tab_id, state in self._tab_states.items():
            path = state.get("file")
            if path and path_is_within(path, str(target)) and state.get("dirty"):
                dirty_tabs.append(tab_id)
        for tab_id in dirty_tabs:
            self._activate_tab(tab_id)
            if not self._confirm_discard():
                return False
        # 当前打开的文档被删除：先放弃未保存状态，避免之后误写回磁盘
        cur = self.current_file
        if cur and path_is_within(cur, str(target)):
            self.current_file = None
            self._set_dirty(False)
            self._record_disk_state()
            self._watch_current_file()
            self._update_title()
        ok = QFile.moveToTrash(str(target))
        if not ok:
            QMessageBox.warning(self, "删除失败", f"无法把「{target.name}」移到回收站。")
            return False
        self.recent_files = remove_path_prefix(self.recent_files, str(target))
        self.settings.setValue(KEY_RECENT_FILES, self.recent_files)
        self._rebuild_recent_menu()
        self.statusBar().showMessage(f"已移到回收站：{target.name}", 2500)
        return True

    def reveal_in_explorer(self, target):
        """在系统资源管理器中显示指定文件或文件夹。"""
        if not target:
            return
        p = Path(target)
        try:
            if sys.platform.startswith("win"):
                if p.is_dir():
                    os.startfile(str(p))
                else:
                    subprocess.Popen(["explorer", "/select,", str(p)])
            elif sys.platform == "darwin":
                args = ["open", "-R", str(p)] if p.is_file() else ["open", str(p)]
                subprocess.Popen(args)
            else:
                subprocess.Popen(["xdg-open", str(p if p.is_dir() else p.parent)])
        except Exception as e:
            QMessageBox.information(self, "打开位置", f"{p}\n\n{e}")

    def _sync_paths_after_move(self, old, new):
        """重命名后被移动的路径：当前文档、最近打开列表一起改到新位置。"""
        if self.current_file and path_is_within(self.current_file, old):
            self.current_file = replace_path_prefix([self.current_file], old, new)[0]
            self._update_title()
            self._record_disk_state()
            self._watch_current_file()
        for state in self._tab_states.values():
            path = state.get("file")
            if path and path_is_within(path, old):
                state["file"] = replace_path_prefix([path], old, new)[0]
        new_roots = []
        for root in getattr(self, "folder_roots", []):
            if path_is_within(str(root), old):
                new_roots.append(Path(replace_path_prefix(
                    [str(root)], old, new)[0]))
            else:
                new_roots.append(root)
        self.folder_roots = new_roots
        if self.folder_root and path_is_within(str(self.folder_root), old):
            active = replace_path_prefix([str(self.folder_root)], old, new)[0]
            self._switch_folder_root(active)
        self.recent_files = replace_path_prefix(self.recent_files, old, new)
        self.settings.setValue(KEY_RECENT_FILES, self.recent_files)
        self._rebuild_recent_menu()
        self._refresh_workspace_tree()
        self._save_session()

    def _remove_deleted_tabs(self, target):
        """删除文件/目录后移除所有指向该路径的标签页，避免残留死路径。"""
        target_text = str(target)
        remove_ids = []
        for tab_id, state in self._tab_states.items():
            path = state.get("file")
            if path and path_is_within(path, target_text):
                remove_ids.append(tab_id)
        for tab_id in remove_ids:
            index = -1
            for i in range(self.doc_tabs.count()):
                if self.doc_tabs.tabData(i) == tab_id:
                    index = i
                    break
            if index >= 0:
                self.doc_tabs.removeTab(index)
            self._tab_states.pop(tab_id, None)
            if tab_id == self._tab_id:
                self._tab_id = None
        if self.doc_tabs.count() == 0:
            self._create_tab(None, "", False)
        elif self._tab_id is None:
            next_index = max(0, min(0, self.doc_tabs.count() - 1))
            self.doc_tabs.setCurrentIndex(next_index)
            self._activate_tab(self.doc_tabs.tabData(next_index))

    def new_folder(self, parent=None):
        """在文件树当前选中位置下新建文件夹，名称非法或重名时原地重试。"""
        root = getattr(self, "folder_root", None)
        if not root:
            QMessageBox.information(
                self, "新建文件夹",
                "请先打开一个文件夹（文件 → 打开文件夹…），再在它里面新建文件夹。")
            return None
        if parent is None:
            parent = resolve_new_folder_parent(root, self._selected_tree_path())
        if parent is None:
            parent = Path(root)

        name = ""
        while True:
            where = parent.name or str(parent)
            name, ok = QInputDialog.getText(
                self, "新建文件夹", f"在「{where}」中新建文件夹：",
                QLineEdit.EchoMode.Normal, name)
            if not ok:
                return None
            error = validate_folder_name(name)
            if error:
                QMessageBox.warning(self, "名称不可用", error)
                continue
            target = parent / name.strip()
            if target.exists():
                QMessageBox.warning(
                    self, "名称不可用", f"「{target.name}」已存在，请换一个名称。")
                name = ""
                continue
            try:
                created = create_folder(parent, name)
            except ValueError as e:
                QMessageBox.warning(self, "名称不可用", str(e))
                continue
            except OSError as e:
                QMessageBox.critical(self, "新建文件夹失败", str(e))
                return None
            break

        self._reveal_folder(created)
        self.statusBar().showMessage(f"已创建文件夹 {created.name}", 2500)
        return created

    def _reveal_folder(self, folder):
        """展开父目录并在文件树里选中新建的文件夹。"""
        try:
            src = self.fs_model.index(str(folder))
            if not src.isValid():
                return
            ancestors = []
            parent_idx = src.parent()
            while parent_idx.isValid():
                ancestors.append(parent_idx)
                parent_idx = parent_idx.parent()
            for a in reversed(ancestors):
                mapped = self.tree_proxy.mapFromSource(a)
                if mapped.isValid():
                    self.file_tree.expand(mapped)
            idx = self.tree_proxy.mapFromSource(src)
            if idx.isValid():
                self.file_tree.setCurrentIndex(idx)
                self.file_tree.scrollTo(idx)
        except Exception:
            pass

    def save_file(self):
        if not self.current_file:
            return self.save_as_file()
        if not self._confirm_overwrite_external(self.current_file):
            return False
        text = self.current_text()
        try:
            write_text_file(self.current_file, text)
        except Exception as e:
            QMessageBox.critical(self, "保存失败", str(e))
            return False
        self._set_dirty(False)
        self._snapshot_history(text)
        self._record_disk_state()
        self._watch_current_file()   # os.replace 会替换文件本体，重新挂上监听
        clear_draft()
        if self._tab_id is not None:
            clear_draft_slot(f"tab-{self._tab_id}", self._draft_folder)
        self._save_session()
        self.statusBar().showMessage(f"已保存 {Path(self.current_file).name}", 2500)
        self.render_now()          # 内容已是最新时预览自动跳过，不再整页重载
        return True

    def save_as_file(self):
        start_dir = (str(Path(self.current_file).parent) if self.current_file
                     else str(self.folder_root or Path.cwd()))
        default_name = Path(self.current_file).name if self.current_file else "note.md"
        path, _ = QFileDialog.getSaveFileName(
            self, "另存为", str(Path(start_dir) / default_name), "Markdown (*.md)")
        if not path:
            return False
        if not path.lower().endswith((".md", ".markdown")):
            path += ".md"
        target = str(Path(path).resolve())
        if not (self.current_file and target == self.current_file):
            for tab_id, state in self._tab_states.items():
                if tab_id != self._tab_id and state.get("file") == target:
                    QMessageBox.information(
                        self, "文件已在当前窗口打开",
                        "目标路径已在另一个标签页中打开，请先关闭该标签页或选择其他路径。")
                    return False
            finder = getattr(QApplication.instance(),
                             "find_window_for_file", None)
            if finder:
                owner = finder(target, self)
                if owner is not None:
                    owner.show()
                    owner.raise_()
                    owner.activateWindow()
                    QMessageBox.information(
                        self, "文件已在其他窗口打开",
                        "目标路径已在另一个窗口中打开，请先切换到该窗口。")
                    return False
        # 另存为到当前文件本身时，等同保存，同样要过外部修改的 mtime 二次确认
        if self.current_file and target == self.current_file:
            if not self._confirm_overwrite_external(target):
                return False
        text = self.current_text()
        try:
            write_text_file(path, text)
        except Exception as e:
            QMessageBox.critical(self, "保存失败", str(e))
            return False
        self.current_file = str(Path(path).resolve())
        self._set_dirty(False)
        self._snapshot_history(text)
        self._update_title()
        self._record_disk_state()
        self._watch_current_file()
        self._remember_recent(self.current_file)
        clear_draft()
        if self._tab_id is not None:
            clear_draft_slot(f"tab-{self._tab_id}", self._draft_folder)
        self._save_session()
        self.reveal_in_tree(self.current_file)
        self.statusBar().showMessage(f"已保存 {Path(path).name}", 2500)
        self.render_now()
        return True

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

# -*- coding: utf-8 -*-
"""主窗口：三栏布局、菜单栏、文件树、查找替换、主题与偏好。"""
import json
import os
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
    QMarginsF,
    QRegularExpression,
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
    QPageLayout,
    QPageSize,
    QTextCharFormat,
    QTextCursor,
    QTextDocument,
)
from PyQt6.QtWebEngineCore import QWebEnginePage, QWebEngineSettings
from PyQt6.QtWebEngineWidgets import QWebEngineView
from PyQt6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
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
    QTextEdit,
    QToolButton,
    QTreeView,
    QVBoxLayout,
    QWidget,
)

from .config import (
    APP_NAME,
    BUILTIN_THEME_DIR,
    HIGHLIGHT_DIR,
    KEY_AUTO_SAVE,
    KEY_IMAGE_DIR,
    KEY_IMAGE_MODE,
    KEY_IMAGE_NAMING,
    KEY_THEME,
    RES_DIR,
    SETTINGS_APP,
    SETTINGS_ORG,
    THEME_DIR,
    WORK_DIR,
    __version__,
)
from .files import (
    add_recent,
    create_doc_file,
    create_folder,
    doc_paths_from_drop,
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
from .images import MODE_CUSTOM, MODE_DOC_ASSETS, absolute_link, copy_file, save_bytes
from .render import (
    HAS_PYGMENTS,
    page_html,
    render_markdown,
    resolve_assets,
    standalone_page_html,
)
from .sample import SAMPLE_DOC
from .settings_dialog import SettingsDialog
from .themes import THEME_ORDER, THEMES, absolutize_css_urls, blended, build_qss, is_dark_color

# 窗口几何 / 分栏 / 面板显隐（QSettings 键）
KEY_UI_GEOMETRY = "ui/geometry"
KEY_UI_SPLITTER = "ui/splitter"
KEY_UI_SIDEBAR = "ui/sidebar"
KEY_UI_PREVIEW = "ui/preview"
KEY_SYNC_SCROLL = "ui/sync_scroll"
KEY_RECENT_FILES = "files/recent"
MAX_RECENT = 10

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
        ("插入图片", "Ctrl+Shift+I"), ("插入表格", "Ctrl+Shift+T"),
    ]),
    ("段落", [
        ("标题 1 / 2 / 3", "Ctrl+1 / 2 / 3"), ("正文", "Ctrl+0"),
        ("引用", "Ctrl+Shift+Q"), ("无序列表", "Ctrl+Shift+U"),
        ("有序列表", "Ctrl+Shift+O"),
    ]),
    ("视图", [
        ("侧边栏（文件树 / 大纲）", "Ctrl+Shift+1"), ("显示预览", "Ctrl+Shift+2"),
        ("下一套主题", "Ctrl+Shift+]"),
        ("全屏", "F11"),
        ("查找栏开关", "Ctrl+F"),
    ]),
    ("其他", [
        ("设置（图片位置）", "Ctrl+,"), ("快捷键一览", "F1"),
    ]),
]


def _make_settings() -> QSettings:
    return QSettings(SETTINGS_ORG, SETTINGS_APP)


class _Editor(QPlainTextEdit):
    """粘贴 / 拖入交给主窗口处理（图片落盘），另外处理列表回车续号与多行缩进。

    canInsertFromMimeData / insertFromMimeData 是 C++ 侧的虚函数，
    必须在类上重写才会被 Qt 调到；给实例挂属性是无效的。
    """

    def __init__(self, window, parent=None):
        super().__init__(parent)
        self._window = window

    def canInsertFromMimeData(self, source):        # noqa: N802 (Qt 命名)
        return self._window._can_insert_mime(source)

    def insertFromMimeData(self, source):           # noqa: N802
        self._window._insert_mime(source)

    def dragEnterEvent(self, event):               # noqa: N802
        if self._window._doc_drop_paths(event.mimeData()):
            event.acceptProposedAction()
            return
        super().dragEnterEvent(event)

    def dropEvent(self, event):                    # noqa: N802
        paths = self._window._doc_drop_paths(event.mimeData())
        if paths:
            event.acceptProposedAction()
            self._window._open_dropped_docs(paths)
            return
        super().dropEvent(event)

    def keyPressEvent(self, event):                # noqa: N802
        key = event.key()
        mods = event.modifiers()
        if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and not (mods & Qt.KeyboardModifier.ShiftModifier):
            if self._continue_list_or_quote():
                return
        if key in (Qt.Key.Key_Tab, Qt.Key.Key_Backtab):
            cur = self.textCursor()
            if key == Qt.Key.Key_Backtab or (mods & Qt.KeyboardModifier.ShiftModifier):
                if self._indent_selected_lines(-4):
                    return
            elif cur.hasSelection():
                # Qt 的 selectedText() 用 U+2029 分段，不能靠 "\n" 判断是否多行
                if self._indent_selected_lines(4):
                    return
        super().keyPressEvent(event)

    def _indent_selected_lines(self, spaces):
        cur = self.textCursor()
        start, end = cur.selectionStart(), cur.selectionEnd()
        doc = self.document()
        first_n = doc.findBlock(start).blockNumber()
        last_n = doc.findBlock(max(start, end - 1)).blockNumber() if end > start else first_n
        cur.beginEditBlock()
        for n in range(first_n, last_n + 1):
            b = doc.findBlockByNumber(n)
            if not b.isValid():
                continue
            line = b.text()
            new_line = " " * spaces + line if spaces > 0 else re.sub(
                r"^ {1,%d}" % abs(spaces), "", line, count=1)
            c = QTextCursor(doc)
            c.setPosition(b.position(), QTextCursor.MoveMode.MoveAnchor)
            c.setPosition(b.position() + len(line), QTextCursor.MoveMode.KeepAnchor)
            c.insertText(new_line)
        cur.endEditBlock()
        return True

    def _continue_list_or_quote(self):
        cur = self.textCursor()
        if cur.hasSelection():
            return False
        block = cur.block()
        text = block.text()
        m = re.match(r"^([ \t]*)(?:(>\s*)|([-*+]|\d+[.)])([ \t]+))(.*)$", text)
        if not m:
            return False
        prefix_len = len(m.group(1)) + (
            len(m.group(2)) if m.group(2) is not None
            else len(m.group(3)) + len(m.group(4))
        )
        col = cur.positionInBlock()
        if col < prefix_len:
            return False
        if m.group(5).strip() == "" and col == len(text):
            # 空列表项 / 空引用回车：去掉前缀退出列表
            edit = QTextCursor(block)
            edit.setPosition(block.position())
            edit.setPosition(block.position() + prefix_len,
                             QTextCursor.MoveMode.KeepAnchor)
            edit.insertText("")
            return True

        indent = m.group(1)
        if m.group(2) is not None:
            marker = m.group(2)
            if not marker.endswith(" "):
                marker += " "
        else:
            raw_marker, ws = m.group(3), m.group(4)
            num = re.match(r"(\d+)([.)])", raw_marker)
            marker = (f"{int(num.group(1)) + 1}{num.group(2)}" if num else raw_marker) + ws
        tail = text[col:]
        cur.setPosition(block.position() + len(text),
                        QTextCursor.MoveMode.KeepAnchor)
        cur.insertText("\n" + indent + marker + tail)
        if tail:
            cur.movePosition(QTextCursor.MoveOperation.Left,
                             QTextCursor.MoveMode.MoveAnchor, len(tail))
        self.setTextCursor(cur)
        return True


_DOC_SUFFIXES = (".md", ".markdown", ".mdown", ".txt")


def build_find_regex(needle, case_sensitive=False, whole_word=False, use_regex=False):
    """按查找开关构建 QRegularExpression；表达式为空或无效返回 None。"""
    if not needle:
        return None
    pattern = needle if use_regex else re.escape(needle)
    if whole_word and not use_regex:
        pattern = r"(?<!\w)" + pattern + r"(?!\w)"
    opts = QRegularExpression.PatternOption.NoPatternOption
    if not case_sensitive:
        opts |= QRegularExpression.PatternOption.CaseInsensitiveOption
    rx = QRegularExpression(pattern, opts)
    return rx if rx.isValid() else None


def expand_replacement(replacement, groups):
    """把替换文本里的 \\1..\\9 换成捕获组内容；组号越界时保留原样。"""
    def sub(match):
        idx = int(match.group(1))
        return groups[idx] if idx < len(groups) else match.group(0)
    return re.sub(r"\\(\d)", sub, replacement)


def _checked(obj, name):
    box = getattr(obj, name, None)
    return bool(box is not None and box.isChecked())


def regex_from_controls(obj):
    """按查找栏控件状态构建正则；表达式为空或非法返回 None。"""
    return build_find_regex(
        obj.find_edit.text(),
        case_sensitive=_checked(obj, "case_box"),
        whole_word=_checked(obj, "whole_box"),
        use_regex=_checked(obj, "regex_box"),
    )


def replacement_for(rx, matched_text, repl, use_regex):
    """正则模式下展开 \\1 分组引用，普通模式下原样返回。"""
    if not use_regex:
        return repl
    m = rx.match(matched_text)
    groups = m.capturedTexts() if m.hasMatch() else []
    return expand_replacement(repl, groups)


def selection_is_full_match(cur, rx):
    """当前选区是否正好是正则的一次完整匹配。"""
    if not cur.hasSelection():
        return False
    sel = cur.selectedText().replace("\u2029", "\n")
    m = rx.match(sel)
    return bool(m.hasMatch() and m.capturedStart() == 0
                and m.capturedEnd() == len(sel))


def classify_preview_link(scheme, has_fragment, is_local_file, link_clicked, local_path):
    """分类预览页里的链接点击，返回 (动作, 目标)。

    动作：allow（放行加载）/ anchor（页内锚点滚动）/ external（系统浏览器打开）/
    open_local（用系统程序打开本地文件）/ open_doc（编辑器内打开文档）/ block（拦截）。
    外链优先于页内锚点判断，否则带 #section 的 http(s) 链接会被当成页内锚点吞掉。
    """
    if not link_clicked:
        # setHtml / 内部重载只可能来自本地或空白页，其余一律拦截
        return ("allow", "") if scheme in ("", "about", "data", "file") else ("block", "")
    if scheme in ("http", "https"):
        return ("external", "")
    if has_fragment:
        return ("anchor", "")
    if is_local_file or scheme == "file":
        if local_path and Path(local_path).suffix.lower() in _DOC_SUFFIXES:
            if Path(local_path).is_file():
                return ("open_doc", local_path)
            return ("block", "")
        return ("open_local", "")
    return ("block", "")


class _PreviewPage(QWebEnginePage):
    """拦截预览页导航：页内锚点平滑滚动、外链交给浏览器、md 链接交给编辑器。"""

    def __init__(self, owner, parent=None):
        super().__init__(parent)
        self._owner = owner

    def createWindow(self, _window_type):           # noqa: N802
        return None                                 # 禁止 window.open / target=_blank 弹窗

    def javaScriptConsoleMessage(self, level, message, line, source):  # noqa: N802
        # 预览页滚动时用 console.log 上报比例，用于反向同步到编辑器
        if message and message.startswith("__nib_scroll:"):
            try:
                ratio = float(message.split(":", 1)[1])
            except ValueError:
                return
            self._owner._on_preview_scrolled(ratio)
            return
        super().javaScriptConsoleMessage(level, message, line, source)

    def acceptNavigationRequest(self, url, nav_type, is_main_frame):
        if not is_main_frame:
            return True
        link_clicked = nav_type == QWebEnginePage.NavigationType.NavigationTypeLinkClicked
        action, target = classify_preview_link(
            url.scheme(), url.hasFragment(), url.isLocalFile(), link_clicked, url.toLocalFile())
        if action == "allow":
            return True
        if action == "anchor":
            js = ("(function(){var el=document.getElementById(%s);"
                  "if(el){el.scrollIntoView({behavior:'smooth',block:'start'});"
                  "return true;}return false;})()" % json.dumps(url.fragment()))
            self._owner.preview.page().runJavaScript(js)
        elif action == "external":
            QDesktopServices.openUrl(url)
        elif action == "open_local":
            QDesktopServices.openUrl(url)
        elif action == "open_doc":
            self._owner.load_path(target)
        return False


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
        self.setAcceptDrops(True)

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

        # 自动保存：0 表示关闭；默认 30 秒
        self.autosave_seconds = self._load_autosave_seconds()

        # 同步滚动：默认开启；_sync_guard 是防回环时间戳
        self.sync_scroll = self._load_sync_scroll()
        self._sync_guard = 0.0

        self.assets = resolve_assets()
        self.custom_themes = {}
        self.highlight_css = {}
        self.folder_root = None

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

        THEME_DIR.mkdir(parents=True, exist_ok=True)
        HIGHLIGHT_DIR.mkdir(parents=True, exist_ok=True)
        self.reload_theme_files()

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

        self._build_ui()
        self._build_menubar()
        self._register_shortcuts()
        self._restore_view_state()
        self._refresh_view_actions()
        self.preview.loadFinished.connect(self._on_preview_loaded)
        self.preview.page().pdfPrintingFinished.connect(self._on_pdf_written)

        self.editor.setPlainText(SAMPLE_DOC)
        self._dirty = False
        self._update_title()
        self.apply_theme()
        self.render_now()

    # ------------------------------------------------------------ 构建
    def _build_ui(self):
        self.editor = _Editor(self)
        self.editor.setObjectName("editor")
        self.editor.setFrameShape(QFrame.Shape.NoFrame)
        mono = QFont("Consolas")
        mono.setStyleHint(QFont.StyleHint.Monospace)
        mono.setPointSize(11)
        self.editor.setFont(mono)
        self.editor.setTabStopDistance(32)
        self.editor.setPlaceholderText("在这里写 Markdown …")
        self.editor.textChanged.connect(self.on_text_changed)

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

        # ---- 左侧栏：文件树 / 大纲 两个页签 ----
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
        self.file_tree.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.file_tree.customContextMenuRequested.connect(self.show_tree_menu)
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
        self.preview.setPage(_PreviewPage(self, self.preview))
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
        self.splitter = top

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
        self._act(m, "新建文件夹…", self.new_folder)
        self._act(m, "打开…", self.open_file, "Ctrl+O")
        self._act(m, "打开文件夹…", self.open_folder, "Ctrl+Shift+E")
        self.recent_menu = m.addMenu("最近打开")
        self._rebuild_recent_menu()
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
        # 查找栏提示里写的是 Ctrl+G，两个键都接上
        act = self._act(m, "查找下一个", self.find_next, "F3")
        act.setShortcuts([QKeySequence("F3"), QKeySequence("Ctrl+G")])
        act = self._act(m, "查找上一个", self.find_prev, "Shift+F3")
        act.setShortcuts([QKeySequence("Shift+F3"), QKeySequence("Ctrl+Shift+G")])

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
        self._act(m, "插入图片", self.fmt_image, "Ctrl+Shift+I")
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
        self.act_sync_scroll = self._act(m, "同步滚动", self.toggle_sync_scroll,
                                         checkable=True, checked=self.sync_scroll)
        m.addSeparator()
        self.theme_menu = m.addMenu("主题")
        self._rebuild_theme_menu()
        self._act(m, "下一套主题", self.next_theme, "Ctrl+Shift+]")
        self._act(m, "重新加载主题", self.refresh_themes)
        m.addSeparator()
        self.act_fullscreen = self._act(m, "全屏", self.toggle_fullscreen,
                                        "F11", checkable=True)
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
                             naming=self.image_naming,
                             autosave=self.autosave_seconds)
        if not dlg.exec():
            return
        mode, folder, naming = dlg.image_settings()
        self.image_mode, self.image_dir, self.image_naming = mode, folder, naming
        self.autosave_seconds = dlg.autosave_seconds()
        self.settings.setValue(KEY_IMAGE_MODE, mode)
        self.settings.setValue(KEY_IMAGE_DIR, folder)
        self.settings.setValue(KEY_IMAGE_NAMING, naming)
        self.settings.setValue(KEY_AUTO_SAVE, self.autosave_seconds)
        self.settings.sync()
        self._apply_autosave_interval()
        self.statusBar().showMessage(
            f"图片位置：{self.image_location_text()}"
            f" · 自动保存：{self._autosave_text()}", 3500)

    def image_location_text(self):
        if self.image_mode == "custom":
            return self.image_dir or "未设置，将用文档同级 assets/"
        if self.image_mode == "doc_folder":
            return "文档同名文件夹"
        return "文档同级 assets/"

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
        self.highlight_css = {}
        dirs = self._theme_source_dirs()

        for d in dirs:
            for f in sorted(d.glob("*.css")):
                try:
                    css_text = f.read_text(encoding="utf-8", errors="replace")
                except OSError:
                    continue
                css_text = absolutize_css_urls(css_text, f.parent)
                # 不抢占内置主题 key；撞名时加 custom: 前缀单独作为一项
                key = f.stem if f.stem not in THEMES else "custom:" + f.stem
                self.custom_themes[key] = self._make_custom_theme(f.stem, css_text)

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
        self._set_dirty(True)
        self.render_timer.start()
        if self.find_bar.isVisible() and self.find_edit.text():
            self.highlight_matches()

    def current_text(self):
        return self.editor.toPlainText()

    def render_now(self, force=False):
        self.render_timer.stop()
        if force:
            self._force_reload = True
        self.render_preview()

    def highlight_css_for(self, name):
        stem = name.split(":", 1)[1] if name.startswith("custom:") else name
        if stem in self.highlight_css:
            return self.highlight_css[stem]
        return self.highlight_css.get("default", "")

    def _page_signature(self):
        """主题 / 自定义主题内容 / 基址 / 自定义代码配色 —— 任一项变化都必须整页重载。"""
        return (self.theme_name, self._base_url().toString(),
                self.current_theme().get("css_content", ""),
                self.highlight_css_for(self.theme_name))

    def render_preview(self):
        text = self.current_text()
        sig = self._page_signature()
        if (self._page_ready and not self._force_reload
                and text == self._last_text and sig == self._last_sig):
            return
        self._force_reload = False

        body, toc = render_markdown(text)
        self._last_text, self._last_sig = text, sig
        self._refresh_outline(toc)
        self._refresh_status(text)

        if self._page_ready and sig == self._page_sig:
            # 增量：只换 <article> 的内容，KaTeX / Mermaid 脚本不再重新加载
            js = "window.__nib ? window.__nib.update(%s) : false" % json.dumps(body)
            self.preview.page().runJavaScript(js, self._on_incremental)
            return

        self._page_sig = sig
        self._page_ready = False
        self._pending_html = page_html(
            body, self.current_theme(), self.assets,
            self.highlight_css_for(self.theme_name))
        self._reload_page()

    def _on_incremental(self, ok):
        if ok:
            self._after_render()
            return
        # 页面没就绪或脚本报错：退回整页重载
        self._page_ready = False
        self._force_reload = True
        self.render_preview()

    def _reload_page(self):
        if not self._pending_html:
            return
        self._committed = False
        self._pending_scroll = 0
        self._commit_timer.start(150)
        self.preview.page().runJavaScript(
            "window.__nib ? window.__nib.scrollY() : (window.scrollY || 0)",
            self._on_scroll_read)

    def _on_scroll_read(self, y):
        try:
            self._pending_scroll = int(y or 0)
        except (TypeError, ValueError):
            self._pending_scroll = 0
        self._commit_html()

    def _commit_html(self):
        if self._committed or not self._pending_html:
            return
        self._committed = True
        self._commit_timer.stop()
        self.preview.setHtml(self._pending_html, self._base_url())

    def _base_url(self):
        folder = Path(self.current_file).resolve().parent if self.current_file else WORK_DIR
        return QUrl.fromLocalFile(str(folder) + os.sep)

    def _on_preview_loaded(self, ok):
        if not ok:
            # 加载被取消或失败时若有排队中的 PDF，也启动兜底计时避免永远挂起
            self._after_render()
            return
        self._page_ready = True
        self._sync_guard = time.monotonic()
        if self._pending_scroll:
            self.preview.page().runJavaScript(
                "window.scrollTo(0,%d);" % int(self._pending_scroll))
        self._pending_scroll = None
        self._after_render()

    def _after_render(self):
        """预览已经是最新内容，排队中的 PDF 导出可以落地了。"""
        if self._pending_pdf and not self._pdf_timer.isActive():
            self._pdf_timer.start()

    # ------------------------------------------------------------ 同步滚动
    def _load_sync_scroll(self):
        raw = self.settings.value(KEY_SYNC_SCROLL, True)
        if isinstance(raw, bool):
            return raw
        return str(raw).strip().lower() not in ("false", "0", "no", "off", "")

    def toggle_sync_scroll(self, checked=None):
        if checked is None:
            checked = not getattr(self, "sync_scroll", False)
        self.sync_scroll = bool(checked)
        if hasattr(self, "act_sync_scroll"):
            self.act_sync_scroll.blockSignals(True)
            self.act_sync_scroll.setChecked(self.sync_scroll)
            self.act_sync_scroll.blockSignals(False)
        self.settings.setValue(KEY_SYNC_SCROLL, self.sync_scroll)
        self.settings.sync()
        self.statusBar().showMessage(
            "同步滚动：开启" if self.sync_scroll else "同步滚动：关闭", 2000)

    def _on_editor_scrolled(self, _value=None):
        if not getattr(self, "sync_scroll", False):
            return
        if time.monotonic() - getattr(self, "_sync_guard", 0.0) < 0.25:
            return
        timer = getattr(self, "_scroll_sync_timer", None)
        if timer is not None:
            timer.start()

    def _push_scroll_to_preview(self):
        if not getattr(self, "sync_scroll", False) or not getattr(self, "_page_ready", False):
            return
        bar = self.editor.verticalScrollBar()
        rng = bar.maximum() - bar.minimum()
        if rng <= 0:
            return
        ratio = (bar.value() - bar.minimum()) / rng
        self._sync_guard = time.monotonic()
        self.preview.page().runJavaScript(
            "window.__nib ? window.__nib.scrollToRatio(%r) : false" % float(ratio))

    def _on_preview_scrolled(self, ratio):
        if not getattr(self, "sync_scroll", False) or not getattr(self, "_page_ready", False):
            return
        if time.monotonic() - getattr(self, "_sync_guard", 0.0) < 0.25:
            return
        try:
            ratio = float(ratio)
        except (TypeError, ValueError):
            return
        ratio = max(0.0, min(1.0, ratio))
        bar = self.editor.verticalScrollBar()
        rng = bar.maximum() - bar.minimum()
        if rng <= 0:
            return
        self._sync_guard = time.monotonic()
        bar.setValue(bar.minimum() + round(rng * ratio))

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
        chars = len(text) - sum(text.count(c) for c in " \t\r\n\u3000\f\v")
        words = len(re.findall(r"[A-Za-z0-9]+|[\u4e00-\u9fff]", text))
        name = Path(self.current_file).name if self.current_file else "未命名.md"
        flag = "离线资源" if self.assets["offline"] else "CDN 资源"
        pyg = "Pygments" if HAS_PYGMENTS else "无高亮"
        self.status_label.setText(
            f"{name}    {chars} 字 · {words} 词    {pyg} · {flag} · 主题 {self.theme_name}")

    def _set_dirty(self, flag):
        if flag == self._dirty:
            return
        self._dirty = flag
        self._update_title()

    def _update_title(self):
        name = Path(self.current_file).name if self.current_file else "未命名.md"
        self.setWindowTitle(("● " if self._dirty else "") + f"{name} - {APP_NAME}")

    def on_outline_click(self, item):
        anchor = item.data(Qt.ItemDataRole.UserRole)
        if anchor:
            self.preview.page().runJavaScript(
                "var el=document.getElementById(%s);"
                "if(el){el.scrollIntoView({behavior:'smooth',block:'start'});}"
                % json.dumps(str(anchor)))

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

    def _line_prefix(self, prefix, numbered=False):
        cur = self._cursor()
        start, end = cur.selectionStart(), cur.selectionEnd()
        doc = self.editor.document()

        first_n = doc.findBlock(start).blockNumber()
        last_n = doc.findBlock(max(start, end - 1)).blockNumber() if end > start else first_n

        def strip(line):
            return re.sub(r"^(\s*)(#{1,6}\s+|>\s?|[-*+]\s+|\d+[.)]\s+)?", r"\1", line, count=1)

        def has_prefix(text):
            body = text.lstrip()
            if numbered:
                return re.match(r"^\d+[.)]\s+", body) is not None
            return body.startswith(prefix)

        already = all(
            has_prefix(doc.findBlockByNumber(n).text()) for n in range(first_n, last_n + 1)
        )
        cur.beginEditBlock()
        for i, n in enumerate(range(first_n, last_n + 1), 1):
            blk = doc.findBlockByNumber(n)
            if not blk.isValid():
                continue
            raw = blk.text()
            line = strip(raw)
            if already:
                new_text = line
            else:
                # 保留行首缩进，把前缀插在缩进之后，避免 "  a" 变成 "##   a"
                indent = line[:len(line) - len(line.lstrip())]
                body = line[len(indent):]
                new_text = indent + (f"{i}. " if numbered else prefix) + body
            c = QTextCursor(doc)
            c.setPosition(blk.position(), QTextCursor.MoveMode.MoveAnchor)
            c.setPosition(blk.position() + len(raw), QTextCursor.MoveMode.KeepAnchor)
            c.insertText(new_text)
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
        # 跳过右括号，再选中占位的 "https://"，右括号不入选区
        cur.movePosition(QTextCursor.MoveOperation.Left)
        cur.movePosition(QTextCursor.MoveOperation.Left,
                         QTextCursor.MoveMode.KeepAnchor, len("https://"))
        self.editor.setTextCursor(cur)

    def fmt_image(self):
        """选一张本地图片，按偏好复制到目标目录再插入链接。"""
        if not self._can_save_image_here():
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
            saved_path, link = copy_file(src, self.current_file or src, self.image_mode,
                                         self.image_dir, self.image_naming)
        except Exception as e:
            QMessageBox.warning(self, "插入失败", str(e))
            return
        self._insert_image(self._adjust_link_for_unsaved(saved_path, link))
        self.statusBar().showMessage("图片已插入", 3000)

    def fmt_table(self):
        self._cursor().insertText(
            "\n| 列 1 | 列 2 | 列 3 |\n| --- | --- | --- |\n| 内容 | 内容 | 内容 |\n\n")

    def fmt_quote(self): self._line_prefix("> ")
    def fmt_list(self):  self._line_prefix("- ")
    def fmt_ordered_list(self): self._line_prefix("1. ", numbered=True)
    def fmt_h1(self):    self._line_prefix("# ")
    def fmt_h2(self):    self._line_prefix("## ")
    def fmt_h3(self):    self._line_prefix("### ")

    def fmt_paragraph(self):
        cur = self._cursor()
        start, end = cur.selectionStart(), cur.selectionEnd()
        doc = self.editor.document()
        first_n = doc.findBlock(start).blockNumber()
        last_n = doc.findBlock(max(start, end - 1)).blockNumber() if end > start else first_n
        cur.beginEditBlock()
        for n in range(first_n, last_n + 1):
            blk = doc.findBlockByNumber(n)
            if not blk.isValid():
                continue
            raw = blk.text()
            new_text = re.sub(
                r"^(\s*)(?:#{1,6}\s+|>\s?|[-*+]\s+|\d+[.)]\s+)", r"\1", raw, count=1)
            if new_text == raw:
                continue
            c = QTextCursor(doc)
            c.setPosition(blk.position(), QTextCursor.MoveMode.MoveAnchor)
            c.setPosition(blk.position() + len(raw), QTextCursor.MoveMode.KeepAnchor)
            c.insertText(new_text)
        cur.endEditBlock()
        self.editor.setTextCursor(cur)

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

    def escape_action(self):
        if self.find_bar.isVisible():
            self.close_find()
        elif self.isFullScreen():
            self.showNormal()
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

    def _replacement_for(self, rx, matched_text, repl):
        """正则模式下展开 \\1 分组引用，普通模式下原样返回。"""
        return replacement_for(rx, matched_text, repl, self._using_regex())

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
                                   _checked(self, "regex_box"))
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
        use_regex = _checked(self, "regex_box")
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
            self.editor.setExtraSelections([])
            self.find_count.setText("0/0")
            return
        rx = self._regex()
        if rx is None:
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
        self.editor.setExtraSelections(sels)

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
        return mime.hasImage() or mime.hasText() or mime.hasUrls()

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

    def _insert_image(self, link):
        if any(ch.isspace() for ch in link):
            self.editor.textCursor().insertText(f"![图片](<{link}>)")
        else:
            self.editor.textCursor().insertText(f"![图片]({link})")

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
            buf = QByteArray()
            dev = QBuffer(buf)
            dev.open(QBuffer.OpenModeFlag.WriteOnly)
            img.save(dev, "PNG")
            dev.close()
            doc_for_dir = self.current_file or str(Path(self.image_dir) / "_unsaved_.md")
            try:
                path, link = save_bytes(bytes(buf), ".png", doc_for_dir,
                                        self.image_mode, self.image_dir,
                                        self.image_naming)
            except Exception as e:
                QMessageBox.warning(self, "保存失败", f"图片写入失败：{e}")
                return
            self._insert_image(self._adjust_link_for_unsaved(path, link))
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
                        path, link = copy_file(src, self.current_file or src, self.image_mode,
                                               self.image_dir, self.image_naming)
                        self._insert_image(self._adjust_link_for_unsaved(path, link))
                    except Exception as e:
                        self.statusBar().showMessage(f"复制失败：{e}", 4000)
                else:
                    # 非图片文件插入普通文件链接，不再伪装成图片
                    self._insert_link(src.name, src.as_posix())
                handled = True
            if handled:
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
            self._set_dirty(False)
            return True
        return self.save_file()

    def closeEvent(self, event):
        if not self._confirm_discard():
            event.ignore()
            return
        self._save_view_state()
        event.accept()

    def _save_view_state(self):
        try:
            self.settings.setValue(KEY_UI_GEOMETRY, self.saveGeometry())
            self.settings.setValue(KEY_UI_SPLITTER, self.splitter.saveState())
            self.settings.setValue(KEY_UI_SIDEBAR, self.sidebar.isVisible())
            self.settings.setValue(KEY_UI_PREVIEW, self.preview.isVisible())
            self.settings.setValue(KEY_THEME, self.theme_name)
            self.settings.sync()
        except Exception:
            pass

    def _restore_view_state(self):
        """上次的窗口大小、分栏比例、面板显隐。取不到就用默认值。"""
        def as_bool(key, default=True):
            raw = self.settings.value(key, default)
            if isinstance(raw, bool):
                return raw
            return str(raw).strip().lower() not in ("false", "0", "no", "off", "")

        try:
            geo = self.settings.value(KEY_UI_GEOMETRY)
            if geo is not None:
                self.restoreGeometry(geo)
            state = self.settings.value(KEY_UI_SPLITTER)
            if state is not None:
                self.splitter.restoreState(state)
            self.sidebar.setVisible(as_bool(KEY_UI_SIDEBAR))
            self.preview.setVisible(as_bool(KEY_UI_PREVIEW))
        except Exception:
            pass

    # ------------------------------------------------------------ 最近打开与外部修改
    def _load_recent_files(self):
        raw = self.settings.value(KEY_RECENT_FILES, [])
        if isinstance(raw, str):
            raw = [raw] if raw else []
        elif not isinstance(raw, (list, tuple)):
            raw = []
        return [str(x) for x in raw if x][:MAX_RECENT]

    def _remember_recent(self, path):
        self.recent_files = add_recent(self.recent_files, path, MAX_RECENT)
        self.settings.setValue(KEY_RECENT_FILES, self.recent_files)
        self._rebuild_recent_menu()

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
        if not self._confirm_discard():
            return
        self.current_file = None
        self._record_disk_state()
        self._watch_current_file()
        self.editor.clear()
        self._set_dirty(False)
        self._update_title()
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

    def load_path(self, path):
        if getattr(self, "_dirty", False) and not self._confirm_discard():
            return False
        try:
            content = read_text_file(path)
        except Exception as e:
            QMessageBox.critical(self, "打开失败", f"无法读取文件（编码或权限问题）：\n{e}")
            return False
        self.current_file = str(Path(path).resolve())
        self.editor.setPlainText(content)
        self._set_dirty(False)
        self._update_title()
        self._record_disk_state()
        self._watch_current_file()
        self._remember_recent(self.current_file)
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

    # ------------------------------------------------------------ 新建文件夹
    def _selected_tree_path(self):
        try:
            idx = self.file_tree.currentIndex()
            if idx.isValid():
                raw = self.fs_model.filePath(idx)
                if raw:
                    return Path(raw)
        except Exception:
            pass
        return None

    def show_tree_menu(self, pos):
        """文件树右键菜单（仿 VS Code）：新建、重命名、删除、在资源管理器中显示。"""
        root = getattr(self, "folder_root", None)
        if not root:
            return
        idx = self.file_tree.indexAt(pos)
        clicked = None
        if idx.isValid():
            raw = self.fs_model.filePath(idx)
            if raw:
                clicked = Path(raw)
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
        self.recent_files = replace_path_prefix(self.recent_files, old, new)
        self.settings.setValue(KEY_RECENT_FILES, self.recent_files)
        self._rebuild_recent_menu()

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
            idx = self.fs_model.index(str(folder))
            if not idx.isValid():
                return
            ancestors = []
            parent_idx = idx.parent()
            while parent_idx.isValid():
                ancestors.append(parent_idx)
                parent_idx = parent_idx.parent()
            for a in reversed(ancestors):
                self.file_tree.expand(a)
            self.file_tree.setCurrentIndex(idx)
            self.file_tree.scrollTo(idx)
        except Exception:
            pass

    def save_file(self):
        if not self.current_file:
            return self.save_as_file()
        if not self._confirm_overwrite_external(self.current_file):
            return False
        try:
            write_text_file(self.current_file, self.current_text())
        except Exception as e:
            QMessageBox.critical(self, "保存失败", str(e))
            return False
        self._set_dirty(False)
        self._record_disk_state()
        self._watch_current_file()   # os.replace 会替换文件本体，重新挂上监听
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
        # 另存为到当前文件本身时，等同保存，同样要过外部修改的 mtime 二次确认
        if self.current_file and target == self.current_file:
            if not self._confirm_overwrite_external(target):
                return False
        try:
            write_text_file(path, self.current_text())
        except Exception as e:
            QMessageBox.critical(self, "保存失败", str(e))
            return False
        self.current_file = str(Path(path).resolve())
        self._set_dirty(False)
        self._update_title()
        self._record_disk_state()
        self._watch_current_file()
        self._remember_recent(self.current_file)
        self.reveal_in_tree(self.current_file)
        self.statusBar().showMessage(f"已保存 {Path(path).name}", 2500)
        self.render_now()
        return True

    def export_pdf(self):
        path, _ = QFileDialog.getSaveFileName(self, "导出 PDF", "output.pdf", "PDF (*.pdf)")
        if not path:
            return
        if not path.lower().endswith(".pdf"):
            path += ".pdf"
        # 页面是异步渲染的：先记下目标，等预览与 Mermaid / 字体真正就绪再打印
        self._pending_pdf = path
        self._pdf_deadline = time.monotonic() + 15.0
        self._pdf_timer.stop()
        self.statusBar().showMessage("正在生成 PDF …", 0)
        self.render_now(force=True)

    def _poll_pdf_ready(self):
        if not self._pending_pdf:
            return
        if time.monotonic() > self._pdf_deadline:
            self._print_pdf()
            return
        self.preview.page().runJavaScript(
            "window.__nib ? !!window.__nib.renderDone : true",
            self._on_pdf_ready_flag,
        )

    def _on_pdf_ready_flag(self, ready):
        if not self._pending_pdf:
            return
        if ready or time.monotonic() > self._pdf_deadline:
            self._pdf_timer.stop()
            self._print_pdf()
        elif not self._pdf_timer.isActive():
            self._pdf_timer.start(150)

    def _print_pdf(self):
        self._pdf_timer.stop()
        target, self._pending_pdf = self._pending_pdf, None
        if not target:
            return
        layout = QPageLayout(
            QPageSize(QPageSize.PageSizeId.A4),
            QPageLayout.Orientation.Portrait,
            QMarginsF(12, 12, 12, 12),
            QPageLayout.Unit.Millimeter,
        )
        self.preview.page().printToPdf(target, layout)

    def _on_pdf_written(self, path, ok):
        if ok:
            self.statusBar().showMessage(f"已导出 PDF：{Path(path).name}", 4000)
        else:
            self.statusBar().clearMessage()
            QMessageBox.warning(self, "导出失败", f"PDF 写入失败：{path}")

    def export_html(self):
        body, _ = render_markdown(self.current_text())
        path, _ = QFileDialog.getSaveFileName(self, "导出 HTML", "output.html", "HTML (*.html)")
        if not path:
            return
        theme = self.current_theme()
        extra = self.highlight_css_for(self.theme_name)
        try:
            doc = standalone_page_html(body, theme, extra)
        except OSError:
            # libs/ 不完整时退回带 CDN 引用的版本，至少不会导出失败
            doc = page_html(body, theme, self.assets, extra)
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
        self.render_now(force=True)
        added = after - before
        msg = f"新增 {len(added)} 个自定义主题" if added else "主题列表已刷新"
        self.statusBar().showMessage(msg + f"（共 {len(after)} 个自定义）", 3000)

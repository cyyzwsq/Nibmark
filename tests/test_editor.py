# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
"""离屏验证编辑器列表续号、多行前缀 / 缩进与自定义主题解析（不需要 WebEngine 窗口）。"""
import os
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtCore import (  # noqa: E402
    QEvent,
    QFileSystemWatcher,  # noqa: E402
    Qt,
    QTimer,
)
from PyQt6.QtGui import QKeyEvent, QTextCursor  # noqa: E402
from PyQt6.QtWidgets import QApplication, QLineEdit  # noqa: E402

from nibmark.editor import Editor  # noqa: E402 必须先于 QApplication 导入
from nibmark.files import write_text_file  # noqa: E402
from nibmark.window import NibmarkWindow  # noqa: E402


def _return_event():
    return QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Return,
                     Qt.KeyboardModifier.NoModifier)


class EditorBehaviorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.e = Editor(None)
        self.stub = types.SimpleNamespace(editor=self.e, _cursor=self.e.textCursor)
        self.stub._line_prefix = types.MethodType(NibmarkWindow._line_prefix, self.stub)
        self.stub.fmt_ordered_list = types.MethodType(
            NibmarkWindow.fmt_ordered_list, self.stub)
        self.stub.fmt_h2 = types.MethodType(NibmarkWindow.fmt_h2, self.stub)
        self.stub.fmt_quote = types.MethodType(NibmarkWindow.fmt_quote, self.stub)
        self.stub.fmt_paragraph = types.MethodType(NibmarkWindow.fmt_paragraph, self.stub)

    def _cursor_end(self):
        c = self.e.textCursor()
        c.movePosition(QTextCursor.MoveOperation.End)
        self.e.setTextCursor(c)

    def test_ordered_list_auto_increments_on_real_return_key(self):
        self.e.setPlainText("1. 第一项\n2. 第二项")
        self._cursor_end()
        self.e.keyPressEvent(_return_event())
        self.assertEqual(self.e.toPlainText(), "1. 第一项\n2. 第二项\n3. ")

    def test_bullet_and_quote_continuation_and_empty_exit(self):
        self.e.setPlainText("- 苹果")
        self._cursor_end()
        self.e.keyPressEvent(_return_event())
        self.assertEqual(self.e.toPlainText(), "- 苹果\n- ")
        self.e.keyPressEvent(_return_event())  # 空列表项回车退出
        self.assertEqual(self.e.toPlainText(), "- 苹果\n")

        self.e.setPlainText("> 引用")
        self._cursor_end()
        self.e.keyPressEvent(_return_event())
        self.assertEqual(self.e.toPlainText(), "> 引用\n> ")

    def test_enter_in_middle_of_item_splits_tail_without_duplicating(self):
        text = "1. 第一项\n2. 第二项"
        self.e.setPlainText(text)
        # 放在第 2 行「第」字前面
        second_start = len("1. 第一项") + 1
        c = self.e.textCursor()
        c.setPosition(second_start + 4)
        self.e.setTextCursor(c)
        self.e.keyPressEvent(_return_event())
        self.assertEqual(self.e.toPlainText(), "1. 第一项\n2. 第\n3. 二项")

    def test_multiline_format_commands_keep_line_breaks(self):
        self.e.setPlainText("a\nb\nc")
        self.e.selectAll()
        self.stub.fmt_h2()
        self.assertEqual(self.e.toPlainText(), "## a\n## b\n## c")

        self.e.selectAll()
        self.stub.fmt_h2()  # 再按一次取消前缀
        self.assertEqual(self.e.toPlainText(), "a\nb\nc")

        self.e.selectAll()
        self.stub.fmt_ordered_list()
        self.assertEqual(self.e.toPlainText(), "1. a\n2. b\n3. c")

        self.e.selectAll()
        self.stub.fmt_quote()
        self.assertEqual(self.e.toPlainText(), "> a\n> b\n> c")

    def test_indent_and_unindent_selected_lines(self):
        self.e.setPlainText("a\n  b\nc")
        self.e.selectAll()
        self.assertTrue(self.e._indent_selected_lines(4))
        self.assertEqual(self.e.toPlainText(), "    a\n      b\n    c")
        self.assertTrue(self.e._indent_selected_lines(-4))
        self.assertEqual(self.e.toPlainText(), "a\n  b\nc")

    def test_tab_key_indents_multiline_selection(self):
        # selectedText() 用 U+2029 分段，之前用 "\n" 判断导致整个选区被替换成一个 Tab
        self.e.setPlainText("a\nb")
        self.e.selectAll()
        self.e.keyPressEvent(QKeyEvent(
            QEvent.Type.KeyPress, Qt.Key.Key_Tab, Qt.KeyboardModifier.NoModifier, "\t"))
        self.assertEqual(self.e.toPlainText(), "    a\n    b")
        self.e.selectAll()
        self.e.keyPressEvent(QKeyEvent(
            QEvent.Type.KeyPress, Qt.Key.Key_Backtab, Qt.KeyboardModifier.ShiftModifier))
        self.assertEqual(self.e.toPlainText(), "a\nb")

    def test_ordered_list_toggles_off_when_pressed_again(self):
        self.e.setPlainText("a\nb")
        self.e.selectAll()
        self.stub.fmt_ordered_list()
        self.assertEqual(self.e.toPlainText(), "1. a\n2. b")
        self.e.selectAll()
        self.stub.fmt_ordered_list()
        self.assertEqual(self.e.toPlainText(), "a\nb")

    def test_paragraph_format_strips_prefix_on_every_selected_line(self):
        self.e.setPlainText("## a\n## b\n普通")
        self.e.selectAll()
        self.stub.fmt_paragraph()
        self.assertEqual(self.e.toPlainText(), "a\nb\n普通")

    def test_prefix_goes_after_leading_indent(self):
        self.e.setPlainText("  a\n    b")
        self.e.selectAll()
        self.stub.fmt_h2()
        self.assertEqual(self.e.toPlainText(), "  ## a\n    ## b")
        self.e.selectAll()
        self.stub.fmt_h2()
        self.assertEqual(self.e.toPlainText(), "  a\n    b")

    def test_ordered_list_prefix_keeps_indent(self):
        self.e.setPlainText("  a\n  b")
        self.e.selectAll()
        self.stub.fmt_ordered_list()
        self.assertEqual(self.e.toPlainText(), "  1. a\n  2. b")

    def test_fmt_link_selects_only_url_placeholder(self):
        stub = types.SimpleNamespace(editor=self.e, _cursor=self.e.textCursor)
        NibmarkWindow.fmt_link(stub)
        self.assertEqual(self.e.toPlainText(), "[链接文字](https://)")
        self.assertEqual(self.e.textCursor().selectedText(), "https://")


class ReplaceLogicTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def _replace_one(self, editor_text, needle, replacement, select_text, case=False):
        from PyQt6.QtWidgets import QCheckBox
        editor = Editor(None)
        editor.setPlainText(editor_text)
        find_edit = QLineEdit(needle)
        replace_edit = QLineEdit(replacement)
        case_box = QCheckBox()
        case_box.setChecked(case)

        cur = editor.textCursor()
        idx = editor_text.index(select_text)
        cur.setPosition(idx)
        cur.setPosition(idx + len(select_text), QTextCursor.MoveMode.KeepAnchor)
        editor.setTextCursor(cur)

        stub = types.SimpleNamespace(
            find_edit=find_edit, replace_edit=replace_edit, case_box=case_box,
            editor=editor,
        )
        stub._cursor = editor.textCursor
        stub._find = lambda backward=False: True
        NibmarkWindow.replace_one(stub)
        return editor.toPlainText()

    def test_replace_one_case_insensitive_matches_different_case(self):
        got = self._replace_one("Foo and foo", "foo", "bar", "Foo", case=False)
        self.assertEqual(got, "bar and foo")

    def test_replace_one_case_sensitive_does_not_replace_wrong_case(self):
        got = self._replace_one("Foo and foo", "foo", "bar", "Foo", case=True)
        self.assertEqual(got, "Foo and foo")


class CustomThemeParsingTests(unittest.TestCase):
    def test_accent_and_rgb_background_parsed(self):
        t = NibmarkWindow._make_custom_theme(
            "t", ":root{--accent:#a78bfa} body{background-color:rgb(30, 30, 30);color:#eeeeee;}")
        self.assertEqual(t["accent"], "#a78bfa")
        self.assertTrue(t["dark"])

    def test_css_variable_fallback_when_body_has_no_color(self):
        t = NibmarkWindow._make_custom_theme(
            "t", ":root{--bg-color:#0d1117;--text-color:#c9d1d9;--accent:#58a6ff;}")
        self.assertEqual(t["bg"], "#0d1117")
        self.assertEqual(t["fg"], "#c9d1d9")
        self.assertEqual(t["accent"], "#58a6ff")
        self.assertTrue(t["dark"])


class ExternalChangeGuardTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.p = Path(tempfile.mkdtemp()) / "note.md"
        write_text_file(self.p, "初始内容")
        self.watcher = QFileSystemWatcher()
        self.reload_calls = []

        def fake_reload():
            self.reload_calls.append(True)

        self.stub = types.SimpleNamespace(
            current_file=str(self.p), _disk_mtime=self.p.stat().st_mtime_ns,
            _dirty=False, _fs_watcher=self.watcher,
            _reload_from_disk=fake_reload,
        )

    def tearDown(self):
        self.watcher.removePaths(self.watcher.files())

    def test_overwrite_guard_allows_save_when_mtime_unchanged(self):
        fn = NibmarkWindow._confirm_overwrite_external
        with patch("nibmark.window.QMessageBox.question") as q:
            self.assertTrue(fn(self.stub, str(self.p)))
            q.assert_not_called()

    def test_overwrite_guard_asks_and_respects_cancel(self):
        from PyQt6.QtWidgets import QMessageBox
        # 模拟外部程序改了文件
        self.p.write_bytes("外部改动".encode("utf-8"))
        import os as _os
        _os.utime(self.p, ns=(self._disk_mtime_ns() + 10_000_000,) * 2)
        fn = NibmarkWindow._confirm_overwrite_external
        with patch("nibmark.window.QMessageBox.question",
                   return_value=QMessageBox.StandardButton.Cancel):
            self.assertFalse(fn(self.stub, str(self.p)))
        with patch("nibmark.window.QMessageBox.question",
                   return_value=QMessageBox.StandardButton.Save):
            self.assertTrue(fn(self.stub, str(self.p)))

    def _disk_mtime_ns(self):
        return self.stub._disk_mtime

    def test_clean_buffer_auto_reloads_on_external_mtime_change(self):
        # 模拟原子替换文件（会触发 QFileSystemWatcher 移除原监听路径）
        tmp = self.p.with_suffix(".tmp")
        tmp.write_text("外部新版本", encoding="utf-8")
        import os as _os
        _os.replace(tmp, self.p)
        _os.utime(self.p, ns=(self._disk_mtime_ns() + 10_000_000,) * 2)

        # 监听父目录；即使监听被清空，检查后也会重新挂上
        NibmarkWindow._check_external_change(self.stub)
        self.assertEqual(self.reload_calls, [True])
        self.assertIn(str(self.p.parent), self.watcher.directories())


class PreviewLinkRoutingTests(unittest.TestCase):
    def test_external_link_with_fragment_goes_to_browser(self):
        from nibmark.findtools import classify_preview_link
        self.assertEqual(
            classify_preview_link("https", True, False, True, ""), ("external", ""))

    def test_in_page_anchor_scrolls(self):
        from nibmark.findtools import classify_preview_link
        self.assertEqual(classify_preview_link("", True, False, True, ""), ("anchor", ""))

    def test_local_doc_link_opens_in_editor(self):
        from nibmark.findtools import classify_preview_link
        p = Path(tempfile.mkdtemp()) / "note.md"
        p.write_text("# x", encoding="utf-8")
        self.assertEqual(
            classify_preview_link("file", False, True, True, str(p)), ("open_doc", str(p)))

    def test_missing_local_doc_is_blocked(self):
        from nibmark.findtools import classify_preview_link
        missing = str(Path(tempfile.mkdtemp()) / "gone.md")
        self.assertEqual(
            classify_preview_link("file", False, True, True, missing), ("block", ""))

    def test_internal_reload_allowed_but_javascript_blocked(self):
        from nibmark.findtools import classify_preview_link
        self.assertEqual(classify_preview_link("about", False, False, False, ""), ("allow", ""))
        self.assertEqual(
            classify_preview_link("javascript", False, False, True, ""), ("block", ""))


class FindRegexTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_plain_search_matches_case_insensitively(self):
        from nibmark.findtools import build_find_regex
        rx = build_find_regex("hello", case_sensitive=False)
        self.assertTrue(rx.match("say HELLO").hasMatch())

    def test_whole_word_respects_boundaries(self):
        from nibmark.findtools import build_find_regex
        rx = build_find_regex("cat", whole_word=True)
        self.assertTrue(rx.match("a cat here").hasMatch())
        self.assertFalse(rx.match("category").hasMatch())

    def test_invalid_regex_returns_none(self):
        from nibmark.findtools import build_find_regex
        self.assertIsNone(build_find_regex("(unclosed", use_regex=True))
        self.assertIsNone(build_find_regex(""))

    def test_expand_replacement_handles_groups_and_out_of_range(self):
        from nibmark.findtools import expand_replacement
        groups = ["full", "A", "B"]
        self.assertEqual(expand_replacement(r"\2-\1", groups), "B-A")
        self.assertEqual(expand_replacement(r"\9", groups), r"\9")

    def test_replacement_for_only_expands_in_regex_mode(self):
        from nibmark.findtools import build_find_regex, replacement_for
        rx = build_find_regex(r"(\w+)-(\w+)", use_regex=True)
        self.assertEqual(replacement_for(rx, "foo-bar", r"\2_\1", True), "bar_foo")
        self.assertEqual(replacement_for(rx, "foo-bar", r"\2_\1", False), r"\2_\1")

    def test_selection_is_full_match(self):
        from nibmark.findtools import build_find_regex, selection_is_full_match
        e = Editor(None)
        e.setPlainText("foo bar")
        rx = build_find_regex("foo")
        cur = e.textCursor()
        cur.setPosition(0)
        cur.setPosition(3, QTextCursor.MoveMode.KeepAnchor)
        self.assertTrue(selection_is_full_match(cur, rx))
        cur.setPosition(4, QTextCursor.MoveMode.KeepAnchor)
        self.assertFalse(selection_is_full_match(cur, rx))


class StatusTargetTests(unittest.TestCase):
    class _Label:
        def __init__(self):
            self.text = ""
            self.tip = ""

        def setText(self, text):
            self.text = text

        def setToolTip(self, tip):
            self.tip = tip

    def _refresh(self, target, text):
        from nibmark.window import NibmarkWindow
        w = types.SimpleNamespace(
            target_words=target, status_label=self._Label(),
            theme_label=self._Label(), assets={"offline": True},
            current_theme=lambda: {"label": "Default"})
        NibmarkWindow._refresh_status(w, text)
        return w

    def test_target_progress_in_status(self):
        w = self._refresh(1000, "字" * 250)
        self.assertIn("250 / 1,000 字 · 25%", w.status_label.text)
        self.assertIn("写作目标", w.status_label.tip)

    def test_without_target_keeps_minutes(self):
        w = self._refresh(0, "字" * 800)
        self.assertIn("800 字", w.status_label.text)
        self.assertIn("分钟", w.status_label.text)
        self.assertNotIn("/", w.status_label.text)


class AutosaveTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def _make_window(self):
        """只造自动保存需要的字段，不启动 WebEngine 主窗口。"""
        settings = types.SimpleNamespace(value=lambda k, d=None: d)
        w = types.SimpleNamespace(_dirty=True, settings=settings,
                                  _autosave_timer=QTimer(),
                                  statusBar=lambda: types.SimpleNamespace(
                                      showMessage=lambda *a, **k: None))
        w._set_dirty = lambda v: setattr(w, "_dirty", v)
        w._record_disk_state = lambda: None
        w._watch_current_file = lambda: None
        w.current_text = lambda: "新内容"
        return w

    def test_load_autosave_seconds_valid_and_invalid(self):
        w = types.SimpleNamespace(settings=types.SimpleNamespace(
            value=lambda k, d=None: "60"))
        self.assertEqual(NibmarkWindow._load_autosave_seconds(w), 60)
        w.settings = types.SimpleNamespace(value=lambda k, d=None: "abc")
        self.assertEqual(NibmarkWindow._load_autosave_seconds(w), 30)
        w.settings = types.SimpleNamespace(value=lambda k, d=None: "-5")
        self.assertEqual(NibmarkWindow._load_autosave_seconds(w), 0)

    def test_apply_interval_starts_and_stops(self):
        w = types.SimpleNamespace(_autosave_timer=QTimer(), autosave_seconds=0)
        NibmarkWindow._apply_autosave_interval(w)
        self.assertFalse(w._autosave_timer.isActive())
        w.autosave_seconds = 30
        NibmarkWindow._apply_autosave_interval(w)
        self.assertTrue(w._autosave_timer.isActive())
        self.assertEqual(w._autosave_timer.interval(), 30000)
        w._autosave_timer.stop()

    def test_tick_writes_dirty_document_silently(self):
        p = Path(tempfile.mkdtemp()) / "note.md"
        write_text_file(p, "旧内容")
        w = self._make_window()
        w.current_file = str(p)
        w._disk_mtime = p.stat().st_mtime_ns
        self.calls = []
        w._records = []

        def record():
            self.calls.append("record")

        w._record_disk_state = record
        w._set_dirty = lambda v: setattr(w, "_dirty", v)
        w.statusBar = lambda: types.SimpleNamespace(
            showMessage=lambda *a, **k: self.calls.append(a[0]))
        NibmarkWindow._autosave_tick(w)
        self.assertEqual(p.read_text(encoding="utf-8"), "新内容")
        self.assertFalse(w._dirty)

    def test_tick_skips_when_external_modification_detected(self):
        p = Path(tempfile.mkdtemp()) / "note.md"
        write_text_file(p, "旧内容")
        w = self._make_window()
        w.current_file = str(p)
        w._disk_mtime = p.stat().st_mtime_ns - 1
        messages = []
        w.statusBar = lambda: types.SimpleNamespace(
            showMessage=lambda *a, **k: messages.append(a[0]))
        NibmarkWindow._autosave_tick(w)
        self.assertEqual(p.read_text(encoding="utf-8"), "旧内容")
        self.assertTrue(w._dirty)
        self.assertIn("跳过", messages[0])

    def test_settings_dialog_autosave_roundtrip(self):
        from nibmark.settings_dialog import SettingsDialog
        dlg = SettingsDialog(None, autosave=0)
        self.assertEqual(dlg.autosave_seconds(), 0)
        dlg.autosave_check.setChecked(True)
        dlg.autosave_spin.setValue(45)
        self.assertEqual(dlg.autosave_seconds(), 45)
        dlg._reset()
        self.assertEqual(dlg.autosave_seconds(), 30)

    def test_settings_dialog_target_words_roundtrip(self):
        from nibmark.settings_dialog import SettingsDialog
        dlg = SettingsDialog(None, target_words=1500)
        self.assertEqual(dlg.editor_settings()["target_words"], 1500)
        dlg.target_spin.setValue(0)
        self.assertEqual(dlg.editor_settings()["target_words"], 0)
        dlg._reset()
        self.assertEqual(dlg.editor_settings()["target_words"], 0)

    def test_settings_dialog_appearance_roundtrip(self):
        from nibmark.settings_dialog import SettingsDialog
        themes = [("default", "默认", "内置主题"), ("nord", "Nord", "内置主题"),
                  ("极客黑", "极客黑", "用户主题")]
        dlg = SettingsDialog(None, theme="极客黑", themes=themes,
                             preview_width=980)
        appearance = dlg.appearance_settings()
        self.assertEqual(appearance["theme"], "极客黑")
        self.assertEqual(appearance["preview_width"], 980)
        # 主题名直接显示，不再拼「·自定义」；来源改由分组标题表达
        self.assertEqual(dlg.theme_combo.currentText(), "极客黑")
        labels = [dlg.theme_combo.itemText(i)
                  for i in range(dlg.theme_combo.count())]
        self.assertIn("— 用户主题 —", labels)
        self.assertIn("980", dlg.width_note.text())

        idx = dlg.width_combo.findData(0)
        dlg.width_combo.setCurrentIndex(idx)
        self.assertEqual(dlg.appearance_settings()["preview_width"], 0)
        self.assertIn("铺满", dlg.width_note.text())

        dlg._reset()
        appearance = dlg.appearance_settings()
        self.assertEqual(appearance["theme"], "default")
        self.assertEqual(appearance["preview_width"], 820)

    def test_settings_dialog_keeps_unknown_width(self):
        from nibmark.settings_dialog import SettingsDialog
        dlg = SettingsDialog(None, preview_width=720)
        self.assertEqual(dlg.appearance_settings()["preview_width"], 720)
        self.assertIn("720", dlg.width_combo.currentText())


class _FakeBar:
    def __init__(self, maximum=200, value=0):
        self._min = 0
        self._max = maximum
        self._value = value

    def minimum(self):
        return self._min

    def maximum(self):
        return self._max

    def value(self):
        return self._value

    def setValue(self, v):
        self._value = v


class SyncScrollTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_load_sync_scroll_defaults_true_and_parses_false(self):
        w = types.SimpleNamespace(settings=types.SimpleNamespace(
            value=lambda k, d=None: d))
        self.assertTrue(NibmarkWindow._load_sync_scroll(w))
        w.settings = types.SimpleNamespace(value=lambda k, d=None: "false")
        self.assertFalse(NibmarkWindow._load_sync_scroll(w))

    def test_editor_scroll_pushes_ratio_to_preview(self):
        bar = _FakeBar(200, 100)
        editor = types.SimpleNamespace(verticalScrollBar=lambda: bar)
        js_calls = []

        class Page:
            def __init__(self):
                self.calls = js_calls

            def runJavaScript(self, js):
                self.calls.append(js)

        page = Page()
        w = types.SimpleNamespace(
            sync_scroll=True, _page_ready=True, editor=editor, _sync_guard=0.0,
            preview=types.SimpleNamespace(page=lambda: page))
        NibmarkWindow._push_scroll_to_preview(w)
        self.assertEqual(len(js_calls), 1)
        self.assertIn("scrollToRatio(0.5", js_calls[0])

    def test_preview_scroll_sets_editor_position_with_guard(self):
        bar = _FakeBar(200, 0)
        editor = types.SimpleNamespace(verticalScrollBar=lambda: bar)
        w = types.SimpleNamespace(
            sync_scroll=True, _page_ready=True, editor=editor, _sync_guard=0.0)
        NibmarkWindow._on_preview_scrolled(w, 0.25)
        self.assertEqual(bar.value(), 50)
        # 防回环窗口内忽略后续回传
        NibmarkWindow._on_preview_scrolled(w, 0.9)
        self.assertEqual(bar.value(), 50)

    def test_disabled_sync_scroll_does_nothing(self):
        bar = _FakeBar(200, 0)
        editor = types.SimpleNamespace(verticalScrollBar=lambda: bar)
        w = types.SimpleNamespace(
            sync_scroll=False, _page_ready=True, editor=editor, _sync_guard=0.0)
        NibmarkWindow._on_preview_scrolled(w, 0.5)
        self.assertEqual(bar.value(), 0)

    def test_preview_page_exposes_scroll_helpers(self):
        from nibmark.render import page_html
        html = page_html("<p>x</p>", {
            "bg": "#fff", "fg": "#000", "sub": "#666", "line": "#ddd",
            "accent": "#06f", "code_bg": "#eee", "code_fg": "#111",
            "quote_border": "#ccc", "quote_fg": "#444", "th_bg": "#f5f5f5",
            "mermaid_bg": "#fafafa", "dark": False, "pyg": "default", "label": "t",
        }, {"katex_css": "k.css", "katex_js": "k.js", "mermaid_js": "m.js"})
        for needle in ("scrollToRatio", "scrollRatio", "__nib_scroll:"):
            self.assertIn(needle, html)


class GutterAndSpacingTests(unittest.TestCase):
    """行号栏只占左侧留白，行距是块格式，都不能改文本或把文档标脏。"""

    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.e = Editor(None)

    def test_gutter_margin_follows_visibility(self):
        self.assertGreater(self.e.line_number_area_width(), 0)
        self.assertEqual(self.e.viewportMargins().left(),
                         self.e.line_number_area_width())
        self.e.set_line_numbers_visible(False)
        self.assertEqual(self.e.line_number_area_width(), 0)
        self.assertEqual(self.e.viewportMargins().left(), 0)
        self.e.set_line_numbers_visible(True)
        self.assertEqual(self.e.viewportMargins().left(),
                         self.e.line_number_area_width())

    def test_gutter_widens_for_more_digits(self):
        self.e.setPlainText("a")
        narrow = self.e.line_number_area_width()
        self.e.setPlainText("\n".join("a" for _ in range(1200)))
        self.assertGreater(self.e.line_number_area_width(), narrow)

    def test_line_spacing_set_without_touching_text(self):
        self.e.setPlainText("第一行\n第二行")
        fmt = self.e.document().firstBlock().blockFormat()
        self.assertEqual(int(round(fmt.lineHeight())), Editor.LINE_SPACING)
        self.assertEqual(self.e.toPlainText(), "第一行\n第二行")
        self.assertFalse(self.e.document().isModified())

    def test_clear_keeps_line_spacing(self):
        self.e.setPlainText("正文")
        self.e.clear()
        fmt = self.e.document().firstBlock().blockFormat()
        self.assertEqual(int(round(fmt.lineHeight())), Editor.LINE_SPACING)

    def test_centered_column_adds_symmetric_insets(self):
        self.e.resize(1400, 600)
        self.e.set_centered(False)
        gutter = self.e.viewportMargins().left()
        self.e.set_centered(True)
        left = self.e.viewportMargins().left()
        right = self.e.viewportMargins().right()
        self.assertGreater(left, gutter)
        self.assertEqual(right, left - gutter)
        self.assertLessEqual(1400 - left - right, Editor.MAX_TEXT_WIDTH + 2)

    def test_narrow_editor_is_not_centered(self):
        self.e.resize(760, 600)
        self.e.set_centered(True)
        self.assertEqual(self.e.viewportMargins().right(), 0)
        self.assertEqual(self.e.viewportMargins().left(),
                         self.e.line_number_area_width())

    def test_current_line_band_and_find_highlights_coexist(self):
        from PyQt6.QtWidgets import QTextEdit
        self.e.setPlainText("第一行\n第二行")
        hit = QTextEdit.ExtraSelection()
        hit.cursor = QTextCursor(self.e.document())
        stub = types.SimpleNamespace(editor=self.e, _find_selections=[hit],
                                     _band_color=self.e.line_band_color(),
                                     line_numbers=True)
        NibmarkWindow._refresh_extra_selections(stub)
        self.assertEqual(len(self.e.extraSelections()), 2)
        stub.line_numbers = False
        NibmarkWindow._refresh_extra_selections(stub)
        self.assertEqual(len(self.e.extraSelections()), 1)


if __name__ == "__main__":
    unittest.main()

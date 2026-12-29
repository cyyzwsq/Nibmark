# -*- coding: utf-8 -*-
"""会话状态、草稿快照与崩溃日志的纯逻辑测试（不需要 Qt 窗口）。"""
import datetime
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from nibmark import errors, recovery, session


class FakeStore:
    """QSettings 的最小替身：只需要 value / setValue / sync。"""

    def __init__(self, values=None):
        self.values = dict(values or {})
        self.synced = 0

    def value(self, key, default=None):
        return self.values.get(key, default)

    def setValue(self, key, value):          # noqa: N802 (对齐 QSettings)
        self.values[key] = value

    def sync(self):
        self.synced += 1


class SessionTests(unittest.TestCase):
    def test_read_session_defaults(self):
        state = session.read_session(FakeStore())
        self.assertIsNone(state.file)
        self.assertIsNone(state.folder)
        self.assertEqual((state.cursor, state.scroll), (0, 0))

    def test_write_then_read_roundtrip(self):
        store = FakeStore()
        session.write_session(store, session.SessionState(
            file="D:/notes/a.md", folder="D:/notes", cursor=42, scroll=120))
        self.assertEqual(store.synced, 1)
        state = session.read_session(store)
        self.assertEqual(state.file, "D:/notes/a.md")
        self.assertEqual(state.folder, "D:/notes")
        self.assertEqual((state.cursor, state.scroll), (42, 120))

    def test_invalid_numbers_fall_back(self):
        store = FakeStore({"session/cursor": "x", "session/scroll": None})
        state = session.read_session(store)
        self.assertEqual((state.cursor, state.scroll), (0, 0))

    def test_choose_startup_prefers_existing_file(self):
        state = session.SessionState(file="a.md", folder="dir")
        kind, target = session.choose_startup(
            state, is_file=lambda p: True, is_dir=lambda p: True)
        self.assertEqual((kind, target), ("file", "a.md"))

    def test_choose_startup_falls_back_to_folder_then_welcome(self):
        state = session.SessionState(file="gone.md", folder="dir")
        kind, target = session.choose_startup(
            state, is_file=lambda p: False, is_dir=lambda p: True)
        self.assertEqual((kind, target), ("folder", "dir"))

        kind, target = session.choose_startup(
            state, is_file=lambda p: False, is_dir=lambda p: False)
        self.assertEqual((kind, target), ("welcome", None))
        self.assertEqual(session.choose_startup(None), ("welcome", None))

    def test_first_run_flag(self):
        store = FakeStore()
        self.assertTrue(session.is_first_run(store))
        session.mark_started(store)
        self.assertFalse(session.is_first_run(store))
        self.assertFalse(session.is_first_run(FakeStore({"session/started": "true"})))


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.folder = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def test_save_load_and_clear(self):
        recovery.save_draft("# 草稿\n内容", "D:/notes/a.md", 7, folder=self.folder)
        self.assertTrue((self.folder / recovery.DRAFT_TEXT).is_file())
        text, meta = recovery.load_draft(self.folder)
        self.assertEqual(text, "# 草稿\n内容")
        self.assertEqual(meta["path"], "D:/notes/a.md")
        self.assertEqual(meta["cursor"], 7)
        self.assertIsInstance(meta["saved_at"], float)

        recovery.clear_draft(self.folder)
        self.assertIsNone(recovery.load_draft(self.folder))

    def test_corrupt_meta_returns_none(self):
        (self.folder / recovery.DRAFT_TEXT).write_text("x", encoding="utf-8")
        (self.folder / recovery.DRAFT_META).write_text("{broken", encoding="utf-8")
        self.assertIsNone(recovery.load_draft(self.folder))

    def test_should_offer_recovery_rules(self):
        self.assertFalse(recovery.should_offer_recovery("   ", None))
        self.assertFalse(recovery.should_offer_recovery("", "disk"))
        self.assertTrue(recovery.should_offer_recovery("草稿", None))
        self.assertFalse(recovery.should_offer_recovery("一样的", "一样的"))
        self.assertTrue(recovery.should_offer_recovery("改过的", "原来"))

    def test_summary_and_cursor(self):
        name, when = recovery.draft_summary(
            {"path": "D:/notes/a.md", "saved_at": 0})
        self.assertEqual(name, "a.md")
        self.assertTrue(when)
        name, _ = recovery.draft_summary({})
        self.assertEqual(name, "未命名文档")
        self.assertEqual(recovery.draft_cursor({"cursor": "12"}), 12)
        self.assertEqual(recovery.draft_cursor({"cursor": "bad"}), 0)


class ErrorLogTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.folder = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def test_write_log_creates_daily_file_with_header(self):
        moment = datetime.datetime(2026, 12, 29, 10, 30, 0)
        try:
            raise ValueError("样例错误")
        except ValueError:
            import sys
            text = errors.format_exception(*sys.exc_info())
        path = errors.write_log(text, when=moment, folder=self.folder)
        self.assertEqual(path.name, "nibmark-20261229.log")
        content = path.read_text(encoding="utf-8")
        self.assertIn("[2026-12-29 10:30:00]", content)
        self.assertIn("ValueError: 样例错误", content)
        self.assertIn("Traceback", content)

    def test_install_excepthook_logs_and_notifies(self):
        seen = []
        previous = sys.excepthook
        try:
            sys.excepthook = lambda *args: None      # 避免默认处理器把回溯打到测试输出
            hook = errors.install_excepthook(notify=seen.append)
            try:
                raise RuntimeError("boom")
            except RuntimeError:
                exc_type, exc, tb = sys.exc_info()
            writer = Mock(return_value=Path("nibmark-test.log"))
            with patch.object(errors, "write_log", writer):
                hook(exc_type, exc, tb)
            writer.assert_called_once()
            self.assertIn("RuntimeError: boom", writer.call_args.args[0])
            self.assertEqual(len(seen), 1)
            self.assertIn("RuntimeError: boom", seen[0])

            # 重复安装只更新回调，不叠加日志与弹窗
            again = errors.install_excepthook(notify=None)
            self.assertIs(again, hook)
            self.assertIsNone(hook.notify)
        finally:
            sys.excepthook = previous


if __name__ == "__main__":
    unittest.main()

# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
"""自定义快捷键：键位表的存取、合并、冲突检测与对话框构造。"""
import os
import sys
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PyQt6.QtCore import QSettings  # noqa: E402

from nibmark import shortcuts  # noqa: E402


class FakeSettings:
    """只实现用到的两个方法，QSettings 在测试里留一份内存副本。"""

    def __init__(self, values=None):
        self.values = dict(values or {})

    def value(self, key, default=None):
        return self.values.get(key, default)

    def setValue(self, key, value):            # noqa: N802
        self.values[key] = value

    def sync(self):
        pass


class PortableTests(unittest.TestCase):
    def test_normalizes_case_and_order(self):
        self.assertEqual(shortcuts.portable("ctrl+shift+s"), "Ctrl+Shift+S")

    def test_empty_means_unbound(self):
        self.assertEqual(shortcuts.portable(""), "")
        self.assertEqual(shortcuts.portable("   "), "")
        self.assertEqual(shortcuts.portable(None), "")

    def test_function_keys_pass_through(self):
        self.assertEqual(shortcuts.portable("f7"), "F7")


class ParseTests(unittest.TestCase):
    def test_round_trip(self):
        data = {"fmt_bold": "Ctrl+B", "open_find": "Ctrl+F"}
        self.assertEqual(shortcuts.parse(shortcuts.dump(data)), data)

    def test_broken_json_is_empty(self):
        self.assertEqual(shortcuts.parse("{not json"), {})
        self.assertEqual(shortcuts.parse(""), {})
        self.assertEqual(shortcuts.parse(None), {})

    def test_non_dict_and_bad_values_dropped(self):
        self.assertEqual(shortcuts.parse('["a", "b"]'), {})
        self.assertEqual(shortcuts.parse('{"a": 1, "b": "Ctrl+B", "": "Ctrl+C"}'),
                         {"b": "Ctrl+B"})

    def test_dict_input_accepted(self):
        self.assertEqual(shortcuts.parse({"x": "ctrl+n"}), {"x": "Ctrl+N"})


class ResolveTests(unittest.TestCase):
    def setUp(self):
        self.defaults = {"new_file": "Ctrl+N", "fmt_bold": "Ctrl+B"}

    def test_override_wins(self):
        got = shortcuts.resolved(self.defaults, {"new_file": "Ctrl+Alt+N"})
        self.assertEqual(got["new_file"], "Ctrl+Alt+N")
        self.assertEqual(got["fmt_bold"], "Ctrl+B")

    def test_unknown_id_ignored(self):
        got = shortcuts.resolved(self.defaults, {"ghost": "Ctrl+Q"})
        self.assertEqual(set(got), set(self.defaults))

    def test_unbound_stays_unbound(self):
        got = shortcuts.resolved(self.defaults, {"fmt_bold": ""})
        self.assertEqual(got["fmt_bold"], "")

    def test_does_not_mutate_defaults(self):
        shortcuts.resolved(self.defaults, {"new_file": "Ctrl+Alt+N"})
        self.assertEqual(self.defaults["new_file"], "Ctrl+N")


class ConflictTests(unittest.TestCase):
    def test_no_conflict(self):
        self.assertEqual(shortcuts.conflicts({"a": "Ctrl+A", "b": "Ctrl+B"}), [])

    def test_same_sequence_reported(self):
        found = shortcuts.conflicts({"a": "Ctrl+A", "b": "ctrl+a", "c": ""})
        self.assertEqual(len(found), 1)
        seq, ids = found[0]
        self.assertEqual(seq, "Ctrl+A")
        self.assertEqual(sorted(ids), ["a", "b"])

    def test_describe_uses_labels(self):
        text = shortcuts.describe({"a": "Ctrl+A", "b": "Ctrl+A"},
                                  {"a": "保存", "b": "打开"})
        self.assertIn("Ctrl+A", text)
        self.assertIn("保存", text)
        self.assertIn("打开", text)


class SaveLoadTests(unittest.TestCase):
    def test_save_then_load(self):
        settings = FakeSettings()
        shortcuts.save(settings, {"fmt_bold": "Ctrl+Alt+B"})
        self.assertEqual(shortcuts.load(settings), {"fmt_bold": "Ctrl+Alt+B"})

    def test_load_without_key_is_empty(self):
        self.assertEqual(shortcuts.load(FakeSettings()), {})


class QSettingsRoundTripTests(unittest.TestCase):
    def test_real_qsettings_survives(self):
        settings = QSettings(QSettings.Format.IniFormat,
                             QSettings.Scope.UserScope, "NibmarkTest", "Shortcuts")
        shortcuts.save(settings, {"new_file": "Ctrl+Alt+N", "fmt_bold": ""})
        self.assertEqual(shortcuts.load(settings), {"new_file": "Ctrl+Alt+N",
                                                    "fmt_bold": ""})


class DialogTests(unittest.TestCase):
    def setUp(self):
        from PyQt6.QtWidgets import QApplication
        self._app = QApplication.instance() or QApplication([])

    def rows(self):
        return [("new_file", "新建", "Ctrl+N", "Ctrl+N"),
                ("fmt_bold", "加粗", "Ctrl+B", "Ctrl+Alt+B")]

    def test_only_changed_rows_returned(self):
        from nibmark.shortcuts_dialog import ShortcutsDialog
        dlg = ShortcutsDialog(None, self.rows())
        self.assertEqual(dlg.mapping(), {"fmt_bold": "Ctrl+Alt+B"})
        dlg.close()

    def test_clearing_a_binding_is_kept_as_unbound(self):
        from nibmark.shortcuts_dialog import ShortcutsDialog
        dlg = ShortcutsDialog(None, self.rows())
        dlg._editors["new_file"].setText("")
        self.assertEqual(dlg.mapping()["new_file"], "")
        dlg.close()

    def test_reset_restores_defaults(self):
        from nibmark.shortcuts_dialog import ShortcutsDialog
        dlg = ShortcutsDialog(None, self.rows())
        dlg._reset_all()
        self.assertEqual(dlg.mapping(), {})
        dlg.close()

    def test_conflict_text_lists_both(self):
        from nibmark.shortcuts_dialog import ShortcutsDialog
        dlg = ShortcutsDialog(None, self.rows())
        dlg._editors["new_file"].setText("ctrl+alt+b")
        self.assertIn("Ctrl+Alt+B", dlg.conflicts_text())
        self.assertIn("加粗", dlg.conflicts_text())
        dlg.close()

    def test_filter_hides_non_matching_rows(self):
        from nibmark.shortcuts_dialog import ShortcutsDialog
        dlg = ShortcutsDialog(None, self.rows())
        dlg.filter.setText("加粗")
        hidden = [dlg.table.isRowHidden(r) for r in range(dlg.table.rowCount())]
        self.assertEqual(hidden, [True, False])
        dlg.close()


if __name__ == "__main__":
    unittest.main()

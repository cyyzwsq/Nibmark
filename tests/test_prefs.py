# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
"""设置导出/导入：类型整理、结构校验、未知键忽略、坏值报错。"""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PyQt6.QtCore import QSettings  # noqa: E402

from nibmark import prefs  # noqa: E402
from nibmark.config import (  # noqa: E402
    KEY_AUTO_SAVE,
    KEY_FONT_SIZE,
    KEY_IMAGE_COMPRESS,
    KEY_PDF_PAPER,
    KEY_PREVIEW_WIDTH,
    KEY_THEME,
    KEY_ZOOM,
)


class PrefsCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.ini = Path(self._tmp.name) / "settings.ini"
        self.settings = QSettings(str(self.ini), QSettings.Format.IniFormat)

    def tearDown(self):
        self.settings.sync()
        self._tmp.cleanup()


class CollectDumpTests(PrefsCase):
    def test_round_trip_keeps_known_keys(self):
        self.settings.setValue(KEY_THEME, "nord")
        self.settings.setValue(KEY_FONT_SIZE, 13)
        self.settings.setValue(KEY_ZOOM, 1.25)
        self.settings.setValue(KEY_IMAGE_COMPRESS, True)
        self.settings.setValue(KEY_PDF_PAPER, "A5")
        self.settings.sync()

        text = prefs.dump(self.settings)
        self.assertIn('"format": "nibmark-prefs"', text)
        values = prefs.parse(text)
        self.assertEqual(values[KEY_THEME], "nord")
        self.assertEqual(values[KEY_FONT_SIZE], 13)
        self.assertAlmostEqual(values[KEY_ZOOM], 1.25)
        self.assertIs(values[KEY_IMAGE_COMPRESS], True)
        self.assertEqual(values[KEY_PDF_PAPER], "A5")

    def test_unset_keys_are_skipped(self):
        values = prefs.collect(self.settings)
        self.assertEqual(values, {})

    def test_string_booleans_are_normalised(self):
        self.settings.setValue(KEY_IMAGE_COMPRESS, "true")
        self.settings.setValue(KEY_AUTO_SAVE, "45")
        self.settings.sync()
        values = prefs.collect(self.settings)
        self.assertIs(values[KEY_IMAGE_COMPRESS], True)
        self.assertEqual(values[KEY_AUTO_SAVE], 45)

    def test_numeric_strings_become_numbers(self):
        self.settings.setValue(KEY_PREVIEW_WIDTH, "980")
        self.settings.sync()
        self.assertEqual(prefs.collect(self.settings)[KEY_PREVIEW_WIDTH], 980)


class ParseTests(unittest.TestCase):
    def payload(self, **values):
        return json.dumps({"format": "nibmark-prefs", "version": 1, "values": values})

    def test_unknown_keys_are_dropped(self):
        values = prefs.parse(self.payload(theme="nord", **{"不是设置": 1}))
        self.assertEqual(list(values), [KEY_THEME])

    def test_broken_json_raises(self):
        with self.assertRaises(ValueError):
            prefs.parse("{不是 JSON")

    def test_missing_values_raises(self):
        with self.assertRaises(ValueError):
            prefs.parse(json.dumps({"format": "nibmark-prefs"}))

    def test_foreign_format_raises(self):
        with self.assertRaises(ValueError):
            prefs.parse(json.dumps({"format": "别的东西", "values": {}}))

    def test_future_version_raises(self):
        with self.assertRaises(ValueError):
            prefs.parse(json.dumps(
                {"format": "nibmark-prefs", "version": 99, "values": {}}))

    def test_non_numeric_int_raises(self):
        with self.assertRaises(ValueError):
            prefs.parse(self.payload(**{KEY_FONT_SIZE: "大"}))

    def test_bad_boolean_raises(self):
        with self.assertRaises(ValueError):
            prefs.parse(self.payload(**{KEY_IMAGE_COMPRESS: "也许"}))


class ApplyTests(PrefsCase):
    def test_apply_writes_and_reports(self):
        values = {KEY_THEME: "dracula", KEY_FONT_SIZE: 12}
        written = prefs.apply(self.settings, values)
        self.assertEqual(sorted(written), sorted(values))
        self.assertEqual(self.settings.value(KEY_THEME), "dracula")
        self.assertEqual(int(self.settings.value(KEY_FONT_SIZE)), 12)

    def test_apply_ignores_unknown_keys(self):
        written = prefs.apply(self.settings, {"不是设置": 1})
        self.assertEqual(written, [])

    def test_summary_mentions_count(self):
        text = prefs.summary({KEY_THEME: "x", KEY_FONT_SIZE: 11, KEY_ZOOM: 1.0,
                              KEY_PREVIEW_WIDTH: 820, KEY_AUTO_SAVE: 30})
        self.assertIn("5 项", text)
        self.assertIn("主题", text)


if __name__ == "__main__":
    unittest.main()

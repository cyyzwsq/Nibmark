# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
"""PDF 导出选项：纸张 / 方向 / 边距 → QPageLayout，外加主题分组。"""
import os
import types
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtGui import QPageLayout, QPageSize  # noqa: E402
from PyQt6.QtWidgets import QApplication  # noqa: E402

from nibmark.pdf_dialog import DEFAULT_OPTIONS, build_layout  # noqa: E402
from nibmark.themes import THEME_ORDER, THEMES  # noqa: E402
from nibmark.window import NibmarkWindow  # noqa: E402


class BuildLayoutTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_defaults_match_dialog_defaults(self):
        self.assertEqual(DEFAULT_OPTIONS["paper"], "A4")
        self.assertFalse(DEFAULT_OPTIONS["landscape"])
        self.assertEqual(DEFAULT_OPTIONS["margin"], 12)

    def test_portrait_orientation(self):
        layout = build_layout("A4", False, 12)
        self.assertEqual(layout.orientation(), QPageLayout.Orientation.Portrait)

    def test_landscape_orientation(self):
        layout = build_layout("A4", True, 12)
        self.assertEqual(layout.orientation(), QPageLayout.Orientation.Landscape)

    def test_margins_in_millimeters(self):
        layout = build_layout("A5", False, 20)
        margins = layout.margins(QPageLayout.Unit.Millimeter)
        self.assertAlmostEqual(margins.left(), 20.0, places=1)

    def test_unknown_paper_falls_back_to_a4(self):
        layout = build_layout("不存在", False, 12)
        size = layout.pageSize().size(QPageSize.Unit.Millimeter)
        self.assertAlmostEqual(size.width(), 210.0, places=0)

    def test_margin_clamped(self):
        layout = build_layout("A4", False, -5)
        margins = layout.margins(QPageLayout.Unit.Millimeter)
        self.assertGreaterEqual(margins.left(), 0.0)
        layout = build_layout("A4", False, 999)
        margins = layout.margins(QPageLayout.Unit.Millimeter)
        self.assertLessEqual(margins.left(), 40.0)

    def test_bad_margin_type_falls_back(self):
        layout = build_layout("A4", False, "abc")
        self.assertAlmostEqual(
            layout.margins(QPageLayout.Unit.Millimeter).left(), 12.0, places=1)


class ThemeGroupingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def _stub(self, custom):
        """custom: {key: "bundled"|"user"}"""
        stub = types.SimpleNamespace(
            custom_themes={key: {"label": key} for key in custom},
            custom_origin=dict(custom),
        )
        stub.theme_groups = types.MethodType(NibmarkWindow.theme_groups, stub)
        stub._theme_label = types.MethodType(NibmarkWindow._theme_label, stub)
        stub.theme_group_title = types.MethodType(NibmarkWindow.theme_group_title, stub)
        return stub

    def test_builtin_group_keeps_declared_order(self):
        stub = self._stub({})
        groups = stub.theme_groups()
        self.assertEqual(groups[0][0], "内置主题")
        self.assertEqual(groups[0][1], list(THEME_ORDER))
        self.assertEqual(len(groups), 1)

    def test_shipped_and_user_themes_are_separated(self):
        stub = self._stub({"随包甲": "bundled", "我的乙": "user"})
        groups = dict(stub.theme_groups())
        self.assertEqual(groups["随包样式"], ["随包甲"])
        self.assertEqual(groups["我的主题"], ["我的乙"])

    def test_group_title_labels(self):
        stub = self._stub({"b": "bundled", "u": "user"})
        self.assertEqual(stub.theme_group_title("default"), "内置主题")
        self.assertEqual(stub.theme_group_title("b"), "随包样式")
        self.assertEqual(stub.theme_group_title("u"), "我的主题")

    def test_builtin_theme_not_listed_as_custom(self):
        stub = self._stub({})
        self.assertEqual(stub._theme_label(next(iter(THEMES))),
                         THEMES[next(iter(THEMES))]["label"])


if __name__ == "__main__":
    unittest.main()

# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
import unittest
from pathlib import Path

from nibmark.treeinfo import matches, normalize_needle, relative_crumb


class MatchesTest(unittest.TestCase):
    def test_empty_needle_matches_everything(self):
        self.assertTrue(matches("readme.md", ""))
        self.assertTrue(matches("readme.md", "   "))

    def test_substring_case_insensitive(self):
        self.assertTrue(matches("Chapter-One.md", "one"))
        self.assertTrue(matches("chapter-one.md", "CHAPTER"))

    def test_non_match(self):
        self.assertFalse(matches("readme.md", "changelog"))

    def test_normalize_trims(self):
        self.assertEqual(normalize_needle("  Abc "), "abc")


class RelativeCrumbTest(unittest.TestCase):
    def test_nested_path(self):
        root = Path("/docs")
        shown, full = relative_crumb(Path("/docs/guide/setup.md"), root)
        self.assertEqual(shown, "guide › setup.md")
        self.assertEqual(full, "guide › setup.md")

    def test_outside_root(self):
        shown, full = relative_crumb(Path("/other/a.md"), Path("/docs"))
        self.assertIsNone(shown)
        self.assertIsNone(full)

    def test_root_itself(self):
        self.assertEqual(relative_crumb(Path("/docs"), Path("/docs")), (None, None))

    def test_deep_path_keeps_tail(self):
        root = Path("/docs")
        path = Path("/docs/a/b/c/d/e.md")
        shown, full = relative_crumb(path, root)
        self.assertEqual(shown, "… › d › e.md")
        self.assertEqual(full, "a › b › c › d › e.md")

    def test_max_parts_respected(self):
        root = Path("/docs")
        path = Path("/docs/a/b/c/d/e.md")
        shown, _ = relative_crumb(path, root, max_parts=5)
        self.assertEqual(shown, "a › b › c › d › e.md")

    def test_empty_inputs(self):
        self.assertEqual(relative_crumb("", Path("/docs")), (None, None))
        self.assertEqual(relative_crumb(Path("/docs/a.md"), ""), (None, None))

    def test_windows_style_parts(self):
        shown, _ = relative_crumb(r"C:\work\notes\a.md", r"C:\work")
        self.assertEqual(shown, "notes › a.md")


if __name__ == "__main__":
    unittest.main()

# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
import tempfile
import unittest
from pathlib import Path

from nibmark.refcheck import missing_images


class MissingImagesTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / "img").mkdir()
        (self.root / "img" / "ok.png").write_bytes(b"png")

    def tearDown(self):
        self.tmp.cleanup()

    def test_existing_image_is_not_reported(self):
        md = "![图](img/ok.png)"
        self.assertEqual(missing_images(md, self.root), [])

    def test_missing_image_reports_line_and_path(self):
        md = "第一行\n\n![图](img/no.png)\n"
        self.assertEqual(missing_images(md, self.root), [(3, "img/no.png")])

    def test_remote_and_data_images_are_skipped(self):
        md = ("![a](https://example.com/a.png)\n"
              "![b](data:image/png;base64,AAAA)\n")
        self.assertEqual(missing_images(md, self.root), [])

    def test_fenced_code_is_skipped(self):
        md = "```md\n![图](img/no.png)\n```\n![图](img/ok.png)"
        self.assertEqual(missing_images(md, self.root), [])

    def test_angle_path_with_space(self):
        md = "![图](<img/my pic.png>)"
        self.assertEqual(missing_images(md, self.root), [(1, "img/my pic.png")])

    def test_reference_style_image(self):
        md = "![图][pic]\n\n[pic]: img/no.png"
        self.assertEqual(missing_images(md, self.root), [(1, "img/no.png")])

    def test_relative_path_without_base_is_ignored(self):
        self.assertEqual(missing_images("![图](img/no.png)", None), [])

    def test_same_path_twice_on_one_line_reports_once(self):
        md = "![a](img/no.png) ![b](img/no.png)"
        self.assertEqual(missing_images(md, self.root), [(1, "img/no.png")])

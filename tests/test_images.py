# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
"""图片落盘策略：存放位置、文件名、链接形式。"""
import os
import tempfile
import unittest
from pathlib import Path

from nibmark.images import (
    MODE_CUSTOM,
    MODE_DOC_ASSETS,
    MODE_DOC_FOLDER,
    NAMING_ORIGINAL,
    NAMING_TIME,
    NAMING_UUID,
    absolute_link,
    copy_file,
    link_for,
    save_bytes,
    target_dir,
    unique_name,
)


class TargetDirTests(unittest.TestCase):
    def setUp(self):
        self.doc = Path(tempfile.mkdtemp()) / "note.md"

    def test_doc_assets_is_sibling_assets_dir(self):
        self.assertEqual(target_dir(self.doc, MODE_DOC_ASSETS, ""),
                         self.doc.parent / "assets")

    def test_doc_folder_uses_stem(self):
        self.assertEqual(target_dir(self.doc, MODE_DOC_FOLDER, ""),
                         self.doc.parent / "note.assets")

    def test_custom_dir_expands_variables(self):
        os.environ["NIBMARK_TEST_ROOT"] = str(self.doc.parent / "pics")
        try:
            got = target_dir(self.doc, MODE_CUSTOM, "%NIBMARK_TEST_ROOT%/md")
        finally:
            del os.environ["NIBMARK_TEST_ROOT"]
        self.assertEqual(got, self.doc.parent / "pics" / "md")

    def test_custom_dir_blank_falls_back_to_assets(self):
        self.assertEqual(target_dir(self.doc, MODE_CUSTOM, "  "),
                         self.doc.parent / "assets")


class UniqueNameTests(unittest.TestCase):
    def setUp(self):
        self.folder = Path(tempfile.mkdtemp())

    def test_uuid_name_has_prefix_and_ext(self):
        name = unique_name(self.folder, NAMING_UUID, ".png")
        self.assertTrue(name.startswith("img_"))
        self.assertTrue(name.endswith(".png"))

    def test_time_name_matches_pattern(self):
        name = unique_name(self.folder, NAMING_TIME, "png")
        self.assertRegex(name, r"^img_\d{8}_\d{6}\.png$")

    def test_original_name_is_kept(self):
        self.assertEqual(unique_name(self.folder, NAMING_ORIGINAL, ".jpg", "photo.jpg"),
                         "photo.jpg")

    def test_original_name_without_source_falls_back(self):
        self.assertTrue(unique_name(self.folder, NAMING_ORIGINAL, ".png").startswith("img_"))

    def test_collision_appends_counter(self):
        (self.folder / "img_x.png").write_bytes(b"x")
        self.assertEqual(unique_name(self.folder, NAMING_ORIGINAL, ".png", "img_x.png"),
                         "img_x_1.png")


class LinkAndSaveTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.doc = self.root / "sub" / "note.md"
        self.doc.parent.mkdir()

    def test_link_is_relative_posix(self):
        img = self.doc.parent / "assets" / "a.png"
        self.assertEqual(link_for(img, self.doc), "assets/a.png")

    def test_link_cross_drive_falls_back_to_absolute(self):
        drives = [d for d in ("C:", "D:", "E:") if Path(d + "\\").exists()]
        if len(drives) < 2:
            self.skipTest("需要两个盘符才能验证跨盘路径")
        other = Path(drives[-1] + "\\nibmark-test") / "a.png"
        # 根路径形式 /D:/x.png：浏览器不会把它当成 scheme，预览里能正常显示
        link = link_for(other, self.doc)
        self.assertTrue(link.startswith("/" + drives[-1]), link)

    def test_absolute_link_is_root_prefixed_and_percent_encoded(self):
        link = absolute_link("D:/中文 目录/a b.png")
        self.assertEqual(link, "/D:/%E4%B8%AD%E6%96%87%20%E7%9B%AE%E5%BD%95/a%20b.png")

    def test_cross_drive_link_resolves_to_local_file_in_preview(self):
        from PyQt6.QtCore import QUrl
        base = QUrl.fromLocalFile("C:/notes/")
        resolved = base.resolved(QUrl("/D:/中文 目录/a b.png"))
        self.assertTrue(resolved.isLocalFile())
        self.assertEqual(resolved.toLocalFile().replace("\\", "/"), "D:/中文 目录/a b.png")

    def test_save_bytes_writes_file_and_returns_link(self):
        path, link = save_bytes(b"png-bytes", ".png", self.doc, MODE_DOC_ASSETS, "", NAMING_UUID)
        self.assertTrue(path.is_file())
        self.assertEqual(path.read_bytes(), b"png-bytes")
        self.assertEqual(link, f"assets/{path.name}")

    def test_copy_file_in_target_dir_is_not_duplicated(self):
        folder = self.doc.parent / "assets"
        folder.mkdir()
        src = folder / "keep.png"
        src.write_bytes(b"x")
        path, link = copy_file(src, self.doc, MODE_DOC_ASSETS, "", NAMING_ORIGINAL)
        self.assertEqual(path, src)
        self.assertEqual(link, "assets/keep.png")
        self.assertEqual(len(list(folder.iterdir())), 1)

    def test_copy_file_copies_content(self):
        src = self.root / "src.png"
        src.write_bytes(b"abc")
        path, link = copy_file(src, self.doc, MODE_DOC_FOLDER, "", NAMING_ORIGINAL)
        self.assertEqual(path.parent.name, "note.assets")
        self.assertEqual(path.read_bytes(), b"abc")
        self.assertTrue(link.startswith("note.assets/"))


if __name__ == "__main__":
    unittest.main()

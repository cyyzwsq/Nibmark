# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
"""文本读写：BOM、编码回退、原子写入。"""
import tempfile
import unittest
from pathlib import Path

from nibmark.files import (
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


class RecentListTests(unittest.TestCase):
    def test_add_recent_moves_to_front_and_dedupes(self):
        got = add_recent([r"D:\a.md", r"D:\b.md"], r"D:\b.md", limit=10)
        self.assertEqual(got, [r"D:\b.md", r"D:\a.md"])

    def test_add_recent_respects_limit(self):
        items = [f"p{i}.md" for i in range(10)]
        got = add_recent(items, "new.md", limit=10)
        self.assertEqual(len(got), 10)
        self.assertEqual(got[0], "new.md")
        self.assertNotIn("p9.md", got)

    def test_add_recent_normalizes_relative_paths(self):
        got = add_recent([r"sub\a.md"], r".\sub\a.md", limit=10)
        self.assertEqual(len(got), 1)


class LivePathsTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.file = self.root / "a.md"
        self.file.write_text("# a", encoding="utf-8")
        self.folder = self.root / "notes"
        self.folder.mkdir()

    def test_keeps_order_and_drops_missing(self):
        missing = str(self.root / "gone.md")
        got = live_paths([str(self.file), missing], check_dir=False)
        self.assertEqual(got, [str(self.file)])

    def test_check_dir_only_keeps_folders(self):
        got = live_paths([str(self.root), str(self.file)], check_dir=True)
        self.assertEqual(got, [str(self.root)])

    def test_empty_and_junk_input(self):
        self.assertEqual(live_paths(None), [])
        self.assertEqual(live_paths(["", "\0bad"]), [])


class ReadTextTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())

    def _write_bytes(self, data):
        p = self.root / "a.md"
        p.write_bytes(data)
        return p

    def test_utf8_without_bom(self):
        p = self._write_bytes("# 标题".encode("utf-8"))
        self.assertEqual(read_text_file(p), "# 标题")

    def test_utf8_bom_stripped_so_heading_not_broken(self):
        p = self._write_bytes(b"\xef\xbb\xbf" + "# 标题".encode("utf-8"))
        self.assertEqual(read_text_file(p), "# 标题")

    def test_utf16_le_bom(self):
        p = self._write_bytes("# 标题".encode("utf-16"))  # utf-16 编码自带 BOM
        self.assertEqual(read_text_file(p), "# 标题")

    def test_gbk_fallback_without_replacement_chars(self):
        text = "中文笔记：正文内容"
        p = self._write_bytes(text.encode("gbk"))
        got = read_text_file(p)
        self.assertEqual(got, text)
        self.assertNotIn("\ufffd", got)

    def test_undecodable_binary_raises_instead_of_mojibake(self):
        # 含大量无效序列的字节，UTF-8 与 GB18030 都解不开
        p = self._write_bytes(b"\x81\x30\xff\xfe\xfe\x80\x81")
        with self.assertRaises(UnicodeDecodeError):
            read_text_file(p)


class AtomicWriteTests(unittest.TestCase):
    def test_write_and_overwrite_utf8_no_leftover_tmp(self):
        root = Path(tempfile.mkdtemp())
        p = root / "note.md"
        write_text_file(p, "第一版\n")
        self.assertEqual(read_text_file(p), "第一版\n")
        self.assertEqual(p.read_bytes(), "第一版\n".encode("utf-8"))
        write_text_file(p, "第二版")
        self.assertEqual(read_text_file(p), "第二版")
        self.assertEqual(list(root.iterdir()), [p])


class FolderCreationTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())

    def test_valid_chinese_and_spaced_names(self):
        self.assertEqual(validate_folder_name("笔记"), "")
        self.assertEqual(validate_folder_name(" 新 文件夹 "), "")
        self.assertEqual(validate_folder_name("v1.2-beta_测试"), "")

    def test_invalid_names_are_rejected_with_reason(self):
        for bad in ("", "   ", ".", "..", "a/b", "a\\b", "a:b", "a*b", "a?b",
                    "a|b", "a<b", 'a"b', "结尾.", "结尾 .", "x" * 256):
            self.assertNotEqual(validate_folder_name(bad), "", f"{bad!r} 应被拒绝")
        self.assertEqual(validate_folder_name(" 首尾空白 "), "")

    def test_windows_reserved_names_rejected(self):
        for bad in ("CON", "nul", "PRN", "COM1", "lpt9", "con.notes"):
            self.assertNotEqual(validate_folder_name(bad), "", f"{bad!r} 应被拒绝")

    def test_create_folder_makes_real_directory(self):
        target = create_folder(self.root, "新目录")
        self.assertTrue(target.is_dir())
        self.assertEqual(target.parent, self.root)

    def test_create_folder_existing_raises_file_exists(self):
        create_folder(self.root, "重复")
        with self.assertRaises(FileExistsError):
            create_folder(self.root, "重复")

    def test_create_folder_invalid_name_raises_value_error(self):
        with self.assertRaises(ValueError):
            create_folder(self.root, "a/b")

    def test_resolve_parent_uses_clicked_folder_or_file_dir_or_root(self):
        sub = self.root / "子目录"
        sub.mkdir()
        f = self.root / "note.md"
        f.write_text("# x", encoding="utf-8")
        self.assertEqual(resolve_new_folder_parent(self.root, sub), sub)
        self.assertEqual(resolve_new_folder_parent(self.root, f), self.root)
        self.assertEqual(resolve_new_folder_parent(self.root, None), self.root)
        self.assertIsNone(resolve_new_folder_parent(None, None))


class DocFileTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())

    def test_normalize_doc_name_appends_default_suffix(self):
        self.assertEqual(normalize_doc_name("笔记"), "笔记.md")
        self.assertEqual(normalize_doc_name("笔记.txt"), "笔记.txt")
        self.assertEqual(normalize_doc_name(" 笔记 "), "笔记.md")

    def test_normalize_doc_name_rejects_invalid(self):
        for bad in ("", "  ", "a/b", "CON", "结尾."):
            with self.assertRaises(ValueError):
                normalize_doc_name(bad)

    def test_create_doc_file_writes_empty_and_refuses_existing(self):
        p = create_doc_file(self.root, "新笔记")
        self.assertTrue(p.is_file())
        self.assertEqual(p.read_text(encoding="utf-8"), "")
        with self.assertRaises(FileExistsError):
            create_doc_file(self.root, "新笔记.md")

    def test_rename_file_keeps_suffix(self):
        f = self.root / "旧.md"
        f.write_text("x", encoding="utf-8")
        new = rename_entry(f, "新名字")
        self.assertEqual(new.name, "新名字.md")
        self.assertTrue(new.is_file())
        self.assertFalse(f.exists())

    def test_rename_file_to_existing_raises(self):
        (self.root / "a.md").write_text("a", encoding="utf-8")
        (self.root / "b.md").write_text("b", encoding="utf-8")
        with self.assertRaises(FileExistsError):
            rename_entry(self.root / "a.md", "b")

    def test_rename_folder_and_invalid_name(self):
        d = self.root / "文件夹"
        d.mkdir()
        new = rename_entry(d, "改名")
        self.assertEqual(new, self.root / "改名")
        with self.assertRaises(ValueError):
            rename_entry(new, "a/b")

    def test_path_helpers_handle_prefix_and_children(self):
        self.assertTrue(path_is_within(r"D:\root\a.md", r"D:\root"))
        self.assertFalse(path_is_within(r"D:\root2\a.md", r"D:\root"))
        self.assertFalse(path_is_within("", r"D:\root"))
        items = [r"D:\root\a.md", r"D:\root\sub\b.md", r"D:\other\c.md"]
        self.assertEqual(
            replace_path_prefix(items, r"D:\root", r"D:\new"),
            [r"D:\new\a.md", r"D:\new\sub\b.md", r"D:\other\c.md"])
        self.assertEqual(
            remove_path_prefix(items, r"D:\root"),
            [r"D:\other\c.md"])


class DropPathsTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())

    def test_all_documents_accepted(self):
        md = self.root / "a.md"
        txt = self.root / "b.txt"
        md.write_text("a", encoding="utf-8")
        txt.write_text("b", encoding="utf-8")
        got = doc_paths_from_drop([str(md), str(txt)])
        self.assertEqual(got, [md, txt])

    def test_mixed_with_image_rejected(self):
        md = self.root / "a.md"
        png = self.root / "p.png"
        md.write_text("a", encoding="utf-8")
        png.write_bytes(b"x")
        self.assertEqual(doc_paths_from_drop([str(md), str(png)]), [])

    def test_empty_or_missing_returns_empty(self):
        self.assertEqual(doc_paths_from_drop([]), [])
        self.assertEqual(doc_paths_from_drop([str(self.root / "gone.md")]), [])
        self.assertEqual(doc_paths_from_drop([None, ""]), [])


if __name__ == "__main__":
    unittest.main()

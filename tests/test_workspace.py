# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
import tempfile
import unittest
from pathlib import Path

from nibmark.workspace import load_workspace, save_workspace


class WorkspaceTests(unittest.TestCase):
    def test_save_and_load_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "project.nibmark-workspace.json"
            save_workspace(path, ["D:/notes", "D:/archive"], "D:/archive")
            roots, active = load_workspace(path)
            self.assertEqual(roots, [str(Path("D:/notes")),
                                     str(Path("D:/archive"))])
            self.assertEqual(active, str(Path("D:/archive")))

    def test_invalid_version_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "bad.json"
            path.write_text('{"version": 2, "roots": []}',
                            encoding="utf-8")
            with self.assertRaises(ValueError):
                load_workspace(path)

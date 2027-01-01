# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
import unittest
from pathlib import Path

from PyQt6.QtCore import Qt

from nibmark.window_manager import WindowManager


class FakeWindow:
    def __init__(self, scope, paths=()):
        self.session_scope = scope
        self.paths = list(paths)
        self.opened = []

    def open_file_paths(self):
        return self.paths

    def open_startup_target(self, target):
        self.opened.append(target)

    def windowState(self):
        return Qt.WindowState.WindowActive

    def setWindowState(self, _state):
        pass

    def show(self):
        pass

    def raise_(self):
        pass

    def activateWindow(self):
        pass


class DeletedRegistry:
    def setValue(self, _key, _value):
        raise RuntimeError("wrapped C/C++ object has been deleted")

    def sync(self):
        pass


class FreshRegistry:
    def __init__(self):
        self.values = {}
        self.synced = False

    def setValue(self, key, value):
        self.values[key] = value

    def sync(self):
        self.synced = True


class WindowManagerLookupTests(unittest.TestCase):
    def test_find_window_for_file_uses_public_open_file_paths(self):
        manager = WindowManager.__new__(WindowManager)
        manager._windows = [
            FakeWindow("main", [str(Path("D:/notes/a.md").resolve())]),
            FakeWindow("other", [str(Path("D:/notes/b.md").resolve())]),
        ]
        found = manager.find_window_for_file("D:/notes/b.md")
        self.assertEqual(found.session_scope, "other")

    def test_exclude_ignores_source_window(self):
        manager = WindowManager.__new__(WindowManager)
        source = FakeWindow("main", [str(Path("D:/notes/a.md").resolve())])
        manager._windows = [source]
        self.assertIsNone(manager.find_window_for_file(
            "D:/notes/a.md", source))

    def test_handoff_targets_owner_window(self):
        manager = WindowManager.__new__(WindowManager)
        source = FakeWindow("main")
        owner = FakeWindow("other", [str(Path("D:/notes/a.md").resolve())])
        manager._windows = [source, owner]
        manager.handoff(str(Path("D:/notes/a.md").resolve()), source)
        self.assertEqual(owner.opened,
                         [str(Path("D:/notes/a.md").resolve())])
        self.assertEqual(source.opened, [])


class WindowManagerRegistryTests(unittest.TestCase):
    def test_persist_recovers_deleted_qsettings_wrapper(self):
        manager = WindowManager.__new__(WindowManager)
        manager._registry = DeletedRegistry()
        manager._registry_key = "window_registry/scopes"
        manager._windows = [FakeWindow("main")]
        fresh = FreshRegistry()
        manager._new_registry = lambda: fresh

        manager.persist_scopes()

        self.assertIn("main", fresh.values["window_registry/scopes"])
        self.assertTrue(fresh.synced)

    def test_handoff_without_owner_uses_source_window(self):
        manager = WindowManager.__new__(WindowManager)
        source = FakeWindow("main")
        manager._windows = [source]
        target = str(Path("D:/notes/a.md").resolve())
        manager.handoff(target, source)
        self.assertEqual(source.opened, [target])

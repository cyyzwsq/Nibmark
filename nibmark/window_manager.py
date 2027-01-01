# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
"""多窗口生命周期、同文件定位与第二进程参数分发。"""
import json
import uuid
from pathlib import Path

from PyQt6.QtCore import QObject, QSettings, Qt

from .config import SETTINGS_APP, SETTINGS_ORG


class WindowManager(QObject):
    def __init__(self, app, window_factory):
        super().__init__(app)
        self._app = app
        self._factory = window_factory
        self._windows = []
        self._registry = QSettings(SETTINGS_ORG, SETTINGS_APP)
        self._registry_key = "window_registry/scopes"
        self._closing = False
        app.aboutToQuit.connect(self._about_to_quit)

    @staticmethod
    def _new_registry():
        return QSettings(SETTINGS_ORG, SETTINGS_APP)

    def _registry_call(self, method, *args):
        try:
            return getattr(self._registry, method)(*args)
        except RuntimeError:
            # Qt can invalidate a QSettings wrapper during application shutdown.
            self._registry = self._new_registry()
            return getattr(self._registry, method)(*args)

    def _about_to_quit(self):
        self._closing = True
        self.persist_scopes()

    def persisted_scopes(self):
        try:
            raw = json.loads(str(self._registry_call(
                "value", self._registry_key, "[]")))
            return [str(x) for x in raw if x] if isinstance(raw, list) else []
        except (TypeError, ValueError):
            return []

    def persist_scopes(self):
        scopes = [win.session_scope for win in self._windows
                  if getattr(win, "session_scope", None)]
        self._registry_call(
            "setValue", self._registry_key,
            json.dumps(scopes, ensure_ascii=False))
        self._registry_call("sync")

    def new_window(self, restore_session=False, session_scope=None):
        scope = session_scope or uuid.uuid4().hex
        win = self._factory(restore_session=restore_session,
                            session_scope=scope)
        self._windows.append(win)

        def removed(*_):
            if win in self._windows:
                self._windows.remove(win)
            if not self._closing:
                self.persist_scopes()

        win.destroyed.connect(removed)
        win.show()
        self.persist_scopes()
        return win

    def restore_main(self):
        return self.new_window(restore_session=True, session_scope="main")

    def restore_previous(self):
        scopes = self.persisted_scopes()
        for scope in scopes:
            if scope != "main":
                self.new_window(restore_session=True, session_scope=scope)

    def find_window_for_file(self, path, exclude=None):
        target = str(Path(path).resolve())
        for win in self._windows:
            if win is exclude:
                continue
            for opened in win.open_file_paths():
                if opened == target:
                    return win
        return None

    @staticmethod
    def _raise_window(win):
        state = win.windowState()
        win.setWindowState(state & ~Qt.WindowState.WindowMinimized
                           | Qt.WindowState.WindowActive)
        win.show()
        win.raise_()
        win.activateWindow()

    def handoff(self, target, source):
        if not target:
            self._raise_window(source)
            return
        owner = self.find_window_for_file(target, source)
        if owner is not None:
            owner.open_startup_target(target)
            self._raise_window(owner)
            return
        source.open_startup_target(target)
        self._raise_window(source)

# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
"""会话状态：上次打开的文件、文件夹与光标位置，用于下次启动恢复。

只依赖一个提供 value() / setValue() / sync() 的存储对象（QSettings 或测试替身），
不导入 Qt，方便单独测试。
"""
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

KEY_LAST_FILE = "session/last_file"
KEY_LAST_FOLDER = "session/last_folder"
KEY_CURSOR = "session/cursor"
KEY_SCROLL = "session/scroll"
KEY_STARTED = "session/started"


class ScopedStore:
    """把会话键隔离到单个窗口，其他偏好仍共享全局 QSettings。"""

    def __init__(self, store, scope):
        self._store = store
        self._prefix = f"windows/{scope}/"
        self._scope = scope

    def value(self, key, default=None):
        raw = self._store.value(self._prefix + key, None)
        if raw is None and self._scope == "main":
            raw = self._store.value(key, default)
        return default if raw is None else raw

    def setValue(self, key, value):  # noqa: N802
        self._store.setValue(self._prefix + key, value)

    def sync(self):
        self._store.sync()


@dataclass
class SessionState:
    file: Optional[str] = None
    folder: Optional[str] = None
    cursor: int = 0
    scroll: int = 0
    tabs: list = None
    active: Optional[str] = None
    workspace: list = None
    workspace_file: Optional[str] = None


def _text(value):
    text = "" if value is None else str(value).strip()
    return text or None


def _to_int(value, default=0):
    try:
        return max(0, int(value))
    except (TypeError, ValueError):
        return default


def read_session(store) -> SessionState:
    tabs = []
    try:
        raw_tabs = json.loads(str(store.value("session/tabs", "[]")))
        if isinstance(raw_tabs, list):
            tabs = [str(x) if isinstance(x, str) else x
                    for x in raw_tabs if x]
    except (TypeError, ValueError):
        tabs = []
    workspace = []
    try:
        raw_workspace = json.loads(str(store.value("session/workspace", "[]")))
        if isinstance(raw_workspace, list):
            workspace = [str(x) for x in raw_workspace if x]
    except (TypeError, ValueError):
        workspace = []
    return SessionState(
        file=_text(store.value(KEY_LAST_FILE, "")),
        folder=_text(store.value(KEY_LAST_FOLDER, "")),
        cursor=_to_int(store.value(KEY_CURSOR, 0)),
        scroll=_to_int(store.value(KEY_SCROLL, 0)),
        tabs=tabs,
        active=_text(store.value("session/active", "")),
        workspace=workspace,
        workspace_file=_text(store.value("session/workspace_file", "")),
    )


def write_session(store, state: SessionState):
    store.setValue(KEY_LAST_FILE, state.file or "")
    store.setValue(KEY_LAST_FOLDER, state.folder or "")
    store.setValue(KEY_CURSOR, int(state.cursor))
    store.setValue(KEY_SCROLL, int(state.scroll))
    store.setValue("session/tabs", json.dumps(state.tabs or [],
                                             ensure_ascii=False))
    store.setValue("session/active", state.active or "")
    store.setValue("session/workspace", json.dumps(state.workspace or [],
                                                   ensure_ascii=False))
    store.setValue("session/workspace_file", state.workspace_file or "")
    store.sync()


def choose_startup(session=None, is_file=None, is_dir=None):
    """决定启动时恢复什么：('file', 路径) / ('folder', 路径) / ('welcome', None)。"""
    is_file = is_file or (lambda p: Path(p).is_file())
    is_dir = is_dir or (lambda p: Path(p).is_dir())
    if session is not None and session.file and is_file(session.file):
        return ("file", session.file)
    if session is not None and session.folder and is_dir(session.folder):
        return ("folder", session.folder)
    return ("welcome", None)


def is_first_run(store) -> bool:
    raw = store.value(KEY_STARTED, False)
    if isinstance(raw, bool):
        return not raw
    return str(raw).strip().lower() in ("", "false", "0", "no", "off")


def mark_started(store):
    store.setValue(KEY_STARTED, True)
    store.sync()

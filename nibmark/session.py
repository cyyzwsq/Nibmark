# -*- coding: utf-8 -*-
"""会话状态：上次打开的文件、文件夹与光标位置，用于下次启动恢复。

只依赖一个提供 value() / setValue() / sync() 的存储对象（QSettings 或测试替身），
不导入 Qt，方便单独测试。
"""
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

KEY_LAST_FILE = "session/last_file"
KEY_LAST_FOLDER = "session/last_folder"
KEY_CURSOR = "session/cursor"
KEY_SCROLL = "session/scroll"
KEY_STARTED = "session/started"


@dataclass
class SessionState:
    file: Optional[str] = None
    folder: Optional[str] = None
    cursor: int = 0
    scroll: int = 0


def _text(value):
    text = "" if value is None else str(value).strip()
    return text or None


def _to_int(value, default=0):
    try:
        return max(0, int(value))
    except (TypeError, ValueError):
        return default


def read_session(store) -> SessionState:
    return SessionState(
        file=_text(store.value(KEY_LAST_FILE, "")),
        folder=_text(store.value(KEY_LAST_FOLDER, "")),
        cursor=_to_int(store.value(KEY_CURSOR, 0)),
        scroll=_to_int(store.value(KEY_SCROLL, 0)),
    )


def write_session(store, state: SessionState):
    store.setValue(KEY_LAST_FILE, state.file or "")
    store.setValue(KEY_LAST_FOLDER, state.folder or "")
    store.setValue(KEY_CURSOR, int(state.cursor))
    store.setValue(KEY_SCROLL, int(state.scroll))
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

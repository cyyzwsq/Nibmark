# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
"""日志与未捕获异常兜底。

窗口版 exe 没有控制台，异常默认既看不见也留不下痕迹：
这里按天写日志文件，并允许调用方注册一个“告诉用户”的回调（通常是弹窗）。
"""
import datetime
import os
import sys
import traceback
from pathlib import Path

from .config import APP_NAME, __version__, user_data_dir

LOG_FOLDER = "logs"
MAX_LOG_BYTES = 2 * 1024 * 1024


def log_dir() -> Path:
    folder = user_data_dir() / LOG_FOLDER
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def log_path(when=None, folder=None) -> Path:
    stamp = (when or datetime.datetime.now()).strftime("%Y%m%d")
    base = Path(folder) if folder else log_dir()
    return base / ("%s-%s.log" % (APP_NAME.lower(), stamp))


def _rotate(path: Path):
    """单个日志超过 2 MB 就轮转一份 .1，避免长期使用后无限增长。"""
    try:
        if path.stat().st_size > MAX_LOG_BYTES:
            os.replace(path, path.with_suffix(path.suffix + ".1"))
    except OSError:
        pass


def write_log(text, when=None, folder=None) -> Path:
    """追加一条日志，返回文件路径。"""
    moment = when or datetime.datetime.now()
    path = log_path(moment, folder)
    path.parent.mkdir(parents=True, exist_ok=True)
    _rotate(path)
    header = "[%s] %s %s · Python %s" % (
        moment.strftime("%Y-%m-%d %H:%M:%S"), APP_NAME, __version__,
        sys.version.split()[0])
    with open(path, "a", encoding="utf-8") as f:
        f.write(header + "\n" + (text or "").rstrip() + "\n\n")
    return path


def format_exception(exc_type, exc, tb) -> str:
    return "".join(traceback.format_exception(exc_type, exc, tb))


def install_excepthook(notify=None):
    """接管 sys.excepthook：先落盘，再交给默认处理器，最后通知用户。

    可以重复调用：已经装过就只更新 notify 回调，不会叠加日志与弹窗。
    notify(text) 由调用方提供（例如弹窗）；它自己出错时静默忽略，
    绝不能因为提示失败导致进程连日志都没写。
    """
    current = sys.excepthook
    if getattr(current, "_nibmark_hook", False):
        current.notify = notify
        return current

    previous = current

    def hook(exc_type, exc, tb):
        text = format_exception(exc_type, exc, tb)
        try:
            write_log(text)
        except Exception:
            pass
        try:
            previous(exc_type, exc, tb)
        except Exception:
            pass
        if hook.notify is not None:
            try:
                hook.notify(text)
            except Exception:
                pass

    hook.notify = notify
    hook._nibmark_hook = True
    sys.excepthook = hook
    return hook

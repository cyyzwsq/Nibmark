# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
"""单实例：第二次启动把文件交给已开的窗口，避免两个进程同时改同一个文件。

用 QLocalServer / QLocalSocket 在本机做交接，不依赖管理员权限，也不写注册表。
消息就是一行 JSON：{"argv": [...], "cwd": "..."}，带 cwd 是为了把相对路径
解析成用户当时所在目录下的文件。
"""
import getpass
import json
import os
import re
import time
from pathlib import Path

from PyQt6.QtCore import QCoreApplication, QObject, pyqtSignal
from PyQt6.QtNetwork import QLocalServer, QLocalSocket

_ID_RE = re.compile(r"[^A-Za-z0-9_.-]")


def resolve_target(argv, cwd=None):
    """第二个进程送来的路径：相对路径按它当时的目录解析。"""
    if not argv:
        return None
    path = Path(str(argv[0])).expanduser()
    if not path.is_absolute() and cwd:
        path = Path(str(cwd)) / path
    return str(path)


def server_name():
    """按用户隔离：同一台机器上不同账号各开各的窗口。

    设了环境变量 `NIBMARK_INSTANCE` 就用它当实例名——测试需要一个保证没人监听的
    名字（否则开发机上真开着窗口时用例会误判），也方便有意并排跑两个实例。
    """
    override = os.environ.get("NIBMARK_INSTANCE")
    if override:
        return "nibmark-" + _ID_RE.sub("_", override)
    user = os.environ.get("USERNAME") or os.environ.get("USER") or ""
    if not user:
        try:
            user = getpass.getuser()
        except Exception:
            user = "user"
    return "nibmark-" + _ID_RE.sub("_", user or "user")


def encode_payload(argv, cwd=None):
    return json.dumps({"argv": list(argv or []), "cwd": cwd or os.getcwd()},
                      ensure_ascii=False) + "\n"


def parse_payload(text):
    """返回 (argv, cwd)；坏消息返回 ([], None)。"""
    try:
        data = json.loads((text or "").strip().splitlines()[0])
    except (ValueError, IndexError, TypeError):
        return [], None
    if not isinstance(data, dict):
        return [], None
    raw = data.get("argv")
    if not isinstance(raw, (list, tuple)):
        raw = []
    argv = [str(a) for a in raw]
    cwd = data.get("cwd")
    return argv, (str(cwd) if cwd else None)


def notify_running_instance(argv, timeout_ms=600):
    """已有实例就发消息并返回 True；没有（或没送出去）返回 False。

    QLocalSocket 的写入要事件循环帮忙刷出去：只调 waitForBytesWritten 在
    Windows 上会一直返回 False，必须边跑 processEvents 边等 bytesToWrite 归零，
    否则紧接着 disconnect 会把没发出去的文件路径丢掉。
    """
    sock = QLocalSocket()
    sock.connectToServer(server_name())
    if not sock.waitForConnected(timeout_ms):
        return False
    sock.write(encode_payload(argv).encode("utf-8"))
    sock.flush()
    app = QCoreApplication.instance()
    deadline = time.monotonic() + timeout_ms / 1000.0
    while sock.bytesToWrite() > 0 and time.monotonic() < deadline:
        if app is not None:
            app.processEvents()
        sock.waitForBytesWritten(20)
    delivered = sock.bytesToWrite() == 0
    sock.disconnectFromServer()
    return delivered


class InstanceServer(QObject):
    """监听第二个进程递过来的文件；窗口自己决定怎么打开。"""

    messageReceived = pyqtSignal(list, object)   # argv, cwd

    def __init__(self, parent=None):
        super().__init__(parent)
        self._server = QLocalServer(self)
        self._server.newConnection.connect(self._on_new_connection)

    def start(self):
        # 上次异常退出可能留下同名套接字，先清掉再监听
        QLocalServer.removeServer(server_name())
        return self._server.listen(server_name())

    def is_listening(self):
        return self._server.isListening()

    def _on_new_connection(self):
        while self._server.hasPendingConnections():
            conn = self._server.nextPendingConnection()
            if conn is None:
                continue
            conn.readyRead.connect(lambda c=conn: self._read(c))
            conn.disconnected.connect(lambda c=conn: self._finish(c))
            self._read(conn)

    def _read(self, conn):
        buf = getattr(conn, "_nib_buf", b"") + bytes(conn.readAll())
        while b"\n" in buf:
            raw, buf = buf.split(b"\n", 1)
            argv, cwd = parse_payload(raw.decode("utf-8", "replace"))
            if argv or cwd:
                self.messageReceived.emit(argv, cwd)
        conn._nib_buf = buf

    def _finish(self, conn):
        self._read(conn)
        conn.deleteLater()

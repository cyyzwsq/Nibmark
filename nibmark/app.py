# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
"""应用入口：建 QApplication、开主窗口、处理命令行里的文件路径。"""
import sys

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QIcon
from PyQt6.QtWidgets import QApplication, QMessageBox

from .config import APP_NAME, RES_DIR, SETTINGS_ORG, __version__
from .errors import install_excepthook, log_path
from .single import InstanceServer, notify_running_instance, resolve_target
from .window import NibmarkWindow
from .window_manager import WindowManager


def _show_crash(text):
    """未捕获异常时给用户一个可复制的报告；没有 GUI 时安静地交给 stderr。"""
    if QApplication.instance() is None:
        return
    box = QMessageBox()
    box.setIcon(QMessageBox.Icon.Critical)
    box.setWindowTitle("Nibmark 遇到问题")
    box.setText("程序遇到了一个未预期的错误，详情已写入日志。")
    box.setInformativeText(
        f"日志位置：{log_path()}\n"
        "未保存的内容每 15 秒会留一份草稿，重新打开时可以恢复。")
    box.setDetailedText((text or "")[-8000:])
    box.setStandardButtons(QMessageBox.StandardButton.Ok)
    box.exec()


def _raise_window(win):
    state = win.windowState()
    win.setWindowState(state & ~Qt.WindowState.WindowMinimized
                       | Qt.WindowState.WindowActive)
    win.show()
    win.raise_()
    win.activateWindow()


def _handoff(win, argv, cwd, manager=None):
    """已有窗口收到第二个进程的消息：打开它的文件，并把自己拿到前台。"""
    target = resolve_target(argv, cwd)
    if manager is not None:
        manager.handoff(target, win)
    elif target:
        win.open_startup_target(target)
        _raise_window(win)


def main():
    # 先装钩子：窗口版 exe 没有控制台，异常必须自己写到文件里
    install_excepthook()
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setApplicationDisplayName(APP_NAME)
    app.setApplicationVersion(__version__)
    app.setOrganizationName(SETTINGS_ORG)
    icon_path = RES_DIR / "app.ico"
    if icon_path.is_file():
        app.setWindowIcon(QIcon(str(icon_path)))
    elif sys.platform.startswith("win"):
        app.setWindowIcon(QIcon(sys.executable))

    install_excepthook(_show_crash)

    # 支持「打开方式」与拖到图标上：exe / main.py 后面跟文件或目录
    args = [a for a in sys.argv[1:] if not a.startswith("-")]

    # 已经有窗口在跑：把文件交给它，自己直接退出，避免两个进程改同一份文件
    if notify_running_instance(args):
        return 0

    manager = WindowManager(app, NibmarkWindow)
    app.new_window = manager.new_window
    app.find_window_for_file = manager.find_window_for_file
    win = manager.restore_main()
    manager.restore_previous()

    server = InstanceServer()
    server.messageReceived.connect(
        lambda argv, cwd: _handoff(win, argv, cwd, manager))
    server.start()

    if args:
        win.open_startup_target(args[0])

    return app.exec()


if __name__ == "__main__":
    sys.exit(main())

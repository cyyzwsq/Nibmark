# -*- coding: utf-8 -*-
"""应用入口：建 QApplication、开主窗口、处理命令行里的文件路径。"""
import sys
from pathlib import Path

from PyQt6.QtWidgets import QApplication
from PyQt6.QtGui import QIcon

from .config import APP_NAME, RES_DIR, SETTINGS_ORG
from .window import NibmarkWindow


def main():
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setApplicationDisplayName(APP_NAME)
    app.setOrganizationName(SETTINGS_ORG)
    icon_path = RES_DIR / "app.ico"
    if icon_path.is_file():
        app.setWindowIcon(QIcon(str(icon_path)))
    elif sys.platform.startswith("win"):
        app.setWindowIcon(QIcon(sys.executable))
    win = NibmarkWindow()
    win.show()

    # 支持「打开方式」与拖到图标上：exe / main.py 后面跟文件或目录
    args = [a for a in sys.argv[1:] if not a.startswith("-")]
    if args:
        target = Path(args[0])
        if target.is_file():
            win.load_path(str(target))
        elif target.is_dir():
            win.load_folder(str(target))

    sys.exit(app.exec())


if __name__ == "__main__":
    main()

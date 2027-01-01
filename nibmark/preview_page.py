# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
"""预览页（QWebEnginePage 子类）：拦截导航、接收预览页的 console 上报。

预览页里所有"回调主窗口"的动作都通过 `self._owner`（NibmarkWindow）转发，
这个类本身不持有窗口状态，方便单独构造与测试。
"""
import json

from PyQt6.QtGui import QDesktopServices
from PyQt6.QtWebEngineCore import QWebEnginePage

from .findtools import classify_preview_link

SCROLL_PREFIX = "__nib_scroll:"
GOTO_PREFIX = "__nib_goto:"
TASK_PREFIX = "__nib_task:"


def parse_console_payload(message, prefix):
    """从预览页的 console.log 里取出 JSON 载荷；不是本程序的消息返回 None。"""
    if not message or not message.startswith(prefix):
        return None
    try:
        return json.loads(message.split(":", 1)[1])
    except (ValueError, TypeError):
        return None


def parse_scroll_message(message):
    """滚动比例消息返回 float，其余返回 None。"""
    if not message or not message.startswith(SCROLL_PREFIX):
        return None
    try:
        return float(message.split(":", 1)[1])
    except ValueError:
        return None


class PreviewPage(QWebEnginePage):
    """拦截预览页导航：页内锚点平滑滚动、外链交给浏览器、md 链接交给编辑器。"""

    def __init__(self, owner, parent=None):
        super().__init__(parent)
        self._owner = owner

    def createWindow(self, _window_type):           # noqa: N802
        return None                                 # 禁止 window.open / target=_blank 弹窗

    def javaScriptConsoleMessage(self, level, message, line, source):  # noqa: N802
        # 预览页滚动时用 console.log 上报比例，用于反向同步到编辑器
        ratio = parse_scroll_message(message)
        if ratio is not None:
            self._owner._on_preview_scrolled(ratio)
            return
        # 预览里点了某段文字：按锚点或文字把源码定位到对应行
        payload = parse_console_payload(message, GOTO_PREFIX)
        if payload is not None:
            self._owner._on_preview_goto(payload)
            return
        # 预览里点了任务复选框：回写源码里的 [ ] / [x]
        payload = parse_console_payload(message, TASK_PREFIX)
        if payload is not None:
            self._owner._on_preview_task(payload)
            return
        super().javaScriptConsoleMessage(level, message, line, source)

    def acceptNavigationRequest(self, url, nav_type, is_main_frame):
        if not is_main_frame:
            return True
        link_clicked = nav_type == QWebEnginePage.NavigationType.NavigationTypeLinkClicked
        action, target = classify_preview_link(
            url.scheme(), url.hasFragment(), url.isLocalFile(), link_clicked, url.toLocalFile())
        if action == "allow":
            return True
        if action == "anchor":
            js = ("(function(){var el=document.getElementById(%s);"
                  "if(el){el.scrollIntoView({behavior:'smooth',block:'start'});"
                  "return true;}return false;})()" % json.dumps(url.fragment()))
            self._owner.preview.page().runJavaScript(js)
        elif action == "external":
            QDesktopServices.openUrl(url)
        elif action == "open_local":
            QDesktopServices.openUrl(url)
        elif action == "open_doc":
            self._owner.load_path(target)
        return False



__all__ = ["PreviewPage", "parse_console_payload", "parse_scroll_message"]

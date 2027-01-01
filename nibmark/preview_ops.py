# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
"""预览渲染流水线：增量刷新、整页重载、双向滚动同步、预览点哪跳哪。

这段是全程序最容易出微妙问题的地方，所以单独放一个文件，把「什么时候整页重载、
什么时候只换 <article>、什么时候压住同步滚动」这三条规则写在一起：

1. 主题 / 自定义 CSS / 代码配色 / 基址 / 预览宽度任一变化 → 整页重载（`_page_signature`）；
2. 只是正文变了 → 走 `window.__nib.update()`，KaTeX / Mermaid 不重跑；
3. 程序自己滚动（goto、跳转）时先更新 `_sync_guard`，0.25 秒内不再反向同步。

以 mixin 形式挂在 NibmarkWindow 上，依赖窗口的 editor / preview / render_timer。
"""
import json
import os
import time
from pathlib import Path

from PyQt6.QtCore import Qt, QTimer, QUrl
from PyQt6.QtGui import QTextCursor

from .config import KEY_SYNC_SCROLL, WORK_DIR
from .locate import SourceIndex, match_task, task_lines
from .render import page_html, render_markdown

SYNC_GUARD_SECONDS = 0.25


class PreviewMixin:
    """把 Markdown 源码送进预览页，并把两边滚动位置对齐。"""

    # ------------------------------------------------------------ 渲染
    def on_contents_change(self, position, chars_removed, chars_added):
        """真实文本改动才标脏、才触发预览重排；纯格式刷新（高亮）直接忽略。"""
        if self._loading_tab or (not chars_removed and not chars_added):
            return
        self._set_dirty(True)
        self.render_timer.start()
        if self.find_bar.isVisible() and self.find_edit.text():
            QTimer.singleShot(0, self.highlight_matches)

    def current_text(self):
        return self.editor.toPlainText()

    def render_now(self, force=False):
        self.render_timer.stop()
        if force:
            self._force_reload = True
        self.render_preview()

    def highlight_css_for(self, name):
        stem = name.split(":", 1)[1] if name.startswith("custom:") else name
        if stem in self.highlight_css:
            return self.highlight_css[stem]
        return self.highlight_css.get("default", "")

    def _page_signature(self):
        """主题 / 自定义主题内容 / 基址 / 代码配色 / 预览宽度 —— 变化都要整页重载。"""
        return (self.theme_name, self._base_url().toString(),
                self.current_theme().get("css_content", ""),
                self.highlight_css_for(self.theme_name),
                self.preview_width)

    def render_preview(self):
        text = self.current_text()
        sig = self._page_signature()
        if (self._page_ready and not self._force_reload
                and text == self._last_text and sig == self._last_sig):
            return
        self._force_reload = False

        body, toc = render_markdown(text)
        self._last_text, self._last_sig = text, sig
        self._refresh_outline(toc)
        self._refresh_status(text)

        if self._page_ready and sig == self._page_sig:
            # 增量：只换 <article> 的内容，KaTeX / Mermaid 脚本不再重新加载
            js = "window.__nib ? window.__nib.update(%s) : false" % json.dumps(body)
            self.preview.page().runJavaScript(js, self._on_incremental)
            return

        self._page_sig = sig
        self._page_ready = False
        self._pending_html = page_html(
            body, self.current_theme(), self.assets,
            self.highlight_css_for(self.theme_name),
            content_width=self.preview_width)
        self._reload_page()

    def _on_incremental(self, ok):
        if ok:
            self._after_render()
            return
        # 页面没就绪或脚本报错：退回整页重载
        self._page_ready = False
        self._force_reload = True
        self.render_preview()

    def _reload_page(self):
        if not self._pending_html:
            return
        self._committed = False
        self._pending_scroll = 0
        self._commit_timer.start(150)
        self.preview.page().runJavaScript(
            "window.__nib ? window.__nib.scrollY() : (window.scrollY || 0)",
            self._on_scroll_read)

    def _on_scroll_read(self, y):
        try:
            self._pending_scroll = int(y or 0)
        except (TypeError, ValueError):
            self._pending_scroll = 0
        self._commit_html()

    def _commit_html(self):
        if self._committed or not self._pending_html:
            return
        self._committed = True
        self._commit_timer.stop()
        self.preview.setHtml(self._pending_html, self._base_url())

    def _base_url(self):
        folder = Path(self.current_file).resolve().parent if self.current_file else WORK_DIR
        return QUrl.fromLocalFile(str(folder) + os.sep)

    def _on_preview_loaded(self, ok):
        if not ok:
            # 加载被取消或失败时若有排队中的 PDF，也启动兜底计时避免永远挂起
            self._after_render()
            return
        self._page_ready = True
        self._sync_guard = time.monotonic()
        if self._pending_scroll:
            self.preview.page().runJavaScript(
                "window.scrollTo(0,%d);" % int(self._pending_scroll))
        self._pending_scroll = None
        self._after_render()

    def _after_render(self):
        """预览已经是最新内容，排队中的 PDF 导出可以落地了。"""
        if self._pending_pdf and not self._pdf_timer.isActive():
            self._pdf_timer.start()

    # ------------------------------------------------------------ 同步滚动
    def _load_sync_scroll(self):
        raw = self.settings.value(KEY_SYNC_SCROLL, True)
        if isinstance(raw, bool):
            return raw
        return str(raw).strip().lower() not in ("false", "0", "no", "off", "")

    def toggle_sync_scroll(self, checked=None):
        if checked is None:
            checked = not getattr(self, "sync_scroll", False)
        self.sync_scroll = bool(checked)
        if hasattr(self, "act_sync_scroll"):
            self.act_sync_scroll.blockSignals(True)
            self.act_sync_scroll.setChecked(self.sync_scroll)
            self.act_sync_scroll.blockSignals(False)
        self.settings.setValue(KEY_SYNC_SCROLL, self.sync_scroll)
        self.settings.sync()
        self.statusBar().showMessage(
            "同步滚动：开启" if self.sync_scroll else "同步滚动：关闭", 2000)

    def _on_editor_scrolled(self, _value=None):
        self._sync_outline_selection(from_viewport=True)
        if not getattr(self, "sync_scroll", False):
            return
        if time.monotonic() - getattr(self, "_sync_guard", 0.0) < SYNC_GUARD_SECONDS:
            return
        timer = getattr(self, "_scroll_sync_timer", None)
        if timer is not None:
            timer.start()

    def _push_scroll_to_preview(self):
        if not getattr(self, "sync_scroll", False) or not getattr(self, "_page_ready", False):
            return
        bar = self.editor.verticalScrollBar()
        rng = bar.maximum() - bar.minimum()
        if rng <= 0:
            return
        ratio = (bar.value() - bar.minimum()) / rng
        self._sync_guard = time.monotonic()
        self.preview.page().runJavaScript(
            "window.__nib ? window.__nib.scrollToRatio(%r) : false" % float(ratio))

    def _on_preview_scrolled(self, ratio):
        if not getattr(self, "sync_scroll", False) or not getattr(self, "_page_ready", False):
            return
        if time.monotonic() - getattr(self, "_sync_guard", 0.0) < SYNC_GUARD_SECONDS:
            return
        try:
            ratio = float(ratio)
        except (TypeError, ValueError):
            return
        ratio = max(0.0, min(1.0, ratio))
        bar = self.editor.verticalScrollBar()
        rng = bar.maximum() - bar.minimum()
        if rng <= 0:
            return
        self._sync_guard = time.monotonic()
        bar.setValue(bar.minimum() + round(rng * ratio))

    # -------------------------------------------------------- 预览点哪跳哪
    def _block_for_anchor(self, anchor):
        for item, block_no in getattr(self, "_outline_rows", []):
            data = item.data(Qt.ItemDataRole.UserRole)
            if isinstance(data, tuple) and data[0] == anchor:
                return block_no
        return None

    def _on_preview_goto(self, payload):
        """预览里点了一段文字：把源码光标放到对应的行，不抢焦点方便继续浏览。"""
        if not isinstance(payload, dict) or not getattr(self, "_page_ready", False):
            return
        line = self._block_for_anchor(payload.get("id") or "")
        if line is None:
            try:
                ratio = float(payload.get("ratio") or 0.0)
            except (TypeError, ValueError):
                ratio = 0.0
            line = SourceIndex(self.current_text()).find(
                payload.get("text") or "", ratio)
        if line is None:
            self.statusBar().showMessage("这一段在源码里没找到对应位置", 2500)
            return
        block = self.editor.document().findBlockByNumber(int(line))
        if not block.isValid():
            return
        # 先压住滚动同步，避免预览被按比例推回去
        self._sync_guard = time.monotonic()
        cur = QTextCursor(self.editor.document())
        cur.setPosition(block.position())
        self.editor.setTextCursor(cur)
        self.editor.centerCursor()
        self._sync_outline_selection()
        self.statusBar().showMessage(f"已定位到第 {int(line) + 1} 行", 1800)

    def _on_preview_task(self, payload):
        """预览里点了任务复选框：把源码对应行的 `[ ]` / `[x]` 改成新状态。"""
        if not isinstance(payload, dict) or not getattr(self, "_page_ready", False):
            return
        try:
            ratio = float(payload.get("ratio") or 0.0)
        except (TypeError, ValueError):
            ratio = 0.0
        task = match_task(task_lines(self.current_text()),
                          payload.get("text") or "", ratio)
        if task is None:
            self.statusBar().showMessage("没找到这条任务对应的源码行", 2500)
            return
        block = self.editor.document().findBlockByNumber(task.line)
        if not block.isValid():
            return
        want = bool(payload.get("checked"))
        cur = QTextCursor(self.editor.document())
        pos = block.position() + task.col
        cur.setPosition(pos)
        cur.setPosition(pos + 1, QTextCursor.MoveMode.KeepAnchor)
        cur.insertText("x" if want else " ")
        self._sync_guard = time.monotonic()
        self.statusBar().showMessage("已勾选" if want else "已取消勾选", 1600)

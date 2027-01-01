# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
"""窗口状态显示：光标位置、字数统计、保存状态、标题与标签页。

这些都是「把状态翻译成人能看的话」，不改变文档内容：光标行列与选字数、
状态栏字数/写作目标百分比、保存状态按钮的三种外观、窗口标题与标签页的「●」。
单独放一处，是因为它们被编辑、保存、切换文档等多条路径反复调用，混在窗口里
很容易改一处漏一处。
"""
import re
from pathlib import Path

from .config import APP_NAME
from .render import HAS_PYGMENTS


class StatusMixin:
    """窗口状态显示：光标位置、字数统计、保存状态、标题与标签页。"""

    def _update_cursor_status(self):
        label = getattr(self, "pos_label", None)
        if label is None:
            return
        cur = self.editor.textCursor()
        text = f"行 {cur.blockNumber() + 1}，列 {cur.positionInBlock() + 1}"
        if cur.hasSelection():
            sel = cur.selectedText().replace("\u2029", "\n")
            chars = len(sel) - sum(sel.count(ch) for ch in " \t\r\n\u3000\f\v")
            text += f" · 已选 {chars} 字"
        label.setText(text)
        self._refresh_extra_selections()
        self._sync_outline_selection()

    def _refresh_status(self, text):
        chars = len(text) - sum(text.count(c) for c in " \t\r\n\u3000\f\v")
        words = len(re.findall(r"[A-Za-z0-9]+|[\u4e00-\u9fff]", text))
        minutes = max(1, round(chars / 400)) if chars else 0
        goal = max(0, getattr(self, "target_words", 0))
        parts = []
        if goal:
            pct = min(999, round(chars * 100 / goal))
            parts.append(f"{chars:,} / {goal:,} 字 · {pct}%")
        elif chars:
            parts.append(f"{chars:,} 字")
        else:
            parts.append("0 字")
        if chars and not goal:
            parts.append(f"约 {minutes} 分钟")
        self.status_label.setText(" · ".join(parts))
        tech = [
            f"{words} 词",
            "Pygments" if HAS_PYGMENTS else "代码不高亮",
            "离线资源" if self.assets["offline"] else "CDN 资源",
        ]
        if goal:
            tech.insert(1, f"写作目标 {goal:,} 字，已完成 {min(999, round(chars * 100 / goal))}%")
        self.status_label.setToolTip(" · ".join(tech))
        theme = self.current_theme()
        self.theme_label.setText(theme["label"])
        self.theme_label.setToolTip(f"当前主题：{theme['label']}（视图 → 主题，Ctrl+Shift+]）")

    def _set_dirty(self, flag):
        if flag == self._dirty:
            return
        self._dirty = flag
        self._update_title()
        self._update_tab_label()

    def _refresh_save_state(self):
        """状态栏上的保存状态：脏了就点亮，点一下直接存。"""
        btn = getattr(self, "save_state", None)
        if btn is None:
            return
        if self._dirty:
            text, state = "未保存 · 点此保存", "dirty"
            tip = "有未保存的修改，点击保存（Ctrl+S）"
        elif self.current_file:
            text, state = "已保存", "saved"
            tip = f"已保存：{self.current_file}"
        else:
            text, state = "尚未保存 · 点此保存", "untitled"
            tip = "还没有文件名，点击选择保存位置（Ctrl+S）"
        if btn.text() != text:
            btn.setText(text)
        btn.setToolTip(tip)
        if btn.property("state") != state:
            btn.setProperty("state", state)
            btn.style().unpolish(btn)
            btn.style().polish(btn)

    def _update_title(self):
        name = Path(self.current_file).name if self.current_file else "未命名.md"
        workspace = (Path(self.workspace_file).stem
                     if getattr(self, "workspace_file", None) else "")
        suffix = f" · {workspace}" if workspace else ""
        self.setWindowTitle(("● " if self._dirty else "")
                            + f"{name} - {APP_NAME}{suffix}")
        self._refresh_save_state()
        if hasattr(self, "tree_crumb"):
            self._update_tree_crumb()
        self._update_tab_label()

    def _update_tab_label(self):
        if not hasattr(self, "doc_tabs") or self._tab_id is None:
            return
        index = self.doc_tabs.currentIndex()
        if index < 0:
            return
        name = Path(self.current_file).name if self.current_file else "未命名.md"
        self.doc_tabs.setTabText(index, ("● " if self._dirty else "") + name)
        self.doc_tabs.setTabToolTip(index, self.current_file or "未命名文档")


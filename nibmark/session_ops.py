# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
"""会话恢复、草稿兜底与文档标签页。

三件事放在一起是因为它们共享同一套「每篇文档一份状态」的模型：

- `_tab_states`：tab_id → {file, text, dirty, cursor, scroll, disk_mtime}。
  切标签页前先 `_save_current_tab_state()` 把编辑器现状写回，再载入目标状态，
  这样来回切换不会丢光标、丢滚动位置，也不会把 A 文档的字打到 B 文档里。
- 会话（session.py）：只记路径与光标，重启后按顺序恢复；从 1.0.0 升上来
  没有会话记录的，退化成「打开最近那个文件」，实在没有才用示例文档当欢迎页。
- 草稿（recovery.py）：只有「未保存且有内容」才写草稿；恢复时还要和磁盘版本
  比对，内容一致就别弹窗打扰。干净文档绝不写草稿，否则每次启动都会问一遍。

以 mixin 形式挂在 NibmarkWindow 上，依赖窗口的 editor / doc_tabs / settings。
"""
from pathlib import Path

from PyQt6.QtWidgets import QMessageBox

from .files import read_text_file
from .recovery import (
    clear_draft,
    clear_draft_slot,
    draft_cursor,
    draft_scroll,
    draft_summary,
    list_draft_slots,
    load_draft,
    load_draft_slot,
    save_draft_slot,
    should_offer_recovery,
)
from .sample import SAMPLE_DOC
from .session import (
    SessionState,
    choose_startup,
    is_first_run,
    mark_started,
    read_session,
    to_int,
    write_session,
)


class SessionMixin:
    """会话恢复、草稿与标签页。"""

    def _start_session(self):
        """恢复上次打开的文件 / 文件夹；首次运行才把示例文档当欢迎页。"""
        session = read_session(self.session_store)
        first_run = is_first_run(self.session_store)
        kind, target = choose_startup(session)
        if session.workspace_file and Path(session.workspace_file).is_file():
            self._open_workspace(session.workspace_file)
        restored = False
        if kind == "file":
            restored = self.load_path(target, quiet=True)
        for item in session.tabs:
            path = item.get("path") if isinstance(item, dict) else item
            if path and Path(path).is_file():
                if self.load_path(path, quiet=True):
                    restored = True
                    if isinstance(item, dict):
                        for _tab_id, state in self._tab_states.items():
                            if state["file"] == str(Path(path).resolve()):
                                state["cursor"] = to_int(item.get("cursor"))
                                state["scroll"] = to_int(item.get("scroll"))
                                break
        if session.active and Path(session.active).is_file():
            if self.load_path(session.active, quiet=True):
                restored = True
        if session.folder and Path(session.folder).is_dir():
            self.load_folder(session.folder, reveal=False)
        for folder in session.workspace:
            if folder and Path(folder).is_dir():
                self.load_folder(folder, reveal=False)
        if session.folder and Path(session.folder).is_dir():
            self._switch_folder_root(session.folder)
        if restored and (not session.active or self.current_file == session.active):
            self._restore_cursor(session.cursor, session.scroll)
        elif first_run and self._restore_recent():
            pass
        elif first_run:
            self.editor.setPlainText(SAMPLE_DOC)
        else:
            self.editor.clear()
        if self.doc_tabs.count() == 0:
            self._create_tab(None, self.editor.toPlainText(), False)
        mark_started(self.session_store)
        self._save_session()
        if getattr(self, "folder_root", None) is None and not self.current_file:
            # 没有任何文件时，侧栏先落在「开始」页，而不是空大纲
            self.show_side_page(0)

    def _restore_recent(self):
        """从 1.0.0 升上来时没有会话记录，用最近打开的最后一个文件接上。"""
        for path in self.recent_files:
            if Path(path).is_file() and self.load_path(path, quiet=True):
                return True
        return False

    def _save_session(self):
        try:
            self._save_current_tab_state()
            tabs = []
            for index in range(self.doc_tabs.count()):
                tab_id = self.doc_tabs.tabData(index)
                state = self._tab_states.get(tab_id)
                if state and state["file"]:
                    tabs.append({
                        "path": state["file"],
                        "cursor": state["cursor"],
                        "scroll": state["scroll"],
                    })
            write_session(self.session_store, SessionState(
                file=self.current_file,
                folder=str(self.folder_root) if self.folder_root else None,
                cursor=self.editor.textCursor().position(),
                scroll=self.editor.verticalScrollBar().value(),
                tabs=tabs,
                active=self.current_file,
                workspace=[str(p) for p in self.folder_roots],
                workspace_file=self.workspace_file))
        except Exception:
            pass

    def _restore_cursor(self, position, scroll):
        doc = self.editor.document()
        limit = max(0, doc.characterCount() - 1)
        try:
            pos = int(position or 0)
        except (TypeError, ValueError):
            pos = 0
        cur = self.editor.textCursor()
        cur.setPosition(max(0, min(pos, limit)))
        self.editor.setTextCursor(cur)
        try:
            if scroll:
                self.editor.verticalScrollBar().setValue(int(scroll))
        except (TypeError, ValueError):
            pass
        self._update_cursor_status()

    def _snapshot_draft(self):
        """把未保存内容写成草稿；干净文档不动草稿，避免打断恢复提示。"""
        if getattr(self, "_recovering", False):
            return
        self._save_current_tab_state()
        for tab_id, state in self._tab_states.items():
            slot = f"tab-{tab_id}"
            if not state["dirty"] or not state["text"].strip():
                clear_draft_slot(slot, self._draft_folder)
                continue
            try:
                save_draft_slot(
                    slot, state["text"], state["file"], state["cursor"],
                    state["scroll"], self._draft_folder)
            except Exception:
                pass

    def _maybe_recover_draft(self):
        """启动时提示恢复上次未保存的内容。"""
        if getattr(self, "_skip_draft_prompt", False):
            return
        slots = list_draft_slots(self._draft_folder)
        loaded = None
        slot = None
        if slots:
            slot = slots[0]
            loaded = load_draft_slot(slot, self._draft_folder)
        else:
            loaded = load_draft()
        if not loaded:
            if slot:
                clear_draft_slot(slot, self._draft_folder)
                self._maybe_recover_draft()
            return
        text, meta = loaded
        path = str(meta.get("path") or "")
        disk_text = None
        if path and Path(path).is_file():
            try:
                disk_text = read_text_file(path)
            except Exception:
                disk_text = None
        if not should_offer_recovery(text, disk_text):
            clear_draft()
            if slot:
                clear_draft_slot(slot, self._draft_folder)
                self._maybe_recover_draft()
            return

        name, when = draft_summary(meta)
        self._recovering = True
        try:
            box = QMessageBox(self)
            box.setIcon(QMessageBox.Icon.Question)
            box.setWindowTitle("恢复未保存的内容")
            box.setText(f"上次退出前，「{name}」有未保存的内容（{when}）。")
            box.setInformativeText("恢复后可以直接继续编辑；选择丢弃会删除这份草稿。")
            restore_btn = box.addButton("恢复", QMessageBox.ButtonRole.AcceptRole)
            discard_btn = box.addButton("丢弃", QMessageBox.ButtonRole.DestructiveRole)
            box.setDefaultButton(restore_btn)
            box.exec()
            clicked = box.clickedButton()
            if clicked is restore_btn:
                self._apply_draft(text, meta)
                clear_draft()
                if slot:
                    clear_draft_slot(slot, self._draft_folder)
            elif clicked is discard_btn:
                clear_draft()
                if slot:
                    clear_draft_slot(slot, self._draft_folder)
            # 其他情况（Esc / 直接关闭对话框）不动草稿，下次启动再问
        finally:
            self._recovering = False
        if slot and clicked in (restore_btn, discard_btn):
            self._maybe_recover_draft()

    def _apply_draft(self, text, meta):
        path = str((meta or {}).get("path") or "")
        if path and Path(path).is_file():
            self.load_path(path, quiet=True)
        else:
            self._save_current_tab_state()
            self._create_tab(None, text, True)
            self.current_file = None
            self._dirty = True
            self._disk_mtime = None
            self.editor.setPlainText(text)
            self._set_dirty(True)
            self._update_title()
            self._save_current_tab_state()
            self.render_now(force=True)
            return
        self.editor.setPlainText(text)
        self._set_dirty(True)
        self._update_title()
        self._record_disk_state()
        self._watch_current_file()
        self._restore_cursor(draft_cursor(meta), draft_scroll(meta))
        if self.current_file:
            self.reveal_in_tree(self.current_file)
        self.render_now(force=True)
        self.statusBar().showMessage("已恢复未保存的内容", 3000)

    def _create_tab(self, path, text, dirty=False, cursor=0, scroll=0,
                    disk_mtime=None):
        self._tab_seq += 1
        tab_id = self._tab_seq
        name = Path(path).name if path else "未命名.md"
        index = self.doc_tabs.addTab(("● " if dirty else "") + name)
        self.doc_tabs.setTabData(index, tab_id)
        self.doc_tabs.setTabToolTip(index, path or "未命名文档")
        self._tab_states[tab_id] = {
            "file": str(Path(path).resolve()) if path else None,
            "text": text or "",
            "dirty": bool(dirty),
            "cursor": int(cursor or 0),
            "scroll": int(scroll or 0),
            "disk_mtime": disk_mtime,
        }
        self.doc_tabs.setCurrentIndex(index)
        return tab_id

    def _save_current_tab_state(self):
        if self._tab_id is None:
            return
        state = self._tab_states.get(self._tab_id)
        if state is None:
            return
        state.update({
            "file": self.current_file,
            "text": self.editor.toPlainText(),
            "dirty": bool(self._dirty),
            "cursor": self.editor.textCursor().position(),
            "scroll": self.editor.verticalScrollBar().value(),
            "disk_mtime": self._disk_mtime,
        })

    def _activate_tab(self, tab_id):
        if tab_id == self._tab_id:
            return
        self._save_current_tab_state()
        state = self._tab_states.get(tab_id)
        if state is None:
            return
        self._tab_switching = True
        self._loading_tab = True
        self._tab_id = tab_id
        self.current_file = state["file"]
        self._dirty = state["dirty"]
        self._disk_mtime = state["disk_mtime"]
        self.editor.setPlainText(state["text"])
        self._loading_tab = False
        self._tab_switching = False
        self._restore_cursor(state["cursor"], state["scroll"])
        self._update_title()
        self._watch_current_file()
        self.render_now(force=True)
        self._save_session()

    def _on_tab_changed(self, index):
        if self._tab_switching or index < 0:
            return
        tab_id = self.doc_tabs.tabData(index)
        self._activate_tab(tab_id)

    def _close_tab(self, index):
        self._save_current_tab_state()
        tab_id = self.doc_tabs.tabData(index)
        state = self._tab_states.get(tab_id)
        if state and state["dirty"]:
            self._activate_tab(tab_id)
            if not self._confirm_discard():
                return
        self._save_current_tab_state()
        if tab_id == self._tab_id:
            self._tab_id = None
        self._tab_states.pop(tab_id, None)
        self.doc_tabs.removeTab(index)
        if self.doc_tabs.count() == 0:
            self._create_tab(None, "", False)
        else:
            next_index = min(index, self.doc_tabs.count() - 1)
            self.doc_tabs.setCurrentIndex(next_index)
            self._activate_tab(self.doc_tabs.tabData(next_index))

    def open_startup_target(self, path):
        """命令行 / 文件关联传进来的路径优先于会话恢复。"""
        self._skip_draft_prompt = True
        target = Path(path)
        if target.is_file():
            return self.load_path(str(target))
        if target.is_dir():
            self.load_folder(str(target))
        return False

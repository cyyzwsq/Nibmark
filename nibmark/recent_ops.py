# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
"""最近打开、开始页与外部改动检测。

- 最近文件的列表按「磁盘上还在」过滤后再展示，点开发现文件没了会顺手清掉这条记录；
- 开始页只在没有任何文档时出现，避免占着侧栏挡大纲；
- 外部改动只比 mtime，自己刚存过会刷新记录的 mtime，所以不会自己触发自己；
  确实被外部改过才提示，用户选「重新加载」才覆盖编辑器里的内容。
"""

from pathlib import Path

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QApplication,
    QFileDialog,
    QListWidgetItem,
    QMessageBox,
)

from .config import (
    KEY_RECENT_FILES,
    KEY_RECENT_FOLDERS,
    KEY_RECENT_WORKSPACES,
    MAX_RECENT,
    MAX_RECENT_FOLDERS,
    MAX_RECENT_WORKSPACES,
)
from .files import (
    add_recent,
    doc_paths_from_drop,
    live_paths,
    read_text_file,
)
from .recovery import clear_draft, clear_draft_slot


class RecentMixin:
    """最近打开、开始页与外部改动。"""

    def _load_recent_files(self):
        raw = self.settings.value(KEY_RECENT_FILES, [])
        if isinstance(raw, str):
            raw = [raw] if raw else []
        elif not isinstance(raw, (list, tuple)):
            raw = []
        return [str(x) for x in raw if x][:MAX_RECENT]

    def _load_recent_folders(self):
        raw = self.settings.value(KEY_RECENT_FOLDERS, [])
        if isinstance(raw, str):
            raw = [raw] if raw else []
        elif not isinstance(raw, (list, tuple)):
            raw = []
        return [str(x) for x in raw if x][:MAX_RECENT_FOLDERS]

    def _load_recent_workspaces(self):
        raw = self.settings.value(KEY_RECENT_WORKSPACES, [])
        if isinstance(raw, str):
            raw = [raw] if raw else []
        elif not isinstance(raw, (list, tuple)):
            raw = []
        return [str(x) for x in raw if x][:MAX_RECENT_WORKSPACES]

    def _remember_recent(self, path):
        self.recent_files = add_recent(self.recent_files, path, MAX_RECENT)
        self.settings.setValue(KEY_RECENT_FILES, self.recent_files)
        self._rebuild_recent_menu()
        self._refresh_welcome()

    def _remember_recent_folder(self, path):
        self.recent_folders = add_recent(self.recent_folders, path, MAX_RECENT_FOLDERS)
        self.settings.setValue(KEY_RECENT_FOLDERS, self.recent_folders)
        self._refresh_welcome()

    def _remember_recent_workspace(self, path):
        self.recent_workspaces = add_recent(
            self.recent_workspaces, path, MAX_RECENT_WORKSPACES)
        self.settings.setValue(KEY_RECENT_WORKSPACES, self.recent_workspaces)
        self.settings.sync()

    def _refresh_welcome(self):
        """把最近文件 / 文件夹填进「开始」页，只显示磁盘上还在的。"""
        if not hasattr(self, "welcome"):
            return
        self._fill_welcome_list(
            self.welcome_files, self.welcome_files_label,
            live_paths(getattr(self, "recent_files", []))[:5])
        self._fill_welcome_list(
            self.welcome_folders, self.welcome_folders_label,
            live_paths(getattr(self, "recent_folders", []), check_dir=True)[:5])
        self._fill_welcome_list(
            self.welcome_workspaces, self.welcome_workspaces_label,
            live_paths(getattr(self, "recent_workspaces", []))[:5])

    def _fill_welcome_list(self, widget, label, paths):
        widget.clear()
        for p in paths:
            name = Path(p).name or p
            item = QListWidgetItem(name)
            item.setToolTip(p)
            item.setData(Qt.ItemDataRole.UserRole, p)
            widget.addItem(item)
        if paths:
            height = sum(widget.sizeHintForRow(i) for i in range(widget.count())) + 4
            widget.setFixedHeight(height)
            widget.setVisible(True)
        else:
            widget.setFixedHeight(0)
            widget.setVisible(False)
        label.setVisible(bool(paths))

    def _on_welcome_file(self, item):
        path = item.data(Qt.ItemDataRole.UserRole)
        if path:
            self.open_recent_file(path)

    def _on_welcome_folder(self, item):
        path = item.data(Qt.ItemDataRole.UserRole)
        if path:
            self.load_folder(path)

    def _on_welcome_workspace(self, item):
        path = item.data(Qt.ItemDataRole.UserRole)
        if path:
            self._open_workspace(path)

    def _rebuild_recent_menu(self):
        if not hasattr(self, "recent_menu"):
            return
        self.recent_menu.clear()
        if not self.recent_files:
            empty = self.recent_menu.addAction("（暂无记录）")
            empty.setEnabled(False)
            return
        for p in self.recent_files:
            label = p if len(p) <= 72 else "…" + p[-71:]
            act = self.recent_menu.addAction(label)
            act.setToolTip(p)
            act.triggered.connect(lambda _=False, path=p: self.open_recent_file(path))
        self.recent_menu.addSeparator()
        self.recent_menu.addAction("清空列表", self._clear_recent_files)

    def _clear_recent_files(self):
        self.recent_files = []
        self.settings.remove(KEY_RECENT_FILES)
        self.settings.sync()
        self._rebuild_recent_menu()

    def open_recent_file(self, path):
        if not Path(path).is_file():
            QMessageBox.information(self, "文件不存在",
                                    f"找不到文件（可能已移动或删除）：\n{path}")
            self.recent_files = [p for p in self.recent_files if p != path]
            self.settings.setValue(KEY_RECENT_FILES, self.recent_files)
            self.settings.sync()
            self._rebuild_recent_menu()
            return
        self.load_path(path)

    def _record_disk_state(self):
        try:
            self._disk_mtime = (Path(self.current_file).stat().st_mtime_ns
                                if self.current_file else None)
        except OSError:
            self._disk_mtime = None

    def _watch_current_file(self):
        # 监听父目录而不是文件本身：不占文件句柄，原子替换文件后目录监听依然有效
        dirs = self._fs_watcher.directories()
        if dirs:
            self._fs_watcher.removePaths(dirs)
        self._watch_timer.stop()
        if self.current_file:
            parent = str(Path(self.current_file).resolve().parent)
            if Path(parent).is_dir():
                self._fs_watcher.addPath(parent)

    def _on_dir_changed_signal(self, _dir):
        # 目录里任何文件变动都会触发，防抖后由 mtime 比对过滤无关变化
        if not self._watch_timer.isActive():
            self._watch_timer.start()

    def _check_external_change(self):
        if not self.current_file:
            return
        p = Path(self.current_file)
        parent = str(p.resolve().parent)
        if Path(parent).is_dir() and parent not in self._fs_watcher.directories():
            self._fs_watcher.addPath(parent)
        if not p.is_file():
            return
        try:
            mtime = p.stat().st_mtime_ns
        except OSError:
            return
        if self._disk_mtime is not None and mtime == self._disk_mtime:
            return

        if not self._dirty:
            # 本地没改动：像 VS Code 一样直接静默同步外部更新
            self._reload_from_disk()
            return

        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Warning)
        box.setWindowTitle("文件已被外部修改")
        box.setText(f"{p.name} 已被其他程序修改，而这里有未保存的更改。")
        box.setInformativeText(
            "「重新加载磁盘版本」会丢弃未保存修改；「保留当前修改」则继续编辑当前内容。")
        reload_btn = box.addButton("重新加载磁盘版本", QMessageBox.ButtonRole.DestructiveRole)
        keep_btn = box.addButton("保留当前修改", QMessageBox.ButtonRole.AcceptRole)
        box.setDefaultButton(keep_btn)
        box.exec()
        if box.clickedButton() is reload_btn:
            self._reload_from_disk()
        # 选保留时故意不更新 _disk_mtime：之后按 Ctrl+S 仍会提示「覆盖外部更改」

    def _reload_from_disk(self):
        if not self.current_file:
            return
        try:
            content = read_text_file(self.current_file)
        except Exception as e:
            QMessageBox.critical(self, "重新加载失败", str(e))
            return
        self.editor.setPlainText(content)
        self._set_dirty(False)
        self._update_title()
        self._record_disk_state()
        self._watch_current_file()
        clear_draft()
        if self._tab_id is not None:
            clear_draft_slot(f"tab-{self._tab_id}", self._draft_folder)
        self.render_now()
        self.statusBar().showMessage("已同步磁盘上的外部修改", 3000)

    def _confirm_overwrite_external(self, path):
        """保存前最后防线：磁盘文件相对上次读/写又被外部改过，先问用户。"""
        try:
            disk_mtime = Path(path).stat().st_mtime_ns
        except OSError:
            return True
        if self._disk_mtime is None or disk_mtime == self._disk_mtime:
            return True
        reply = QMessageBox.question(
            self, "磁盘文件已被外部修改",
            f"{Path(path).name} 在磁盘上已被其他程序修改。\n"
            "覆盖保存会丢失那些外部更改，确定仍要保存吗？",
            QMessageBox.StandardButton.Save | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Cancel,
        )
        return reply == QMessageBox.StandardButton.Save

    def new_file(self):
        self._save_current_tab_state()
        self._create_tab(None, "", False)
        self.current_file = None
        self._dirty = False
        self._disk_mtime = None
        self.editor.clear()
        self._update_title()
        self._save_session()
        self.render_now(force=True)

    def _doc_drop_paths(self, mime):
        """只有拖入项全部是本地文档时返回路径，否则返回空列表。"""
        if mime is None or not mime.hasUrls():
            return []
        return doc_paths_from_drop([u.toLocalFile() for u in mime.urls()])

    def _open_dropped_docs(self, paths):
        if not paths:
            return
        opened = self.load_path(str(paths[0]))
        if opened and len(paths) > 1:
            self.statusBar().showMessage(
                f"已打开 {paths[0].name}；一次只能打开一个文件，其余 {len(paths) - 1} 个未处理",
                4000)

    def dragEnterEvent(self, event):                # noqa: N802
        if self._doc_drop_paths(event.mimeData()):
            event.acceptProposedAction()
            return
        super().dragEnterEvent(event)

    def dropEvent(self, event):                     # noqa: N802
        paths = self._doc_drop_paths(event.mimeData())
        if paths:
            event.acceptProposedAction()
            self._open_dropped_docs(paths)
            return
        super().dropEvent(event)

    def load_path(self, path, quiet=False):
        target = str(Path(path).resolve())
        for tab_id, state in self._tab_states.items():
            if state["file"] == target:
                self._activate_tab(tab_id)
                return True
        finder = getattr(QApplication.instance(), "find_window_for_file", None)
        if finder:
            owner = finder(target, self)
            if owner is not None:
                owner.show()
                owner.raise_()
                owner.activateWindow()
                self.statusBar().showMessage("该文件已在另一个窗口中打开", 3000)
                return False
        try:
            content = read_text_file(path)
        except Exception as e:
            if quiet:
                self.statusBar().showMessage(f"无法恢复上次的文件：{e}", 5000)
            else:
                QMessageBox.critical(self, "打开失败", f"无法读取文件（编码或权限问题）：\n{e}")
            return False
        self._save_current_tab_state()
        self._create_tab(target, content, False)
        self.current_file = target
        self._dirty = False
        self._disk_mtime = None
        self._loading_tab = True
        self.editor.setPlainText(content)
        self._loading_tab = False
        self._set_dirty(False)
        self._update_title()
        self._record_disk_state()
        self._watch_current_file()
        self._save_current_tab_state()
        self._remember_recent(self.current_file)
        if not quiet:
            clear_draft()
            if self._tab_id is not None:
                clear_draft_slot(f"tab-{self._tab_id}", self._draft_folder)
            self._save_session()
        self.reveal_in_tree(self.current_file)
        self.render_now(force=True)
        return True

    def open_file(self):
        start = ""
        if getattr(self, "folder_root", None):
            start = str(self.folder_root)
        elif self.current_file:
            start = str(Path(self.current_file).parent)
        path, _ = QFileDialog.getOpenFileName(
            self, "打开 Markdown 文件", start,
            "Markdown (*.md *.markdown);;文本 (*.txt);;所有文件 (*)")
        if not path:
            return
        self.load_path(path)

# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
"""打开 / 保存 / 拖放 / 文件夹树与文件操作。

这一块决定「用户的字会不会丢」，边界写死在这里：

- 关闭窗口、切标签页、打开另一个文件之前都要过 `_confirm_discard()`，
  只有明确选了"不保存"才放行；
- 保存只写临时文件再替换，中途崩了不会留下半截文件；
- 文件树右键菜单里的新建 / 重命名 / 删除都在写入前做路径冲突检查，
  删除进回收站（`send2trash` 不可用时才真删），指向被删路径的标签页一并关掉；
- 监听父目录而不是文件本身：不占文件句柄，原子替换后监听依然有效。
"""
import os
import subprocess
import sys
from pathlib import Path

from PyQt6.QtCore import QFile, Qt
from PyQt6.QtWidgets import (
    QApplication,
    QFileDialog,
    QInputDialog,
    QLineEdit,
    QMenu,
    QMessageBox,
)

from .config import (
    KEY_RECENT_FILES,
    KEY_THEME,
    KEY_TOOLBAR,
    KEY_UI_GEOMETRY,
    KEY_UI_PREVIEW,
    KEY_UI_SIDEBAR,
    KEY_UI_SPLITTER,
)
from .files import (
    create_doc_file,
    create_folder,
    live_paths,
    normalize_doc_name,
    path_is_within,
    remove_path_prefix,
    rename_entry,
    replace_path_prefix,
    resolve_new_folder_parent,
    validate_folder_name,
    write_text_file,
)
from .recovery import clear_draft, clear_draft_slot, clear_draft_slots
from .workspace import load_workspace, save_workspace


class FileOpsMixin:
    """打开 / 保存 / 拖放与文件树操作。"""

    def _confirm_discard(self):
        if not getattr(self, "_dirty", False):
            return True
        name = Path(self.current_file).name if self.current_file else "未命名文档"
        reply = QMessageBox.question(
            self,
            "保存更改？",
            f"{name} 中有未保存的更改。",
            QMessageBox.StandardButton.Save
            | QMessageBox.StandardButton.Discard
            | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Save,
        )
        if reply == QMessageBox.StandardButton.Cancel:
            return False
        if reply == QMessageBox.StandardButton.Discard:
            self._set_dirty(False)
            return True
        return self.save_file()

    def closeEvent(self, event):
        self._save_current_tab_state()
        for index in range(self.doc_tabs.count()):
            tab_id = self.doc_tabs.tabData(index)
            state = self._tab_states.get(tab_id)
            if state and state["dirty"]:
                self._activate_tab(tab_id)
                if not self._confirm_discard():
                    event.ignore()
                    return
        clear_draft()          # 走到这里说明内容已保存或用户确认丢弃
        clear_draft_slots(self._draft_folder)
        self._save_session()
        self._save_view_state()
        event.accept()

    def _save_view_state(self):
        try:
            self.session_store.setValue(KEY_UI_GEOMETRY, self.saveGeometry())
            self.session_store.setValue(KEY_UI_SPLITTER, self.splitter.saveState())
            if getattr(self, "focus_mode", False):
                # 专注模式是临时状态，别把"隐藏"写成用户的布局偏好
                sidebar, preview = self._focus_prev or (True, True)
            else:
                sidebar, preview = self.sidebar.isVisible(), self.preview.isVisible()
            self.session_store.setValue(KEY_UI_SIDEBAR, sidebar)
            self.session_store.setValue(KEY_UI_PREVIEW, preview)
            self.session_store.setValue(KEY_TOOLBAR, self.format_bar_visible)
            self.settings.setValue(KEY_THEME, self.theme_name)
            self.session_store.sync()
        except Exception:
            pass

    def _restore_view_state(self):
        """上次的窗口大小、分栏比例、面板显隐。取不到就用默认值。"""
        def as_bool(key, default=True):
            raw = self.session_store.value(key, default)
            if isinstance(raw, bool):
                return raw
            return str(raw).strip().lower() not in ("false", "0", "no", "off", "")

        try:
            geo = self.session_store.value(KEY_UI_GEOMETRY)
            if geo is not None:
                self.restoreGeometry(geo)
            state = self.session_store.value(KEY_UI_SPLITTER)
            if state is not None:
                self.splitter.restoreState(state)
            self.sidebar.setVisible(as_bool(KEY_UI_SIDEBAR))
            self.preview.setVisible(as_bool(KEY_UI_PREVIEW))
            toolbar = as_bool(KEY_TOOLBAR, self.format_bar_visible)
            self.format_bar_visible = toolbar
            self.format_bar.setVisible(toolbar)
            act = getattr(self, "act_toolbar", None)
            if act is not None:
                act.blockSignals(True)
                act.setChecked(toolbar)
                act.blockSignals(False)
        except Exception:
            pass

    def open_folder(self):
        start = str(getattr(self, "folder_root", None) or Path.home())
        folder = QFileDialog.getExistingDirectory(self, "打开文件夹", start)
        if not folder:
            return
        self.load_folder(folder)

    def load_folder(self, folder, reveal=True):
        root = Path(folder)
        if not root.is_dir():
            return
        self.folder_root = root
        if root not in self.folder_roots:
            self.folder_roots.append(root)
        self._rebuild_workspace_menu()
        self._refresh_workspace_tree()
        self._remember_recent_folder(root)
        self.fs_model.setRootPath(str(root))
        self.file_tree.setRootIndex(
            self.tree_proxy.mapFromSource(self.fs_model.index(str(root))))
        for col in range(1, self.fs_model.columnCount()):
            self.file_tree.hideColumn(col)
        if self.tree_filter.text():
            self.tree_filter.clear()          # 换文件夹时别让旧筛选词挡住新内容
        else:
            self._apply_tree_filter()
        if reveal:
            self.sidebar.setVisible(True)
            self.show_side_page(0)
        else:
            # 恢复会话时尊重上次的分栏显隐，只刷新文件页的空状态
            self.show_side_page(self.side_stack.currentIndex())
        self._refresh_view_actions()
        self._save_session()
        self._refresh_workspace_tree()
        if hasattr(self, "search_panel"):
            self.search_panel.on_folder_changed()
        self.statusBar().showMessage(f"已打开文件夹 {root.name}", 2500)

    def _switch_folder_root(self, folder):
        root = Path(folder)
        if not root.is_dir():
            return
        self.folder_root = root
        self.fs_model.setRootPath(str(root))
        self.file_tree.setRootIndex(
            self.tree_proxy.mapFromSource(self.fs_model.index(str(root))))
        self._refresh_file_page_state()
        self._rebuild_workspace_menu()
        if hasattr(self, "search_panel"):
            self.search_panel.on_folder_changed()
        self._save_session()

    def _rebuild_workspace_menu(self):
        menu = getattr(self, "workspace_menu", None)
        if menu is None:
            return
        menu.clear()
        menu.addAction("打开工作区…", self.open_workspace_file)
        menu.addAction("保存工作区…", self.save_workspace_file)
        menu.addSeparator()
        if not self.folder_roots:
            empty = menu.addAction("（暂无工作区目录）")
            empty.setEnabled(False)
            return
        for root in self.folder_roots:
            act = menu.addAction(root.name)
            act.setCheckable(True)
            act.setChecked(root == getattr(self, "folder_root", None))
            act.triggered.connect(
                lambda _=False, path=str(root): self._switch_folder_root(path))
        menu.addSeparator()
        recent_menu = menu.addMenu("最近工作区")
        live = live_paths(self.recent_workspaces)
        if not live:
            empty = recent_menu.addAction("（暂无记录）")
            empty.setEnabled(False)
        else:
            for path in live:
                act = recent_menu.addAction(Path(path).name)
                act.setToolTip(path)
                act.triggered.connect(
                    lambda _=False, p=path: self._open_workspace(p))

    def save_workspace_file(self):
        if not self.folder_roots:
            QMessageBox.information(self, "没有工作区目录",
                                    "请先打开至少一个文件夹，再保存工作区。")
            return
        path, _ = QFileDialog.getSaveFileName(
            self, "保存工作区", "workspace.nibmark-workspace.json",
            "Nibmark 工作区 (*.nibmark-workspace.json)")
        if not path:
            return
        if not path.lower().endswith(".nibmark-workspace.json"):
            path += ".nibmark-workspace.json"
        try:
            save_workspace(path, self.folder_roots, self.folder_root)
        except Exception as e:
            QMessageBox.critical(self, "保存工作区失败", str(e))
            return
        self.workspace_file = str(Path(path).resolve())
        self._remember_recent_workspace(path)
        self._update_title()
        self.statusBar().showMessage(f"已保存工作区：{Path(path).name}", 3000)

    def open_workspace_file(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "打开工作区", "", "Nibmark 工作区 (*.nibmark-workspace.json)")
        if not path:
            return
        self._open_workspace(path)

    def _open_workspace(self, path):
        try:
            roots, active = load_workspace(path)
        except Exception as e:
            QMessageBox.critical(self, "打开工作区失败", str(e))
            return
        valid_roots = [root for root in roots if Path(root).is_dir()]
        if not valid_roots:
            QMessageBox.warning(self, "工作区为空",
                                "工作区中的根目录都不存在或已移动。")
            return
        self.workspace_file = str(Path(path).resolve())
        self.folder_roots = []
        self.folder_root = None
        for root in valid_roots:
            self.load_folder(root, reveal=False)
        if active and Path(active).is_dir():
            self._switch_folder_root(active)
        else:
            self._switch_folder_root(valid_roots[0])
        self.sidebar.setVisible(True)
        self.show_side_page(0)
        self._refresh_workspace_tree()
        self._remember_recent_workspace(path)
        self._update_title()
        self.statusBar().showMessage(
            f"已打开工作区：{Path(path).name}", 3000)

    def _tree_path(self, index):
        """树里的索引来自筛选代理，取路径要先换回源模型。"""
        if not index or not index.isValid():
            return None
        try:
            src = self.tree_proxy.mapToSource(index)
            raw = self.fs_model.filePath(src) if src.isValid() else ""
        except Exception:
            return None
        return Path(raw) if raw else None

    def reveal_in_tree(self, path):
        """打开文件后，如果它在当前文件夹里，就在树里选中它。"""
        if not getattr(self, "folder_root", None):
            self._refresh_file_page_state()
            return
        self._update_tree_crumb()
        try:
            p = Path(path).resolve()
            if self.folder_root.resolve() not in p.parents:
                return
            src = self.fs_model.index(str(p))
            if src.isValid():
                idx = self.tree_proxy.mapFromSource(src)
                if idx.isValid():
                    self.file_tree.setCurrentIndex(idx)
                    self.file_tree.scrollTo(idx)
        except Exception:
            pass

    def on_tree_activated(self, index):
        path = self._tree_path(index)
        if path is not None and path.is_file():
            self.load_path(str(path))

    def _selected_tree_path(self):
        return self._tree_path(self.file_tree.currentIndex())

    def show_tree_menu(self, pos):
        """文件树右键菜单（仿 VS Code）：新建、重命名、删除、在资源管理器中显示。"""
        root = getattr(self, "folder_root", None)
        if not root:
            return
        idx = self.file_tree.indexAt(pos)
        clicked = self._tree_path(idx) if idx.isValid() else None
        target = clicked or self._selected_tree_path()
        menu = QMenu(self)
        act_new_file = menu.addAction("新建文件…")
        act_new_folder = menu.addAction("新建文件夹…")
        act_rename = act_delete = act_reveal = act_copy = None
        if target is not None:
            menu.addSeparator()
            act_rename = menu.addAction("重命名…")
            act_delete = menu.addAction("移到回收站")
            act_reveal = menu.addAction("在资源管理器中显示")
            act_copy = menu.addAction("复制路径")
        chosen = menu.exec(self.file_tree.viewport().mapToGlobal(pos))
        if chosen is None:
            return
        if chosen is act_new_file or chosen is act_new_folder:
            parent = resolve_new_folder_parent(root, clicked or target)
            if parent is None:
                parent = Path(root)
            if chosen is act_new_file:
                self.new_file_in(parent)
            else:
                self.new_folder(parent)
        elif chosen is act_rename:
            self.rename_tree_target(target)
        elif chosen is act_delete:
            self.delete_tree_target(target)
        elif chosen is act_reveal:
            self.reveal_in_explorer(target)
        elif chosen is act_copy:
            QApplication.clipboard().setText(str(target))

    def show_workspace_menu(self, pos):
        """工作区树右键菜单：对任意根目录下的文件/目录执行同一套操作。"""
        item = self.workspace_tree.itemAt(pos)
        if item is None:
            return
        target_text = item.data(0, Qt.ItemDataRole.UserRole)
        if not target_text:
            return
        target = Path(target_text)
        top = item
        while top.parent() is not None:
            top = top.parent()
        root_text = top.data(0, Qt.ItemDataRole.UserRole)
        root = Path(root_text) if root_text else None
        if root is None:
            return
        menu = QMenu(self)
        act_new_file = menu.addAction("新建文件…")
        act_new_folder = menu.addAction("新建文件夹…")
        menu.addSeparator()
        act_rename = menu.addAction("重命名…")
        act_delete = menu.addAction("移到回收站")
        act_reveal = menu.addAction("在资源管理器中显示")
        act_copy = menu.addAction("复制路径")
        chosen = menu.exec(self.workspace_tree.viewport().mapToGlobal(pos))
        if chosen is None:
            return
        if chosen is act_new_file or chosen is act_new_folder:
            parent = resolve_new_folder_parent(root, target)
            if parent is None:
                parent = root
            if chosen is act_new_file:
                self.new_file_in(parent)
            else:
                self.new_folder(parent)
            self._refresh_workspace_tree()
        elif chosen is act_rename:
            self.rename_tree_target(target)
            self._refresh_workspace_tree()
        elif chosen is act_delete:
            if self.delete_tree_target(target):
                self._remove_deleted_tabs(target)
                self._refresh_workspace_tree()
        elif chosen is act_reveal:
            self.reveal_in_explorer(target)
        elif chosen is act_copy:
            QApplication.clipboard().setText(str(target))

    def new_file_in(self, parent):
        """在指定目录下新建 Markdown 文件并打开；名称非法或重名时原地重试。"""
        parent = Path(parent)
        name = ""
        while True:
            where = parent.name or str(parent)
            name, ok = QInputDialog.getText(
                self, "新建文件", f"在「{where}」中新建文件：",
                QLineEdit.EchoMode.Normal, name)
            if not ok:
                return None
            try:
                filename = normalize_doc_name(name)
            except ValueError as e:
                QMessageBox.warning(self, "名称不可用", str(e))
                continue
            target = parent / filename
            if target.exists():
                QMessageBox.warning(
                    self, "名称不可用", f"「{filename}」已存在，请换一个名称。")
                name = ""
                continue
            try:
                created = create_doc_file(parent, name)
            except ValueError as e:
                QMessageBox.warning(self, "名称不可用", str(e))
                continue
            except OSError as e:
                QMessageBox.critical(self, "新建文件失败", str(e))
                return None
            break
        self.load_path(str(created))
        self._reveal_folder(created)
        self.statusBar().showMessage(f"已创建 {created.name}", 2500)
        return created

    def rename_tree_target(self, target):
        """重命名文件树里选中的文件或文件夹，并同步当前文档与最近打开列表。"""
        target = Path(target)
        if not target.exists():
            return None
        old = str(target)
        new_name, ok = QInputDialog.getText(
            self, "重命名", f"将「{target.name}」重命名为：",
            QLineEdit.EchoMode.Normal, target.name)
        if not ok:
            return None
        try:
            new_path = rename_entry(target, new_name)
        except ValueError as e:
            QMessageBox.warning(self, "名称不可用", str(e))
            return None
        except FileExistsError as e:
            QMessageBox.warning(self, "名称不可用", str(e))
            return None
        except OSError as e:
            QMessageBox.critical(self, "重命名失败", str(e))
            return None
        if str(new_path) == old:
            return new_path
        self._sync_paths_after_move(old, str(new_path))
        self._reveal_folder(new_path)
        self.statusBar().showMessage(f"已重命名为 {new_path.name}", 2500)
        return new_path

    def delete_tree_target(self, target):
        """把文件或文件夹移到回收站（可恢复）。删除前先确认。"""
        target = Path(target)
        if not target.exists():
            return False
        if target.resolve() == Path(self.folder_root).resolve():
            QMessageBox.information(self, "不能删除", "不能删除当前打开的根文件夹。")
            return False
        kind = "文件夹" if target.is_dir() else "文件"
        reply = QMessageBox.question(
            self, f"删除{kind}",
            f"要把{kind}「{target.name}」移到回收站吗？\n"
            "（在系统回收站里可以恢复）",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if reply != QMessageBox.StandardButton.Yes:
            return False
        dirty_tabs = []
        for tab_id, state in self._tab_states.items():
            path = state.get("file")
            if path and path_is_within(path, str(target)) and state.get("dirty"):
                dirty_tabs.append(tab_id)
        for tab_id in dirty_tabs:
            self._activate_tab(tab_id)
            if not self._confirm_discard():
                return False
        # 当前打开的文档被删除：先放弃未保存状态，避免之后误写回磁盘
        cur = self.current_file
        if cur and path_is_within(cur, str(target)):
            self.current_file = None
            self._set_dirty(False)
            self._record_disk_state()
            self._watch_current_file()
            self._update_title()
        ok = QFile.moveToTrash(str(target))
        if not ok:
            QMessageBox.warning(self, "删除失败", f"无法把「{target.name}」移到回收站。")
            return False
        self.recent_files = remove_path_prefix(self.recent_files, str(target))
        self.settings.setValue(KEY_RECENT_FILES, self.recent_files)
        self._rebuild_recent_menu()
        self.statusBar().showMessage(f"已移到回收站：{target.name}", 2500)
        return True

    def reveal_in_explorer(self, target):
        """在系统资源管理器中显示指定文件或文件夹。"""
        if not target:
            return
        p = Path(target)
        try:
            if sys.platform.startswith("win"):
                if p.is_dir():
                    os.startfile(str(p))
                else:
                    subprocess.Popen(["explorer", "/select,", str(p)])
            elif sys.platform == "darwin":
                args = ["open", "-R", str(p)] if p.is_file() else ["open", str(p)]
                subprocess.Popen(args)
            else:
                subprocess.Popen(["xdg-open", str(p if p.is_dir() else p.parent)])
        except Exception as e:
            QMessageBox.information(self, "打开位置", f"{p}\n\n{e}")

    def _sync_paths_after_move(self, old, new):
        """重命名后被移动的路径：当前文档、最近打开列表一起改到新位置。"""
        if self.current_file and path_is_within(self.current_file, old):
            self.current_file = replace_path_prefix([self.current_file], old, new)[0]
            self._update_title()
            self._record_disk_state()
            self._watch_current_file()
        for state in self._tab_states.values():
            path = state.get("file")
            if path and path_is_within(path, old):
                state["file"] = replace_path_prefix([path], old, new)[0]
        new_roots = []
        for root in getattr(self, "folder_roots", []):
            if path_is_within(str(root), old):
                new_roots.append(Path(replace_path_prefix(
                    [str(root)], old, new)[0]))
            else:
                new_roots.append(root)
        self.folder_roots = new_roots
        if self.folder_root and path_is_within(str(self.folder_root), old):
            active = replace_path_prefix([str(self.folder_root)], old, new)[0]
            self._switch_folder_root(active)
        self.recent_files = replace_path_prefix(self.recent_files, old, new)
        self.settings.setValue(KEY_RECENT_FILES, self.recent_files)
        self._rebuild_recent_menu()
        self._refresh_workspace_tree()
        self._save_session()

    def _remove_deleted_tabs(self, target):
        """删除文件/目录后移除所有指向该路径的标签页，避免残留死路径。"""
        target_text = str(target)
        remove_ids = []
        for tab_id, state in self._tab_states.items():
            path = state.get("file")
            if path and path_is_within(path, target_text):
                remove_ids.append(tab_id)
        for tab_id in remove_ids:
            index = -1
            for i in range(self.doc_tabs.count()):
                if self.doc_tabs.tabData(i) == tab_id:
                    index = i
                    break
            if index >= 0:
                self.doc_tabs.removeTab(index)
            self._tab_states.pop(tab_id, None)
            if tab_id == self._tab_id:
                self._tab_id = None
        if self.doc_tabs.count() == 0:
            self._create_tab(None, "", False)
        elif self._tab_id is None:
            next_index = max(0, min(0, self.doc_tabs.count() - 1))
            self.doc_tabs.setCurrentIndex(next_index)
            self._activate_tab(self.doc_tabs.tabData(next_index))

    def new_folder(self, parent=None):
        """在文件树当前选中位置下新建文件夹，名称非法或重名时原地重试。"""
        root = getattr(self, "folder_root", None)
        if not root:
            QMessageBox.information(
                self, "新建文件夹",
                "请先打开一个文件夹（文件 → 打开文件夹…），再在它里面新建文件夹。")
            return None
        if parent is None:
            parent = resolve_new_folder_parent(root, self._selected_tree_path())
        if parent is None:
            parent = Path(root)

        name = ""
        while True:
            where = parent.name or str(parent)
            name, ok = QInputDialog.getText(
                self, "新建文件夹", f"在「{where}」中新建文件夹：",
                QLineEdit.EchoMode.Normal, name)
            if not ok:
                return None
            error = validate_folder_name(name)
            if error:
                QMessageBox.warning(self, "名称不可用", error)
                continue
            target = parent / name.strip()
            if target.exists():
                QMessageBox.warning(
                    self, "名称不可用", f"「{target.name}」已存在，请换一个名称。")
                name = ""
                continue
            try:
                created = create_folder(parent, name)
            except ValueError as e:
                QMessageBox.warning(self, "名称不可用", str(e))
                continue
            except OSError as e:
                QMessageBox.critical(self, "新建文件夹失败", str(e))
                return None
            break

        self._reveal_folder(created)
        self.statusBar().showMessage(f"已创建文件夹 {created.name}", 2500)
        return created

    def _reveal_folder(self, folder):
        """展开父目录并在文件树里选中新建的文件夹。"""
        try:
            src = self.fs_model.index(str(folder))
            if not src.isValid():
                return
            ancestors = []
            parent_idx = src.parent()
            while parent_idx.isValid():
                ancestors.append(parent_idx)
                parent_idx = parent_idx.parent()
            for a in reversed(ancestors):
                mapped = self.tree_proxy.mapFromSource(a)
                if mapped.isValid():
                    self.file_tree.expand(mapped)
            idx = self.tree_proxy.mapFromSource(src)
            if idx.isValid():
                self.file_tree.setCurrentIndex(idx)
                self.file_tree.scrollTo(idx)
        except Exception:
            pass

    def save_file(self):
        if not self.current_file:
            return self.save_as_file()
        if not self._confirm_overwrite_external(self.current_file):
            return False
        text = self.current_text()
        try:
            write_text_file(self.current_file, text)
        except Exception as e:
            QMessageBox.critical(self, "保存失败", str(e))
            return False
        self._set_dirty(False)
        self._snapshot_history(text)
        self._record_disk_state()
        self._watch_current_file()   # os.replace 会替换文件本体，重新挂上监听
        clear_draft()
        if self._tab_id is not None:
            clear_draft_slot(f"tab-{self._tab_id}", self._draft_folder)
        self._save_session()
        self.statusBar().showMessage(f"已保存 {Path(self.current_file).name}", 2500)
        self.render_now()          # 内容已是最新时预览自动跳过，不再整页重载
        return True

    def save_as_file(self):
        start_dir = (str(Path(self.current_file).parent) if self.current_file
                     else str(self.folder_root or Path.cwd()))
        default_name = Path(self.current_file).name if self.current_file else "note.md"
        path, _ = QFileDialog.getSaveFileName(
            self, "另存为", str(Path(start_dir) / default_name), "Markdown (*.md)")
        if not path:
            return False
        if not path.lower().endswith((".md", ".markdown")):
            path += ".md"
        target = str(Path(path).resolve())
        if not (self.current_file and target == self.current_file):
            for tab_id, state in self._tab_states.items():
                if tab_id != self._tab_id and state.get("file") == target:
                    QMessageBox.information(
                        self, "文件已在当前窗口打开",
                        "目标路径已在另一个标签页中打开，请先关闭该标签页或选择其他路径。")
                    return False
            finder = getattr(QApplication.instance(),
                             "find_window_for_file", None)
            if finder:
                owner = finder(target, self)
                if owner is not None:
                    owner.show()
                    owner.raise_()
                    owner.activateWindow()
                    QMessageBox.information(
                        self, "文件已在其他窗口打开",
                        "目标路径已在另一个窗口中打开，请先切换到该窗口。")
                    return False
        # 另存为到当前文件本身时，等同保存，同样要过外部修改的 mtime 二次确认
        if self.current_file and target == self.current_file:
            if not self._confirm_overwrite_external(target):
                return False
        text = self.current_text()
        try:
            write_text_file(path, text)
        except Exception as e:
            QMessageBox.critical(self, "保存失败", str(e))
            return False
        self.current_file = str(Path(path).resolve())
        self._set_dirty(False)
        self._snapshot_history(text)
        self._update_title()
        self._record_disk_state()
        self._watch_current_file()
        self._remember_recent(self.current_file)
        clear_draft()
        if self._tab_id is not None:
            clear_draft_slot(f"tab-{self._tab_id}", self._draft_folder)
        self._save_session()
        self.reveal_in_tree(self.current_file)
        self.statusBar().showMessage(f"已保存 {Path(path).name}", 2500)
        self.render_now()
        return True

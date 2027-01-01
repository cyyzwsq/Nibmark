# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
"""侧栏第三页：文件夹全文搜索与批量替换。

面板只负责界面与调度，真正的匹配在 `search.py`、写盘在 `files.py`，
「打开命中的文件」交给 owner（主窗口）的 `open_search_hit`。
"""
from threading import Event

from PyQt6.QtCore import QObject, QSortFilterProxyModel, Qt, QThread, QTimer, pyqtSignal
from PyQt6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QToolButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from .search import (
    excerpt,
    relative_label,
    replace_in_folder,
    search_folder,
    undo_replace,
    write_replace_plans,
)
from .treeinfo import matches as tree_matches
from .treeinfo import normalize_needle


class TreeFilter(QSortFilterProxyModel):
    """按文件名筛选；留空的目录不占用树的位置。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._needle = ""
        # 递归过滤：父目录只要有一个后代命中就留下，空目录不再挂在树上
        self.setRecursiveFilteringEnabled(True)

    @property
    def needle(self):
        return self._needle

    def set_needle(self, text):
        needle = normalize_needle(text)
        if needle != self._needle:
            self._needle = needle
            self.invalidateFilter()

    def filterAcceptsRow(self, row, parent):
        if not self._needle:
            return True
        model = self.sourceModel()
        idx = model.index(row, 0, parent)
        if not idx.isValid():
            return False
        # 目录和文件同一口径：名字命中就留；目录里还有命中项时由递归过滤兜住
        return tree_matches(model.fileName(idx), self._needle)


class SearchWorker(QObject):
    finished = pyqtSignal(object, object)

    def __init__(self, root, query, case_sensitive, whole_word, regex,
                 cancel_event):
        super().__init__()
        self._root = root
        self._query = query
        self._case_sensitive = case_sensitive
        self._whole_word = whole_word
        self._regex = regex
        self._cancel_event = cancel_event

    def search(self):
        try:
            res = search_folder(
                self._root, self._query, self._case_sensitive,
                self._whole_word, self._regex,
                cancel=self._cancel_event.is_set)
            self.finished.emit(res, None)
        except Exception as e:
            self.finished.emit(None, e)


class SearchPanel(QWidget):
    """侧栏第三页：在打开的文件夹里全文搜索，点结果跳到对应行。"""

    DEBOUNCE_MS = 320

    def __init__(self, owner, parent=None):
        super().__init__(parent)
        self._owner = owner
        self._result = None
        self._generation = 0
        self._cancel_event = None
        self._thread = None
        self._undo_plans = []

        box = QVBoxLayout(self)
        box.setContentsMargins(8, 8, 8, 6)
        box.setSpacing(6)

        self.edit = QLineEdit()
        self.edit.setPlaceholderText("在文件夹中搜索…")
        self.edit.setClearButtonEnabled(True)
        self.edit.returnPressed.connect(self.run_search)
        self.edit.textChanged.connect(self._on_text_changed)
        box.addWidget(self.edit)

        opts = QHBoxLayout()
        opts.setSpacing(4)

        def opt(text, tip):
            b = QToolButton()
            b.setObjectName("searchOpt")
            b.setText(text)
            b.setToolTip(tip)
            b.setCheckable(True)
            b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setMinimumWidth(34)
            b.toggled.connect(self._on_option_changed)
            opts.addWidget(b)
            return b

        self.case_box = opt("Aa", "区分大小写")
        self.whole_box = opt("全词", "全词匹配（只对英文单词生效，中文按原文匹配）")
        self.regex_box = opt("正则", "按正则表达式匹配；替换模板里可以用 \\1 引用分组")
        self.regex_box.toggled.connect(
            lambda on: self.whole_box.setEnabled(not on))
        opts.addStretch(1)
        box.addLayout(opts)

        repl_row = QHBoxLayout()
        repl_row.setSpacing(6)
        self.replace_edit = QLineEdit()
        self.replace_edit.setPlaceholderText("替换为…（留空即删除）")
        self.replace_edit.setClearButtonEnabled(True)
        self.replace_edit.returnPressed.connect(self.replace_all)
        repl_row.addWidget(self.replace_edit, 1)
        self.replace_btn = QToolButton()
        self.replace_btn.setObjectName("searchOpt")
        self.replace_btn.setText("替换全部")
        self.replace_btn.setToolTip("在整个文件夹里替换（先给预览，确认后才写文件）")
        self.replace_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.replace_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.replace_btn.clicked.connect(self.replace_all)
        repl_row.addWidget(self.replace_btn)
        self.undo_btn = QToolButton()
        self.undo_btn.setObjectName("searchOpt")
        self.undo_btn.setText("撤销")
        self.undo_btn.setToolTip("撤销上一次文件夹替换，把原文写回去")
        self.undo_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.undo_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.undo_btn.clicked.connect(self.undo_last_replace)
        self.undo_btn.setVisible(False)
        repl_row.addWidget(self.undo_btn)
        box.addLayout(repl_row)

        hint_row = QHBoxLayout()
        hint_row.setContentsMargins(0, 0, 0, 0)
        hint_row.setSpacing(6)
        self.hint = QLabel("输入关键词，回车搜索整个文件夹")
        self.hint.setObjectName("searchHint")
        self.hint.setWordWrap(True)
        hint_row.addWidget(self.hint, 1)
        self.cancel_btn = QToolButton()
        self.cancel_btn.setText("取消")
        self.cancel_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.cancel_btn.setVisible(False)
        self.cancel_btn.clicked.connect(self.cancel_search)
        hint_row.addWidget(self.cancel_btn)
        box.addLayout(hint_row)

        self.tree = QTreeWidget()
        self.tree.setObjectName("searchTree")
        self.tree.setHeaderHidden(True)
        self.tree.setFrameShape(QFrame.Shape.NoFrame)
        self.tree.setIndentation(12)
        self.tree.setUniformRowHeights(True)
        self.tree.itemClicked.connect(self._on_item_clicked)
        self.tree.itemActivated.connect(self._on_item_clicked)
        box.addWidget(self.tree, 1)

        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.setInterval(self.DEBOUNCE_MS)
        self.timer.timeout.connect(self.run_search)

    # ------------------------------------------------------------ 触发
    def _on_text_changed(self, _text):
        self.timer.start()

    def _on_option_changed(self, _state):
        if self.edit.text().strip():
            self.timer.start()

    def focus_input(self):
        self.edit.setFocus()
        self.edit.selectAll()

    def on_folder_changed(self):
        """切文件夹后旧结果全部作废，别让人点进别的目录。"""
        self.timer.stop()
        self.cancel_search()
        self.tree.clear()
        self._result = None
        root = getattr(self._owner, "folder_root", None)
        if root:
            self.hint.setText(f"在「{root.name}」里搜索")
        else:
            self.hint.setText("先打开一个文件夹，再搜索")

    def _query(self):
        return self.edit.text().strip()

    def run_search(self):
        self.timer.stop()
        query = self._query()
        self.cancel_search()
        self.tree.clear()
        self._result = None
        if not query:
            self.on_folder_changed()
            return
        root = getattr(self._owner, "folder_root", None)
        if not root:
            self.hint.setText("先打开一个文件夹（文件 → 打开文件夹…），再搜索")
            return
        self._generation += 1
        generation = self._generation
        cancel_event = Event()
        self._cancel_event = cancel_event
        thread = QThread(self)
        worker = SearchWorker(
            root, query, self.case_box.isChecked(),
            self.whole_box.isChecked(), self.regex_box.isChecked(),
            cancel_event)
        worker.moveToThread(thread)
        thread.started.connect(worker.search)
        worker.finished.connect(
            lambda res, error, g=generation, r=root:
            self._search_finished(g, res, error, r))
        worker.finished.connect(lambda *_: thread.quit())
        worker.finished.connect(worker.deleteLater)
        thread.finished.connect(thread.deleteLater)
        self._thread = thread
        self.hint.setText("正在搜索…")
        self.cancel_btn.setVisible(True)
        thread.start()

    def cancel_search(self):
        was_running = self._thread is not None
        self._generation += 1
        if self._cancel_event is not None:
            self._cancel_event.set()
        self._cancel_event = None
        self._thread = None
        self.cancel_btn.setVisible(False)
        if was_running:
            self.hint.setText("已取消搜索")

    def _search_finished(self, generation, res, error, root):
        if generation != self._generation:
            return
        self._thread = None
        self._cancel_event = None
        self.cancel_btn.setVisible(False)
        if error is not None:
            self.hint.setText(str(error))
            return
        self._result = res
        self._fill(res, root)

    # ------------------------------------------------------------ 替换
    def _replace_scope(self):
        """校验「替换」的前提条件，返回 (root, query) 或 None。"""
        query = self._query()
        if not query:
            self.hint.setText("先输入要搜索的内容")
            self.edit.setFocus()
            return None
        root = getattr(self._owner, "folder_root", None)
        if not root:
            self.hint.setText("先打开一个文件夹（文件 → 打开文件夹…），再替换")
            return None
        return root, query

    def replace_all(self):
        scope = self._replace_scope()
        if scope is None:
            return
        root, query = scope
        replacement = self.replace_edit.text()
        try:
            plan = replace_in_folder(
                root, query, replacement,
                case_sensitive=self.case_box.isChecked(),
                whole_word=self.whole_box.isChecked(),
                regex=self.regex_box.isChecked())
        except ValueError as e:
            self.hint.setText(str(e))
            return
        if not plan.plans:
            extra = f"（{len(plan.errors)} 个文件读取或替换失败）" if plan.errors else ""
            self.hint.setText(f"没有可替换的「{query}」（已扫描 {plan.files_scanned} 个文件）{extra}")
            return

        preview = "\n".join(
            f"· {relative_label(p.path, root)}（{p.count} 处）" for p in plan.plans[:8])
        if len(plan.plans) > 8:
            preview += f"\n… 另有 {len(plan.plans) - 8} 个文件"
        if plan.truncated:
            preview += "\n（文件数已达上限，只列前 200 个）"
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Question)
        box.setWindowTitle("替换全部")
        box.setText(f"将在 {len(plan.plans)} 个文件里替换 {plan.total} 处，是否继续？")
        box.setInformativeText("替换前会把原文留在内存里，写完可用「撤销」一键还原。")
        box.setDetailedText(preview)
        yes = box.addButton("替换", QMessageBox.ButtonRole.AcceptRole)
        box.addButton("取消", QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(yes)
        box.exec()
        if box.clickedButton() is not yes:
            return

        try:
            written = write_replace_plans(plan.plans)
        except Exception as e:
            self.hint.setText(f"替换失败：{e}")
            QMessageBox.warning(self, "替换失败", str(e))
            return
        self._undo_plans = written
        self.undo_btn.setVisible(True)
        total = sum(p.count for p in written)
        self._owner.statusBar().showMessage(
            f"已替换 {total} 处 · {len(written)} 个文件，可用「撤销」还原", 8000)
        self.run_search()

    def undo_last_replace(self):
        plans, self._undo_plans = self._undo_plans, []
        if not plans:
            return
        try:
            restored = undo_replace(plans)
        except Exception as e:
            self._undo_plans = plans
            QMessageBox.warning(self, "撤销失败", str(e))
            return
        self.undo_btn.setVisible(False)
        self._owner.statusBar().showMessage(f"已撤销替换，恢复 {restored} 个文件", 6000)
        self.run_search()

    # ------------------------------------------------------------ 结果
    def _fill(self, res, root):
        scanned = res.files_scanned
        if not res.hits:
            self.hint.setText(f"没有找到「{self._query()}」（已扫描 {scanned} 个文件）")
            return
        files = len({h.path for h in res.hits})
        summary = f"{len(res.hits)} 处命中 · {files} 个文件"
        if res.truncated:
            summary += " · 结果已截断"
        if res.files_skipped:
            summary += f" · 跳过 {res.files_skipped} 个非文本文件"
        self.hint.setText(summary)

        groups = {}
        for hit in res.hits:
            groups.setdefault(hit.path, []).append(hit)

        for path, hits in groups.items():
            head = QTreeWidgetItem([f"{relative_label(path, root)}  ·  {len(hits)}"])
            head.setToolTip(0, path)
            font = head.font(0)
            font.setBold(True)
            head.setFont(0, font)
            head.setData(0, Qt.ItemDataRole.UserRole, None)
            self.tree.addTopLevelItem(head)
            head.setExpanded(True)          # 插入之后再展开，否则会被收起
            for hit in hits:
                child = QTreeWidgetItem([f"{hit.line}:{hit.column}  " + excerpt(hit)])
                child.setToolTip(0, hit.text.strip())
                child.setData(0, Qt.ItemDataRole.UserRole,
                              (hit.path, hit.line, hit.column, hit.end - hit.start))
                head.addChild(child)

    def _on_item_clicked(self, item, _column=0):
        data = item.data(0, Qt.ItemDataRole.UserRole)
        if not data:
            item.setExpanded(not item.isExpanded())
            return
        path, line, column, length = data
        self._owner.open_search_hit(path, line, column, length)



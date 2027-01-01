# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
"""查找栏（findbar.FindBar）的界面契约测试。

只构造这一个控件，不碰主窗口（主窗口在 offscreen 下会崩，见 tests 里的说明）。
锁住的是“改样式/改布局时最容易悄悄坏掉”的几件事：信号连到哪个动作、
正则模式下全词匹配要被禁用、计数文案、以及和侧栏文件夹搜索一致的控件类型。
"""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PyQt6.QtWidgets import QApplication, QLineEdit, QToolButton

from nibmark.findbar import FindBar


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def test_return_in_find_field_searches_forward(app):
    bar = FindBar()
    got = []
    bar.goto_requested.connect(got.append)
    bar.find_edit.setText("needle")
    bar.find_edit.returnPressed.emit()
    assert got == [False]        # False = 往后找


def test_arrow_buttons_request_both_directions(app):
    bar = FindBar()
    got = []
    bar.goto_requested.connect(got.append)
    arrows = [b for b in bar.findChildren(QToolButton)
              if b.objectName() == "flatBtn" and b.text() in ("↑", "↓")]
    assert [b.text() for b in arrows] == ["↑", "↓"]
    arrows[0].click()
    arrows[1].click()
    assert got == [True, False]


def test_replace_field_enters_replace_one(app):
    bar = FindBar()
    got = []
    bar.replace_requested.connect(lambda: got.append(1))
    bar.replace_edit.setText("x")
    bar.replace_edit.returnPressed.emit()
    assert got == [1]


def test_replace_all_button_emits_once(app):
    bar = FindBar()
    got = []
    bar.replace_all_requested.connect(lambda: got.append(1))
    btn = [b for b in bar.findChildren(QToolButton) if b.text() == "全部替换"][0]
    btn.click()
    assert got == [1]


def test_regex_mode_disables_whole_word_and_notifies(app):
    bar = FindBar()
    seen = []
    bar.query_changed.connect(lambda: seen.append(1))
    assert bar.whole_box.isEnabled()
    bar.regex_box.setChecked(True)
    assert not bar.whole_box.isEnabled()
    bar.regex_box.setChecked(False)
    assert bar.whole_box.isEnabled()
    assert len(seen) >= 2


def test_count_and_query_reset(app):
    bar = FindBar()
    bar.set_count(3, 17)
    assert bar.find_count.text() == "3/17"
    bar.set_count()
    assert bar.find_count.text() == "0/0"
    bar.set_count(3, 17)
    bar.find_edit.setText("abc")          # 换内容后不能还停在 3/17
    assert bar.find_count.text() == "0/0"


def test_show_mode_reveals_and_selects_the_right_field(app):
    bar = FindBar()
    bar.find_edit.setText("old")
    bar.replace_edit.setText("new")
    assert not bar.isVisible()
    bar.show_mode(True)
    assert bar.isVisible()
    # 打开替换时，替换框内容被全选（方便直接覆盖），查找框不动
    assert bar.replace_edit.selectedText() == "new"
    bar.find_edit.setText("old")
    bar.show_mode(False)
    assert bar.find_edit.selectedText() == "old"
    bar.hide()


def test_controls_match_folder_search_style(app):
    """两条查找入口用同一套控件：输入框带清除按钮，选项是可切换的小按钮。"""
    bar = FindBar()
    for edit in bar.findChildren(QLineEdit):
        assert edit.isClearButtonEnabled()
    opts = [b for b in bar.findChildren(QToolButton) if b.objectName() == "searchOpt"]
    assert [b.text() for b in opts] == ["Aa", "全词", "正则"]
    assert all(b.isCheckable() for b in opts)
    flats = [b for b in bar.findChildren(QToolButton) if b.objectName() == "flatBtn"]
    assert len(flats) == 5                      # ↑ ↓ 替换 全部替换 ✕
    assert all(b.toolTip() for b in flats)       # 图标按钮必须有 tooltip


def test_close_button_emits_close(app):
    bar = FindBar()
    got = []
    bar.close_requested.connect(lambda: got.append(1))
    [b for b in bar.findChildren(QToolButton) if b.text() == "✕"][0].click()
    assert got == [1]

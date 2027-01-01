# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
"""括号与引号的自动配对：补齐、跳过、成对删除。

三条规则，都只作用在"单个可打印字符"上，粘贴、输入法上屏、多字符替换不经过这里：

1. 敲开括号 `(` `[` `{` `` ` `` `"` `'` 时补上后半，光标停中间；后面紧跟文字
   （非空白、非闭括号）时不补，免得 `(word` 变成 `(word)` 还要手动删；
2. 敲闭括号时，如果右边正好是同一个字符，就跳过去而不是再插一个——
   打了前半自动补的后半，再打一次不会变成 `())`；
3. 光标卡在空的 `()` `` `` `` 中间按退格，两个一起删掉。

选中有文字时敲开括号则是"包起来"：`文字` → `(文字)`，选中部分仍然选中。
所有改动都包在一个编辑块里，撤销时算一步。
"""
from PyQt6.QtGui import QTextCursor

# 前半 → 后半。引号两头相同，用同一个字符。
PAIRS = {"(": ")", "[": "]", "{": "}", "`": "`", '"': '"', "'": "'"}
CLOSERS = frozenset(PAIRS.values())
OPENERS = frozenset(PAIRS)


def _peek(cursor):
    """看光标右边那一个字符；行尾或文末返回空串。"""
    doc = cursor.document()
    pos = cursor.position()
    if pos >= doc.characterCount() - 1:      # 末尾还有一个不可见的段落符
        return ""
    probe = QTextCursor(cursor)
    probe.movePosition(QTextCursor.MoveOperation.Right,
                       QTextCursor.MoveMode.KeepAnchor)
    text = probe.selectedText()
    return "\n" if text == "\u2029" else text


def _peek_left(cursor):
    """看光标左边那一个字符。"""
    if cursor.position() <= 0:
        return ""
    probe = QTextCursor(cursor)
    probe.movePosition(QTextCursor.MoveOperation.Left,
                       QTextCursor.MoveMode.KeepAnchor)
    text = probe.selectedText()
    return "\n" if text == "\u2029" else text


def _wrap(cursor, char):
    """把选区用这一对字符包起来，选中部分保持选中。"""
    closer = PAIRS[char]
    start = cursor.selectionStart()
    end = cursor.selectionEnd()
    cursor.beginEditBlock()
    cursor.setPosition(end)
    cursor.insertText(closer)
    cursor.setPosition(start)
    cursor.insertText(char)
    cursor.setPosition(start + 1)
    cursor.setPosition(end + 1, QTextCursor.MoveMode.KeepAnchor)
    cursor.endEditBlock()


def handle_typing(cursor, text):
    """返回 True 表示已经处理掉这次按键，调用方不要再插入字符。"""
    if not text or len(text) != 1:
        return False

    if cursor.hasSelection():
        if text in OPENERS:
            _wrap(cursor, text)
            return True
        return False

    following = _peek(cursor)

    if text in OPENERS:
        if following and not following.isspace() and following not in CLOSERS:
            return False                      # 后面接着字，别自作聪明
        if text == "`" and _peek_left(cursor) == "`":
            return False                      # 代码围栏 ``` 不配对
        cursor.insertText(text + PAIRS[text])
        cursor.movePosition(QTextCursor.MoveOperation.Left)
        return True

    if text in CLOSERS and following == text:
        cursor.movePosition(QTextCursor.MoveOperation.Right)
        return True

    return False


def handle_backspace(cursor):
    """光标在空的一对字符中间时，退格把两个一起删掉。"""
    if cursor.hasSelection():
        return False
    left = _peek_left(cursor)
    if not left or left not in OPENERS:
        return False
    if _peek(cursor) != PAIRS[left]:
        return False
    cursor.beginEditBlock()
    cursor.deletePreviousChar()
    cursor.deleteChar()
    cursor.endEditBlock()
    return True

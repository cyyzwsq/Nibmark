# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
"""自定义快捷键：把每个命令当前的键位存成 JSON，由用户改、按命令名恢复默认。

命令用"槽函数名"当标识（`new_file`、`fmt_bold` 这类），所以键位表能跟着菜单
自动长出条目、也不用维护一份手写清单；代价是槽改名之后旧设置会被忽略、
退回默认键位——宁可退回，也不要把一个不存在的命令套到别的键位上。

存的永远是 Qt 的 PortableText（`Ctrl+Shift+S`），换平台也是同一份写法。
空串表示"这个命令不绑键位"，不是"用默认值"，两者要分开。
"""
import json

from PyQt6.QtGui import QKeySequence

KEY = "ui/shortcuts"


def portable(text):
    """把任意写法的键位整理成 PortableText；空串或认不出的写法返回空串。"""
    raw = (text or "").strip()
    if not raw:
        return ""
    return QKeySequence(raw).toString(
        QKeySequence.SequenceFormat.PortableText)


def parse(raw):
    """读进来的一律当不可信：不是 dict、键值不是字符串都丢掉。"""
    if not raw:
        return {}
    if isinstance(raw, str):
        try:
            data = json.loads(raw)
        except (TypeError, ValueError):
            return {}
    else:
        data = raw
    if not isinstance(data, dict):
        return {}
    out = {}
    for key, value in data.items():
        if isinstance(key, str) and key and isinstance(value, str):
            out[key] = portable(value)
    return out


def dump(mapping):
    """排序后再写，配置文件 diff 起来干净，也好看。"""
    return json.dumps({k: portable(v) for k, v in sorted(mapping.items())},
                      ensure_ascii=False)


def load(settings, key=KEY):
    return parse(settings.value(key, ""))


def save(settings, mapping, key=KEY):
    settings.setValue(key, dump(mapping))
    settings.sync()


def resolved(defaults, overrides):
    """默认表 + 覆盖表；覆盖表里不认识的命令忽略，避免设置越放越脏。"""
    out = {cid: portable(seq) for cid, seq in defaults.items()}
    for cid, seq in (overrides or {}).items():
        if cid in out:
            out[cid] = portable(seq)
    return out


def conflicts(mapping):
    """返回 [(键位, [命令…])]，同一键位挂了多个命令时给用户提个醒。"""
    groups = {}
    for cid, seq in mapping.items():
        text = portable(seq)
        if not text:
            continue
        groups.setdefault(text, []).append(cid)
    return sorted((seq, ids) for seq, ids in groups.items() if len(ids) > 1)


def describe(mapping, labels=None):
    """把冲突写成一句人话，给状态栏 / 提示框用。"""
    labels = labels or {}
    parts = []
    for seq, ids in conflicts(mapping):
        names = "、".join(labels.get(cid, cid) for cid in ids)
        parts.append(f"{seq} 同时绑给了 {names}")
    return "；".join(parts)

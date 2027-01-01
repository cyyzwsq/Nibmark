# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
"""草稿快照：未保存的内容定期落到用户目录，进程异常退出后下次启动可恢复。

只保留一个槽位（draft.md + draft.json）：
  - 有未保存修改时隔一段时间覆盖写入；
  - 保存 / 打开新文档 / 正常关闭时清掉；
  - 启动时若草稿内容与磁盘不一致，提示用户恢复。
"""
import json
import time
from pathlib import Path
from typing import Optional, Tuple

DRAFT_TEXT = "draft.md"
DRAFT_META = "draft.json"
DRAFT_FOLDER = "drafts"


def draft_dir(scope=None) -> Path:
    from .config import user_data_dir

    base = user_data_dir() / DRAFT_FOLDER
    return base / str(scope) if scope else base


def _folder(folder=None) -> Path:
    return Path(folder) if folder else draft_dir()


def save_draft(text, doc_path=None, cursor=0, folder=None) -> Path:
    """写入草稿与元信息；返回草稿目录。"""
    where = _folder(folder)
    where.mkdir(parents=True, exist_ok=True)
    (where / DRAFT_TEXT).write_text(text or "", encoding="utf-8", newline="")
    meta = {
        "path": str(doc_path) if doc_path else "",
        "cursor": int(cursor or 0),
        "saved_at": time.time(),
    }
    (where / DRAFT_META).write_text(
        json.dumps(meta, ensure_ascii=False), encoding="utf-8")
    return where


def save_draft_slot(draft_id, text, doc_path=None, cursor=0, scroll=0,
                    folder=None) -> Path:
    """把草稿写入独立槽位，供多标签页/多窗口恢复。"""
    safe = "".join(ch for ch in str(draft_id) if ch.isalnum() or ch in "-_")
    if not safe:
        raise ValueError("草稿槽位名称不能为空")
    where = _folder(folder) / safe
    where.mkdir(parents=True, exist_ok=True)
    (where / DRAFT_TEXT).write_text(text or "", encoding="utf-8", newline="")
    meta = {
        "path": str(doc_path) if doc_path else "",
        "cursor": int(cursor or 0),
        "scroll": int(scroll or 0),
        "saved_at": time.time(),
    }
    (where / DRAFT_META).write_text(
        json.dumps(meta, ensure_ascii=False), encoding="utf-8")
    return where


def load_draft(folder=None) -> Optional[Tuple[str, dict]]:
    """读取草稿；不存在、损坏或元信息不是对象时返回 None。"""
    where = _folder(folder)
    try:
        text = (where / DRAFT_TEXT).read_text(encoding="utf-8")
        meta = json.loads((where / DRAFT_META).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(meta, dict):
        return None
    return text, meta


def load_draft_slot(draft_id, folder=None) -> Optional[Tuple[str, dict]]:
    safe = "".join(ch for ch in str(draft_id) if ch.isalnum() or ch in "-_")
    where = _folder(folder) / safe
    try:
        text = (where / DRAFT_TEXT).read_text(encoding="utf-8")
        meta = json.loads((where / DRAFT_META).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(meta, dict):
        return None
    return text, meta


def list_draft_slots(folder=None):
    where = _folder(folder)
    try:
        entries = list(where.iterdir())
    except OSError:
        return []
    return sorted(p.name for p in entries
                  if p.is_dir() and (p / DRAFT_TEXT).is_file()
                  and (p / DRAFT_META).is_file())


def clear_draft(folder=None):
    where = _folder(folder)
    for name in (DRAFT_TEXT, DRAFT_META):
        try:
            (where / name).unlink()
        except OSError:
            pass


def clear_draft_slot(draft_id, folder=None):
    safe = "".join(ch for ch in str(draft_id) if ch.isalnum() or ch in "-_")
    where = _folder(folder) / safe
    for name in (DRAFT_TEXT, DRAFT_META):
        try:
            (where / name).unlink()
        except OSError:
            pass
    try:
        where.rmdir()
    except OSError:
        pass


def clear_draft_slots(folder=None):
    for draft_id in list_draft_slots(folder):
        clear_draft_slot(draft_id, folder)


def should_offer_recovery(text, disk_text) -> bool:
    """草稿有内容，且与磁盘上的同名文件不一致时才值得打扰用户。

    disk_text 为 None 表示磁盘上没有对应文件（未命名文档或文件已删除）。
    """
    body = (text or "").strip()
    if not body:
        return False
    if disk_text is None:
        return True
    return text != disk_text


def draft_summary(meta) -> Tuple[str, str]:
    """返回 (文档名, 保存时间文本)，用于恢复提示。"""
    meta = meta or {}
    raw_path = str(meta.get("path") or "")
    name = Path(raw_path).name if raw_path else "未命名文档"
    stamp = meta.get("saved_at")
    try:
        when = time.strftime("%Y-%m-%d %H:%M", time.localtime(float(stamp)))
    except (TypeError, ValueError, OSError):
        when = "未知时间"
    return name, when


def draft_cursor(meta) -> int:
    try:
        return max(0, int((meta or {}).get("cursor") or 0))
    except (TypeError, ValueError):
        return 0


def draft_scroll(meta) -> int:
    try:
        return max(0, int((meta or {}).get("scroll") or 0))
    except (TypeError, ValueError):
        return 0

# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
"""文档级版本历史：每次保存留一份快照，最多 10 份，可回滚。

放在 `%APPDATA%/Nibmark/history/<路径哈希>/` 下，一个文档一个目录，
文件名就是时间戳，所以列表顺序＝时间顺序，不需要额外的索引文件。

跟 `recovery.py`（草稿）分工不同：草稿只保留"最后一次未保存的内容"，
用来救崩溃；这里是"历次保存过的版本"，用来回滚写坏的那一次。
"""
import difflib
import hashlib
import os
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from .config import user_data_dir

LIMIT = 10                 # 每个文档保留多少份
MAX_SNAPSHOT_BYTES = 4 * 1024 * 1024    # 单份超过 4 MB 不留（大文件不适合整份存）
_NAME_FORMAT = "%Y%m%d-%H%M%S-%f"


def history_root():
    return user_data_dir() / "history"


def key_for(path):
    """文档身份：规范化绝对路径的短哈希，改文件名就等于换了一个历史。"""
    target = os.path.normcase(os.path.abspath(str(path)))
    return hashlib.sha1(target.encode("utf-8")).hexdigest()[:16]


def folder_for(path):
    return history_root() / key_for(path)


@dataclass(frozen=True)
class Snapshot:
    file: str          # 快照文件路径
    when: datetime     # 保存时间
    size: int          # 字节数

    @property
    def label(self):
        return self.when.strftime("%Y-%m-%d %H:%M:%S")

    @property
    def size_text(self):
        if self.size < 1024:
            return f"{self.size} B"
        return f"{self.size / 1024:.1f} KB"


def _snapshot_files(folder):
    try:
        return sorted((p for p in folder.iterdir()
                       if p.is_file() and p.suffix == ".md"), reverse=True)
    except OSError:
        return []


def _parse_when(path):
    stem = path.stem
    try:
        return datetime.strptime(stem, _NAME_FORMAT)
    except ValueError:
        try:
            return datetime.fromtimestamp(path.stat().st_mtime)
        except OSError:
            return datetime.fromtimestamp(0)


def list_snapshots(path):
    """按时间倒序列出该文档的快照。目录不存在时返回空列表。"""
    folder = folder_for(path)
    out = []
    for item in _snapshot_files(folder):
        try:
            size = item.stat().st_size
        except OSError:
            continue
        out.append(Snapshot(str(item), _parse_when(item), size))
    return out


def read_snapshot(snapshot):
    return Path(snapshot.file).read_text(encoding="utf-8")


def save_snapshot(path, text, limit=LIMIT, when=None):
    """保存一份快照；内容与最新一份相同、或大到不适合整份保存时返回 None。"""
    if text is None:
        return None
    data = text.encode("utf-8")
    if len(data) > MAX_SNAPSHOT_BYTES:
        return None
    folder = folder_for(path)
    existing = _snapshot_files(folder)
    if existing:
        try:
            if existing[0].read_text(encoding="utf-8") == text:
                return None            # 和上一版一模一样，别把 10 个位置占满
        except (OSError, UnicodeDecodeError):
            pass
    try:
        folder.mkdir(parents=True, exist_ok=True)
        stamp = (when or datetime.now()).strftime(_NAME_FORMAT)
        target = folder / f"{stamp}.md"
        suffix = 1
        while target.exists():          # 同一微秒内连存两次也要分开
            target = folder / f"{stamp}-{suffix}.md"
            suffix += 1
        target.write_bytes(data)
    except OSError:
        return None                     # 历史目录不可写不该影响保存本身
    _prune(folder, limit)
    return str(target)


def _prune(folder, limit=LIMIT):
    files = _snapshot_files(folder)
    for stale in files[max(0, limit):]:
        try:
            stale.unlink()
        except OSError:
            pass


def prune(path, limit=LIMIT):
    """手动把某个文档的快照裁到 limit 份。"""
    _prune(folder_for(path), limit)


def total_size():
    """历史目录总共占了多少字节，设置页/关于里可以显示。"""
    total = 0
    root = history_root()
    try:
        for dirpath, _dirnames, filenames in os.walk(root):
            for name in filenames:
                try:
                    total += os.path.getsize(os.path.join(dirpath, name))
                except OSError:
                    continue
    except OSError:
        return 0
    return total


def diff_lines(old, new, context=3):
    """返回 (差异行列表, 增行数, 删行数)，供对话框里高亮显示。"""
    old_lines = old.splitlines()
    new_lines = new.splitlines()
    diff = list(difflib.unified_diff(old_lines, new_lines,
                                     fromfile="历史版本", tofile="当前文档",
                                     lineterm="", n=context))
    added = sum(1 for line in diff if line.startswith("+") and not line.startswith("+++"))
    removed = sum(1 for line in diff if line.startswith("-") and not line.startswith("---"))
    return diff, added, removed


def describe(diff, added, removed):
    """给一行中文摘要，没差异时说明原因，避免用户以为快照丢了。"""
    if not diff:
        return "与当前文档完全一致"
    return f"新增 {added} 行 · 删除 {removed} 行"


def cleanup_stale(keep_days=180):
    """清理很久没动过的历史目录（默认半年），返回删除的份数。"""
    cutoff = time.time() - keep_days * 86400
    removed = 0
    root = history_root()
    if not root.is_dir():
        return 0
    for folder in root.iterdir():
        if not folder.is_dir():
            continue
        files = _snapshot_files(folder)
        if not files:
            continue
        newest = 0.0
        for item in files:
            try:
                newest = max(newest, item.stat().st_mtime)
            except OSError:
                continue
        if newest >= cutoff:
            continue
        for item in files:
            try:
                item.unlink()
                removed += 1
            except OSError:
                pass
        try:
            folder.rmdir()
        except OSError:
            pass
    return removed

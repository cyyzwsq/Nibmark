# SPDX-License-Identifier: GPL-3.0-or-later
"""跨文件全文搜索：只做纯逻辑（无 Qt），便于单测与复用。

窗口那边负责输入框、结果树和跳转，这里只回答「哪里命中了几处」。
"""

import os
import re
from dataclasses import dataclass, field
from pathlib import Path

from .files import read_text_file, read_text_with_meta, write_text_file

# 和文件树保持一致：Markdown 与纯文本
TEXT_SUFFIXES = {".md", ".markdown", ".mdown", ".txt"}

# 这些目录永远不进去搜，既省时间也避免污染（版本库、依赖、编辑器缓存）
SKIP_DIRS = {
    ".git", ".hg", ".svn", ".idea", ".vscode", ".obsidian",
    "__pycache__", "node_modules", ".venv", "venv", "dist", "build",
}

MAX_FILE_BYTES = 2 * 1024 * 1024     # 单文件 2 MB 以上直接跳过
MAX_HITS = 500                       # 结果上限，防止大库把界面拖住


@dataclass(frozen=True)
class Hit:
    """一处命中：路径、行号/列号（都从 1 开始）、整行原文与命中在行内的区间。"""

    path: str
    line: int
    column: int
    text: str
    start: int
    end: int


@dataclass
class SearchResult:
    hits: list = field(default_factory=list)
    files_scanned: int = 0
    files_skipped: int = 0
    truncated: bool = False

    def __len__(self):
        return len(self.hits)


def build_pattern(query, case_sensitive=False, whole_word=False, regex=False):
    """把用户输入编译成一个正则；非法表达式抛出 ValueError（消息可直接展示）。"""
    if not query:
        raise ValueError("请输入搜索内容")
    if regex:
        try:
            return re.compile(query)
        except re.error as e:
            raise ValueError(f"正则表达式有误：{e}") from e

    pattern = re.escape(query)
    if whole_word:
        # 只对 ASCII 词字符加边界：中文是连续书写，"全词"对中文没有意义，
        # 用 \b 反而会因为 CJK 也算 \w 而失效（和高亮里的坑一样）。
        if re.match(r"[A-Za-z0-9_]", query[0]):
            pattern = r"(?<![A-Za-z0-9_])" + pattern
        if re.match(r"[A-Za-z0-9_]", query[-1]):
            pattern += r"(?![A-Za-z0-9_])"
    flags = 0 if case_sensitive else re.IGNORECASE
    return re.compile(pattern, flags)


def _scan_text(text, pattern, path, limit, cancel=None):
    """在一段文本里找命中，最多返回 limit 条。"""
    hits = []
    for number, line in enumerate(text.splitlines(), 1):
        if cancel and cancel():
            break
        for m in pattern.finditer(line):
            hits.append(Hit(str(path), number, m.start() + 1, line,
                            m.start(), m.end()))
            if len(hits) >= limit:
                return hits
    return hits


def looks_binary(path):
    """按前 4 KB 里有没有 NUL 判断，避免把 .txt 后缀的二进制文件读进来。"""
    try:
        with open(path, "rb") as f:
            return b"\0" in f.read(4096)
    except OSError:
        return True


def iter_documents(root, max_bytes=MAX_FILE_BYTES, cancel=None):
    """按稳定顺序遍历候选文件；跳过隐藏目录、依赖目录与超大文件。"""
    root = Path(root)
    for dirpath, dirnames, filenames in os.walk(root):
        if cancel and cancel():
            return
        dirnames[:] = sorted(
            d for d in dirnames
            if d not in SKIP_DIRS and not d.startswith(".")
        )
        for name in sorted(filenames):
            p = Path(dirpath) / name
            if p.suffix.lower() not in TEXT_SUFFIXES:
                continue
            try:
                if p.stat().st_size > max_bytes:
                    continue
            except OSError:
                continue
            yield p


def search_folder(root, query, case_sensitive=False, whole_word=False,
                  regex=False, max_hits=MAX_HITS, max_bytes=MAX_FILE_BYTES,
                  cancel=None):
    """在 root 下递归搜索，返回 SearchResult。正则非法时抛 ValueError。"""
    pattern = build_pattern(query, case_sensitive, whole_word, regex)
    result = SearchResult()
    root = Path(root)
    if not root.is_dir():
        return result

    for path in iter_documents(root, max_bytes, cancel):
        if cancel and cancel():
            break
        if looks_binary(path):
            result.files_skipped += 1
            continue
        try:
            text = read_text_file(path)
        except Exception:
            result.files_skipped += 1
            continue
        result.files_scanned += 1
        remaining = max_hits - len(result.hits)
        result.hits.extend(_scan_text(text, pattern, path, remaining, cancel))
        if cancel and cancel():
            break
        if len(result.hits) >= max_hits:
            result.truncated = True
            break
    return result


@dataclass
class FileReplace:
    """一个文件上的替换计划：替换前后全文与命中数，`before` 兼作撤销快照。"""

    path: str
    count: int
    before: str
    after: str
    encoding: str = "utf-8"


@dataclass
class ReplaceResult:
    plans: list = field(default_factory=list)
    files_scanned: int = 0
    files_skipped: int = 0
    errors: list = field(default_factory=list)
    truncated: bool = False

    @property
    def total(self):
        return sum(p.count for p in self.plans)

    def __len__(self):
        return len(self.plans)


def _replacement_callable(replacement, use_regex):
    """正则模式下 `\\1` 要生效，普通模式下替换文本按字面量处理。"""
    if use_regex:
        return replacement
    return lambda _m: replacement


def _check_not_zero_width(pattern):
    """会匹配空串的正则（`^`、`a*` 之类）替换起来等于全文插桩，直接拒绝。"""
    if pattern.match(""):
        raise ValueError("这个表达式能匹配空字符串，无法安全替换，请写得更具体一些")


def replace_in_folder(root, query, replacement, case_sensitive=False,
                      whole_word=False, regex=False,
                      max_files=200, max_bytes=MAX_FILE_BYTES, cancel=None):
    """扫一遍文件夹，算出每个文件替换后的全文，不写盘。

    返回 ReplaceResult：`plans` 里每个文件带 before / after / count / encoding，
    调用方可以先给用户看「会改几个文件、几处」，确认后再 `write_replace_plans`。
    """
    pattern = build_pattern(query, case_sensitive, whole_word, regex)
    _check_not_zero_width(pattern)
    repl = _replacement_callable(replacement, regex)
    result = ReplaceResult()
    root = Path(root)
    if not root.is_dir():
        return result

    for path in iter_documents(root, max_bytes, cancel):
        if cancel and cancel():
            break
        if len(result.plans) >= max_files:
            result.truncated = True
            break
        if looks_binary(path):
            result.files_skipped += 1
            continue
        try:
            text, encoding = read_text_with_meta(path)
        except Exception as e:
            result.files_skipped += 1
            result.errors.append((str(path), str(e)))
            continue
        result.files_scanned += 1
        try:
            after, count = pattern.subn(repl, text)
        except (re.error, IndexError) as e:
            # 正则是合法的，但替换模板里的分组引用不存在；只报这一个文件
            result.errors.append((str(path), f"替换模板有误：{e}"))
            continue
        if count and after != text:
            result.plans.append(FileReplace(str(path), count, text, after, encoding))
    return result


def write_replace_plans(plans):
    """把替换计划写回磁盘（原子写入、保留原编码），返回写成功的计划列表。"""
    written = []
    for plan in plans:
        write_text_file(plan.path, plan.after, plan.encoding)
        written.append(plan)
    return written


def undo_replace(plans):
    """撤销：把 before 写回去，返回恢复的文件数。"""
    restored = 0
    for plan in plans:
        write_text_file(plan.path, plan.before, plan.encoding)
        restored += 1
    return restored


def relative_label(path, root):
    """结果树里显示用的相对路径，Windows 下统一用 /。"""
    try:
        return Path(path).relative_to(root).as_posix()
    except (ValueError, TypeError):
        return Path(path).name


def excerpt(hit, width=72):
    """截一段命中前后的上下文，命中本身用两侧空格标出来，方便扫读。"""
    line = hit.text.replace("\t", "    ")
    start = hit.start
    end = hit.end
    head = line[:start]
    tail = line[end:]
    left = head[-width:] if len(head) > width else head
    right = tail[:width] if len(tail) > width else tail
    prefix = "…" if len(head) > width else ""
    suffix = "…" if len(tail) > width else ""
    body = line[start:end]
    if not body:                     # 零宽匹配（例如 ^）也给个可见标记
        body = "·"
    return f"{prefix}{left}「{body}」{right}{suffix}".strip()

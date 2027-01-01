# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
"""Markdown 文本读写：识别 BOM / 常见编码，原子保存。

不依赖 Qt，方便单独测试。
"""
import os
import tempfile
import time
from pathlib import Path


def add_recent(items, path, limit=10):
    """把路径放到最近打开列表最前面，按规范化路径去重并截断到 limit。"""
    p = str(Path(path))
    key = os.path.normcase(os.path.abspath(p))
    out = [p]
    for old in items or []:
        old_s = str(old)
        if old_s and os.path.normcase(os.path.abspath(old_s)) != key:
            out.append(old_s)
    return out[:limit]


def live_paths(items, check_dir=False):
    """只留下磁盘上还在的路径；顺序不变，坏路径不会让工作台显示一堆死链。"""
    out = []
    for item in items or []:
        try:
            p = Path(str(item))
            ok = p.is_dir() if check_dir else p.is_file()
        except (OSError, ValueError):
            ok = False
        if ok:
            out.append(str(p))
    return out


_FOLDER_BAD_CHARS = set('<>:"/\\|?*')
_WINDOWS_RESERVED = {"CON", "PRN", "AUX", "NUL"} | {
    f"{prefix}{i}" for prefix in ("COM", "LPT") for i in range(1, 10)}


def validate_folder_name(name):
    """校验新建文件夹的名称，合法返回空串，否则返回给用户看的原因。"""
    text = (name or "").strip()
    if not text:
        return "文件夹名称不能为空。"
    if text in (".", ".."):
        return "名称不能是 . 或 .."
    if len(text) > 255:
        return "名称过长（最多 255 个字符）。"
    bad = sorted({ch for ch in text if ch in _FOLDER_BAD_CHARS or ord(ch) < 32})
    if bad:
        shown = " ".join(ch if ord(ch) >= 32 else "控制字符" for ch in bad)
        return f"名称不能包含以下字符：{shown}"
    if text.endswith((" ", ".")):
        return "名称不能以空格或句点结尾。"
    stem = text.split(".")[0].upper()
    if text.upper() in _WINDOWS_RESERVED or stem in _WINDOWS_RESERVED:
        return "该名称是系统保留名，请换一个。"
    return ""


def create_folder(parent, name):
    """在 parent 下新建文件夹；名称非法抛 ValueError，已存在抛 FileExistsError。"""
    text = (name or "").strip()
    error = validate_folder_name(text)
    if error:
        raise ValueError(error)
    target = Path(parent) / text
    target.mkdir(parents=False, exist_ok=False)
    return target


def resolve_new_folder_parent(folder_root, clicked_path=None):
    """仿 VS Code 文件树：点到文件夹在其内新建，点到文件在它所在目录新建，点空白在根目录新建。"""
    if clicked_path:
        p = Path(clicked_path)
        return p if p.is_dir() else p.parent
    if folder_root:
        return Path(folder_root)
    return None


_DOC_SUFFIXES = (".md", ".markdown", ".mdown", ".txt")


def normalize_doc_name(name, default_suffix=".md"):
    """补全文档后缀并校验文件名，返回最终文件名；名称非法抛 ValueError。"""
    text = (name or "").strip()
    error = validate_folder_name(text)
    if error:
        raise ValueError(error)
    if not text.lower().endswith(_DOC_SUFFIXES):
        text = text + default_suffix
    if len(text) > 255:
        raise ValueError("名称过长（最多 255 个字符）。")
    return text


def create_doc_file(parent, name, content=""):
    """在 parent 下新建文档文件；名称非法抛 ValueError，已存在抛 FileExistsError。"""
    filename = normalize_doc_name(name)
    target = Path(parent) / filename
    with open(target, "x", encoding="utf-8", newline="") as f:
        f.write(content)
    return target


def rename_entry(path, new_name):
    """重命名文件或文件夹；文档改名时缺后缀会自动补回原后缀。"""
    p = Path(path)
    text = (new_name or "").strip()
    error = validate_folder_name(text)
    if error:
        raise ValueError(error)
    if p.is_file() and not text.lower().endswith(_DOC_SUFFIXES):
        text += p.suffix or ".md"
    if len(text) > 255:
        raise ValueError("名称过长（最多 255 个字符）。")
    target = p.with_name(text)
    same_key = _path_key(target) == _path_key(p)
    if same_key and str(target) == str(p):
        return p
    if not same_key and target.exists():
        raise FileExistsError(f"「{text}」已存在")
    os.rename(p, target)
    return target


def _path_key(path):
    return os.path.normcase(os.path.abspath(str(path)))


def path_is_within(path, parent):
    """path 是否就是 parent 或位于它的子目录里（按系统大小写规则比较）。"""
    if not path or not parent:
        return False
    kp, kc = _path_key(path), _path_key(parent)
    return kp == kc or kp.startswith(kc + os.sep)


def replace_path_prefix(items, old, new):
    """把列表里等于 old 或以 old 为父目录的路径替换成 new 下的对应路径。"""
    out = []
    for item in items or []:
        s = str(item)
        if not path_is_within(s, old):
            out.append(s)
            continue
        if _path_key(s) == _path_key(old):
            out.append(str(Path(new)))
        else:
            rel = os.path.relpath(s, str(old))
            out.append(str(Path(new) / rel))
    return out


def remove_path_prefix(items, target):
    """去掉列表里等于 target 或以 target 为父目录的路径。"""
    return [str(item) for item in (items or [])
            if not path_is_within(str(item), target)]


def doc_paths_from_drop(paths):
    """拖入内容全部是本地 Markdown 文档时返回这些路径，否则返回空列表。"""
    items = [Path(p) for p in (paths or []) if p]
    if not items:
        return []
    for p in items:
        if not p.is_file() or p.suffix.lower() not in _DOC_SUFFIXES:
            return []
    return items

_BOMS = (
    (b"\xef\xbb\xbf", "utf-8-sig"),
    (b"\xff\xfe\x00\x00", "utf-32"),
    (b"\x00\x00\xfe\xff", "utf-32"),
    (b"\xff\xfe", "utf-16"),
    (b"\xfe\xff", "utf-16"),
)


def read_text_with_meta(path):
    """读文本并报告编码，返回 (text, encoding)。

    有 BOM 时返回的 text 已去掉 BOM，encoding 是能原样写回的编码名
    （`utf-8-sig` / `utf-16` / `utf-32`），批量替换时要靠它保住原文件编码。
    """
    data = Path(path).read_bytes()
    for bom, enc in _BOMS:
        if data.startswith(bom):
            return data.decode(enc), enc
    try:
        return data.decode("utf-8"), "utf-8"
    except UnicodeDecodeError:
        pass
    try:
        return data.decode("gb18030"), "gb18030"
    except UnicodeDecodeError as exc:
        raise UnicodeDecodeError(
            exc.encoding, exc.object, exc.start, exc.end,
            "无法识别文件编码（不是 UTF-8 / UTF-16 / GB18030）",
        ) from None


def read_text_file(path):
    """读取文本文件并去掉 BOM。识别不了编码时抛出 UnicodeDecodeError。"""
    return read_text_with_meta(path)[0]


def write_text_file(path, text, encoding="utf-8"):
    """原子写入文本：先写同目录临时文件，再 os.replace 替换目标。

    `encoding` 默认 UTF-8；批量替换会传原文件的编码（含 BOM 的编码会照原样写回）。

    Windows 上杀软 / 索引器 / 文件监视偶尔会短暂锁住新文件导致 PermissionError，
    对 replace 做有限次短重试，仍失败则清理临时文件并抛错。
    """
    target = Path(path)
    parent = target.parent if str(target.parent) else Path(".")
    fd, tmp_name = tempfile.mkstemp(prefix=f".{target.name}.", suffix=".tmp", dir=str(parent))
    try:
        with os.fdopen(fd, "w", encoding=encoding, newline="") as f:
            f.write(text)
        for attempt in range(6):
            try:
                os.replace(tmp_name, target)
                break
            except PermissionError:
                if attempt == 5:
                    raise
                time.sleep(0.03 * (attempt + 1))
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise

# -*- coding: utf-8 -*-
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

_BOMS = (
    (b"\xef\xbb\xbf", "utf-8-sig"),
    (b"\xff\xfe\x00\x00", "utf-32"),
    (b"\x00\x00\xfe\xff", "utf-32"),
    (b"\xff\xfe", "utf-16"),
    (b"\xfe\xff", "utf-16"),
)


def read_text_file(path):
    """读取文本文件并去掉 BOM。识别不了编码时抛出 UnicodeDecodeError。"""
    data = Path(path).read_bytes()
    for bom, enc in _BOMS:
        if data.startswith(bom):
            return data.decode(enc)
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        pass
    # gb18030 覆盖 gbk 且超集更大；不用 errors="replace"，避免静默产生乱码
    try:
        return data.decode("gb18030")
    except UnicodeDecodeError as exc:
        raise UnicodeDecodeError(
            exc.encoding, exc.object, exc.start, exc.end,
            "无法识别文件编码（不是 UTF-8 / UTF-16 / GB18030）",
        ) from None


def write_text_file(path, text):
    """原子写入 UTF-8 文本：先写同目录临时文件，再 os.replace 替换目标。

    Windows 上杀软 / 索引器 / 文件监视偶尔会短暂锁住新文件导致 PermissionError，
    对 replace 做有限次短重试，仍失败则清理临时文件并抛错。
    """
    target = Path(path)
    parent = target.parent if str(target.parent) else Path(".")
    fd, tmp_name = tempfile.mkstemp(prefix=f".{target.name}.", suffix=".tmp", dir=str(parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as f:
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

# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
"""粘贴 / 插入图片时的落盘策略。

只管路径计算，不碰 Qt：传入图片字节或已存在的源文件路径，
返回 (绝对路径, 写进 Markdown 的链接)。
"""
import datetime
import os
import uuid
from pathlib import Path

# 保存位置
MODE_DOC_ASSETS = "doc_assets"      # 文档同级 assets/
MODE_DOC_FOLDER = "doc_folder"      # 文档同名 .assets/（note.md -> note.assets/）
MODE_CUSTOM = "custom"              # 自定义目录

MODE_LABELS = [
    (MODE_DOC_ASSETS, "文档同级 assets 目录", "note.md -> assets/img_xxx.png"),
    (MODE_DOC_FOLDER, "文档同名文件夹", "note.md -> note.assets/img_xxx.png"),
    (MODE_CUSTOM, "自定义目录", "所有文档的图片都放到这一个目录"),
]

# 文件名规则
NAMING_UUID = "uuid"
NAMING_TIME = "time"
NAMING_ORIGINAL = "original"

NAMING_LABELS = [
    (NAMING_UUID, "随机短 ID", "img_9f3a2c81de.png，不会重名"),
    (NAMING_TIME, "时间戳", "img_20261214_214502.png，按时间排序方便"),
    (NAMING_ORIGINAL, "保留原文件名", "粘贴的图片没有文件名，此时仍用随机 ID"),
]


def target_dir(doc_path, mode: str, custom_dir: str) -> Path:
    """算出这张图片应该放到哪个目录（不一定存在）。"""
    doc = Path(doc_path)
    if mode == MODE_DOC_FOLDER:
        return doc.parent / f"{doc.stem}.assets"
    if mode == MODE_CUSTOM:
        raw = (custom_dir or "").strip().strip('"')
        if raw:
            expanded = os.path.expandvars(os.path.expanduser(raw))
            return Path(expanded)
    return doc.parent / "assets"


def unique_name(folder: Path, naming: str, ext: str, original: str = "") -> str:
    """在 folder 里生成一个不冲突的文件名。"""
    ext = ext if ext.startswith(".") else "." + ext
    if naming == NAMING_TIME:
        stem = datetime.datetime.now().strftime("img_%Y%m%d_%H%M%S")
    elif naming == NAMING_ORIGINAL and original:
        stem = Path(original).stem or "image"
    else:
        stem = f"img_{uuid.uuid4().hex[:10]}"
    name = f"{stem}{ext}"
    i = 1
    while (folder / name).exists():
        name = f"{stem}_{i}{ext}"
        i += 1
    return name


def absolute_link(image_path) -> str:
    """绝对链接写成根路径形式 `/D:/x.png`（保留百分号编码）。

    Windows 盘符路径 `D:/x.png` 会被浏览器解析成 scheme 为 `d:` 的 URL，
    预览里就裂图；写成 `/D:/x.png` 后由页面的 file 基址解析回本地文件，
    同时能通过 HTML 清洗的 scheme 白名单。
    """
    try:
        uri = Path(image_path).resolve().as_uri()     # file:///D:/x.png
    except (OSError, ValueError):
        return Path(image_path).as_posix()
    prefix = "file:///"
    if uri.startswith(prefix):
        return "/" + uri[len(prefix):]
    return Path(image_path).as_posix()


def link_for(image_path, doc_path) -> str:
    """写进 Markdown 的链接：能相对就相对，跨盘符则用绝对路径。"""
    img = Path(image_path)
    try:
        rel = os.path.relpath(img, Path(doc_path).parent)
        return Path(rel).as_posix()
    except ValueError:            # Windows 跨盘
        return absolute_link(img)


def save_bytes(data: bytes, ext: str, doc_path, mode: str, custom_dir: str,
               naming: str, original: str = ""):
    """把图片字节写进目标目录。返回 (绝对路径, 链接)。"""
    folder = target_dir(doc_path, mode, custom_dir)
    folder.mkdir(parents=True, exist_ok=True)
    name = unique_name(folder, naming, ext, original)
    path = folder / name
    with open(path, "wb") as f:
        f.write(data)
    return path, link_for(path, doc_path)


def copy_file(src, doc_path, mode: str, custom_dir: str, naming: str):
    """把已存在的图片文件复制到目标目录。返回 (绝对路径, 链接)。"""
    src = Path(src)
    if not src.is_file():
        raise FileNotFoundError(str(src))
    folder = target_dir(doc_path, mode, custom_dir)
    folder.mkdir(parents=True, exist_ok=True)
    # 源文件已经在目标目录里，就别复制了，直接引用
    try:
        if src.parent.resolve() == folder.resolve():
            return src, link_for(src, doc_path)
    except OSError:
        pass
    name = unique_name(folder, naming, src.suffix.lower() or ".png", src.name)
    path = folder / name
    path.write_bytes(src.read_bytes())
    return path, link_for(path, doc_path)

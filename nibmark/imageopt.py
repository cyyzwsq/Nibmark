# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
"""粘贴 / 拖入图片时的体积控制。

一张 4K 截图动辄 3~8 MB，直接落盘会让笔记目录半年就鼓起来。这里在写入前
按"长边上限"等比缩小再编码：文字截图仍走 PNG，照片走 JPEG（质量 85），
两种都能保住可读性，体积通常降一个数量级。

动图（GIF）与矢量图（SVG）不参与：前者只取首帧会丢动画，后者本来就不大。
"""
from PyQt6.QtCore import QBuffer, QByteArray, Qt
from PyQt6.QtGui import QImage, QImageReader

MAX_EDGE = 1920
JPEG_QUALITY = 85
# 参与压缩的位图格式；gif / svg 明确排除
_RASTER_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".bmp"}
_JPEG_EXTS = {".jpg", ".jpeg"}


def load_image(data: bytes):
    """按 EXIF 方向校正后读入 QImage；读不出返回 None。"""
    if not data:
        return None
    buf = QBuffer()
    buf.setData(QByteArray(data))
    if not buf.open(QBuffer.OpenModeFlag.ReadOnly):
        return None
    reader = QImageReader(buf)
    reader.setAutoTransform(True)
    img = reader.read()
    return None if img.isNull() else img


def _encode(img, fmt, quality=JPEG_QUALITY):
    buf = QBuffer()
    buf.open(QBuffer.OpenModeFlag.WriteOnly)
    ok = img.save(buf, fmt, quality) if fmt == "JPEG" else img.save(buf, fmt)
    buf.close()
    return bytes(buf.data()) if ok else b""


def optimize_bytes(data: bytes, ext: str, max_edge: int = MAX_EDGE,
                   quality: int = JPEG_QUALITY):
    """超过 max_edge 就等比缩小后重新编码。

    返回 (bytes, ext)。不需要压缩、压缩失败或压完反而更大时，原样返回。
    """
    ext = (ext or "").lower()
    if ext and not ext.startswith("."):
        ext = "." + ext
    if ext not in _RASTER_EXTS or max_edge <= 0:
        return data, ext

    img = load_image(data)
    if img is None:
        return data, ext
    if max(img.width(), img.height()) <= max_edge:
        return data, ext

    scaled = img.scaled(
        max_edge, max_edge,
        aspectRatioMode=Qt.AspectRatioMode.KeepAspectRatio,
        transformMode=Qt.TransformationMode.SmoothTransformation,
    )
    if scaled.isNull():
        return data, ext

    if ext in _JPEG_EXTS:
        fmt, out_ext = "JPEG", ext
    elif ext == ".webp":
        fmt, out_ext = "WEBP", ext
    else:                             # png / bmp 统一落成 png
        fmt, out_ext = "PNG", ".png"

    encoded = _encode(scaled, fmt, quality)
    if not encoded or len(encoded) >= len(data):
        return data, ext
    return encoded, out_ext


def optimize_image(img: QImage, max_edge: int = MAX_EDGE,
                   quality: int = JPEG_QUALITY):
    """剪贴板里的 QImage（截图）直接压缩成 PNG 字节。"""
    if img is None or img.isNull():
        return b""
    if max_edge > 0 and max(img.width(), img.height()) > max_edge:
        scaled = img.scaled(max_edge, max_edge,
                            aspectRatioMode=Qt.AspectRatioMode.KeepAspectRatio,
                            transformMode=Qt.TransformationMode.SmoothTransformation)
        if not scaled.isNull():
            img = scaled
    return _encode(img, "PNG")

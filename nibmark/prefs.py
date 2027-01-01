# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
"""偏好的导出与导入：把认识的 QSettings 键装进一份 JSON，换机器时搬过去。

只搬"设置"，不搬最近打开、会话、窗口几何这些跟本机路径绑定的东西——
搬过去只会指向不存在的文件。导入时逐项校验类型，坏值跳过并报出来，
不会因为一个字段写错就把整份设置弄得半死不活。
"""
import json

from .config import (
    KEY_AUTO_PAIR,
    KEY_AUTO_SAVE,
    KEY_FONT_SIZE,
    KEY_IMAGE_COMPRESS,
    KEY_IMAGE_DIR,
    KEY_IMAGE_MODE,
    KEY_IMAGE_NAMING,
    KEY_LINE_NUMBERS,
    KEY_PDF_HEADER,
    KEY_PDF_LANDSCAPE,
    KEY_PDF_MARGIN,
    KEY_PDF_PAGENUM,
    KEY_PDF_PAPER,
    KEY_PREVIEW_WIDTH,
    KEY_SYNTAX_HL,
    KEY_TARGET_WORDS,
    KEY_THEME,
    KEY_TOOLBAR,
    KEY_WORD_WRAP,
    KEY_ZOOM,
)
from .shortcuts import KEY as SHORTCUTS_KEY

FORMAT = "nibmark-prefs"
VERSION = 1

# 键 → 类型。bool 必须写在 int 前面判断，否则 True 会被当成 1 合法。
SPECS = {
    KEY_THEME: str,
    KEY_IMAGE_MODE: str,
    KEY_IMAGE_DIR: str,
    KEY_IMAGE_NAMING: str,
    KEY_IMAGE_COMPRESS: bool,
    KEY_AUTO_SAVE: int,
    KEY_FONT_SIZE: int,
    KEY_WORD_WRAP: bool,
    KEY_SYNTAX_HL: bool,
    KEY_LINE_NUMBERS: bool,
    KEY_AUTO_PAIR: bool,
    KEY_TARGET_WORDS: int,
    KEY_TOOLBAR: bool,
    KEY_ZOOM: float,
    KEY_PREVIEW_WIDTH: int,
    KEY_PDF_PAPER: str,
    KEY_PDF_LANDSCAPE: bool,
    KEY_PDF_MARGIN: int,
    KEY_PDF_PAGENUM: bool,
    KEY_PDF_HEADER: bool,
    SHORTCUTS_KEY: str,          # 自定义键位：存的是 JSON 文本，一个字符串字段
}

# 导入后建议重启才完整生效的键（主题、字号这些改完要重排预览）
NEEDS_RESTART = (KEY_FONT_SIZE, KEY_ZOOM, KEY_PREVIEW_WIDTH)


def _coerce(value, kind):
    """把 QSettings 里的字符串/数字整理成目标类型；做不到就抛 ValueError。"""
    if kind is bool:
        if isinstance(value, bool):
            return value
        if isinstance(value, (int, float)):
            return bool(value)
        text = str(value).strip().lower()
        if text in ("true", "1", "yes", "on"):
            return True
        if text in ("false", "0", "no", "off", ""):
            return False
        raise ValueError(f"不像布尔值：{value!r}")
    if kind is int:
        if isinstance(value, bool):
            return int(value)
        text = str(value).strip()
        number = int(float(text)) if text else 0
        return number
    if kind is float:
        return float(str(value).strip())
    if kind is str:
        return "" if value is None else str(value)
    raise ValueError(f"未知类型：{kind}")


def collect(settings):
    """从 QSettings 里取出所有认识的键，返回 {key: value}（已做类型整理）。"""
    values = {}
    for key, kind in SPECS.items():
        raw = settings.value(key, None)
        if raw is None:
            continue
        try:
            values[key] = _coerce(raw, kind)
        except (TypeError, ValueError):
            continue
    return values


def dump(settings):
    """导出成 JSON 文本（带格式标记与版本号，方便以后兼容旧文件）。"""
    payload = {"format": FORMAT, "version": VERSION, "values": collect(settings)}
    return json.dumps(payload, ensure_ascii=False, indent=2) + "\n"


def parse(text):
    """解析导出的 JSON，返回 {key: value}；结构不对时抛 ValueError。"""
    try:
        data = json.loads(text)
    except json.JSONDecodeError as e:
        raise ValueError(f"不是有效的 JSON：{e}") from e
    if not isinstance(data, dict) or not isinstance(data.get("values"), dict):
        raise ValueError("文件结构不对：缺少 values 字段")
    if data.get("format") not in (None, FORMAT):
        raise ValueError(f"不是 Nibmark 的设置文件（format={data.get('format')!r}）")
    version = data.get("version", VERSION)
    if not isinstance(version, int) or version > VERSION:
        raise ValueError(f"设置文件版本 {version} 比当前程序新，请先升级")
    values = {}
    for key, raw in data["values"].items():
        kind = SPECS.get(key)
        if kind is None:
            continue                       # 老版本或别处带过来的键，忽略
        values[key] = _coerce(raw, kind)    # 类型不对会抛 ValueError 由上层报
    return values


def apply(settings, values):
    """把值写进 QSettings；返回实际写入的键列表。"""
    written = []
    for key, value in values.items():
        if key not in SPECS:
            continue
        settings.setValue(key, value)
        written.append(key)
    settings.sync()
    return written


def summary(values):
    """给确认框用的一行摘要，例如「主题、字号、自动保存…共 14 项」。"""
    names = {
        KEY_THEME: "主题", KEY_FONT_SIZE: "字号", KEY_AUTO_SAVE: "自动保存",
        KEY_ZOOM: "缩放", KEY_PREVIEW_WIDTH: "预览宽度", KEY_IMAGE_MODE: "图片存放",
        KEY_IMAGE_DIR: "图片目录", KEY_IMAGE_NAMING: "图片命名",
        KEY_IMAGE_COMPRESS: "图片压缩", KEY_WORD_WRAP: "自动换行",
        KEY_SYNTAX_HL: "语法高亮", KEY_LINE_NUMBERS: "行号栏",
        KEY_TARGET_WORDS: "写作目标", KEY_TOOLBAR: "格式工具条",
        KEY_PDF_PAPER: "PDF 纸张", KEY_PDF_LANDSCAPE: "PDF 方向",
        KEY_PDF_MARGIN: "PDF 边距", KEY_PDF_PAGENUM: "PDF 页码",
        KEY_PDF_HEADER: "PDF 页眉",
        SHORTCUTS_KEY: "自定义键位",
    }
    picked = [names[k] for k in values if k in names][:4]
    extra = len(values) - len(picked)
    head = "、".join(picked) if picked else "无"
    return f"{head}{'…' if extra > 0 else ''} 共 {len(values)} 项"

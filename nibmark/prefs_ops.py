# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
"""偏好读写的统一入口。

窗口里散落着十几处 `settings.value(...)`，以前每处都自己 try/except、
都自己取 min/max。现在集中在这里：读坏了回落默认值、越界就夹到合法区间，
窗口只拿结果用，不再关心 QSettings 把值存成了字符串还是布尔。

新增一个偏好的顺序：config.py 里加 KEY_* → 这里加 _load_xxx → 用它的地方直接调。
"""
from .config import (
    DEFAULT_FONT_SIZE,
    FONT_SIZE_MAX,
    FONT_SIZE_MIN,
    KEY_FONT_SIZE,
    KEY_PDF_HEADER,
    KEY_PDF_LANDSCAPE,
    KEY_PDF_MARGIN,
    KEY_PDF_PAGENUM,
    KEY_PDF_PAPER,
    KEY_PREVIEW_WIDTH,
    KEY_TARGET_WORDS,
    KEY_ZOOM,
    PREVIEW_WIDTH_DEFAULT,
    PREVIEW_WIDTH_MAX,
    PREVIEW_WIDTH_MIN,
    TARGET_WORDS_MAX,
    ZOOM_MAX,
    ZOOM_MIN,
)
from .pdf_dialog import PAPERS as PDF_PAPERS


class PrefsMixin:
    """偏好读写的统一入口。"""

    def _load_flag(self, key, default=True):
        raw = self.settings.value(key, default)
        if isinstance(raw, bool):
            return raw
        return str(raw).strip().lower() not in ("false", "0", "no", "off", "")

    def _load_target_words(self):
        try:
            value = int(self.settings.value(KEY_TARGET_WORDS, 0))
        except (TypeError, ValueError):
            value = 0
        return max(0, min(TARGET_WORDS_MAX, value))

    def _load_font_size(self):
        try:
            value = int(self.settings.value(KEY_FONT_SIZE, DEFAULT_FONT_SIZE))
        except (TypeError, ValueError):
            value = DEFAULT_FONT_SIZE
        return max(FONT_SIZE_MIN, min(FONT_SIZE_MAX, value))

    def _load_zoom(self):
        try:
            value = float(self.settings.value(KEY_ZOOM, 1.0))
        except (TypeError, ValueError):
            value = 1.0
        return max(ZOOM_MIN, min(ZOOM_MAX, round(value, 2)))

    def _load_preview_width(self):
        try:
            value = int(self.settings.value(KEY_PREVIEW_WIDTH, PREVIEW_WIDTH_DEFAULT))
        except (TypeError, ValueError):
            value = PREVIEW_WIDTH_DEFAULT
        if value == 0:
            return 0                      # 铺满
        if value < 0:
            return PREVIEW_WIDTH_DEFAULT
        return max(PREVIEW_WIDTH_MIN, min(PREVIEW_WIDTH_MAX, value))

    def _load_pdf_options(self):
        """读回上次用的 PDF 版式；任何一项坏掉都回落默认值，不让导出失败。"""
        paper = str(self.settings.value(KEY_PDF_PAPER, "A4") or "A4")
        if paper not in {key for key, _ in PDF_PAPERS}:
            paper = "A4"
        try:
            margin = int(self.settings.value(KEY_PDF_MARGIN, 12))
        except (TypeError, ValueError):
            margin = 12
        return {
            "paper": paper,
            "landscape": self._load_flag(KEY_PDF_LANDSCAPE, False),
            "margin": margin if margin in (12, 20, 25) else 12,
            "page_number": self._load_flag(KEY_PDF_PAGENUM, True),
            "title_header": self._load_flag(KEY_PDF_HEADER, False),
        }

    def _save_pdf_options(self, options):
        self.settings.setValue(KEY_PDF_PAPER, options["paper"])
        self.settings.setValue(KEY_PDF_LANDSCAPE, options["landscape"])
        self.settings.setValue(KEY_PDF_MARGIN, options["margin"])
        self.settings.setValue(KEY_PDF_PAGENUM, options["page_number"])
        self.settings.setValue(KEY_PDF_HEADER, options["title_header"])
        self.settings.sync()


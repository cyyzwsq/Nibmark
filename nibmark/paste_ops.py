# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
"""粘贴、拖入与插图：把剪贴板里的东西变成 Markdown。

几条硬约束（改这里之前先读一遍）：

- 剪贴板里是位图时先落地成文件再插 `![](相对路径)`，绝不写 base64，
  否则文档几秒就膨胀到没法用；
- HTML 片段一律先转 Markdown（htmlmd.py），只保留标题、列表、表格、代码等结构；
- 未保存的新文档插图，图片先落到默认图片目录，等首次保存再按偏好迁移；
- 粘贴路径、拖入文件都走 `doc_paths_from_drop` 白名单，只认文档后缀。
"""

from pathlib import Path

from PyQt6.QtCore import (
    QBuffer,
    QByteArray,
)
from PyQt6.QtGui import QImage
from PyQt6.QtWidgets import (
    QMessageBox,
)

from .htmlmd import html_to_markdown
from .imageopt import (
    optimize_bytes,
    optimize_image,
)
from .images import (
    MODE_CUSTOM,
    absolute_link,
    copy_file,
    save_bytes,
)


class PasteMixin:
    """粘贴 / 拖放 / 插入图片与链接。"""

    _IMG_EXTS = (".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".svg")

    def _can_insert_mime(self, mime):
        return mime.hasImage() or mime.hasText() or mime.hasUrls() or mime.hasHtml()

    def _can_save_image_here(self):
        """文档未保存时，只有配好了非空的自定义目录才允许直接落盘。"""
        if self.current_file:
            return True
        return self.image_mode == MODE_CUSTOM and bool(self.image_dir.strip())

    def _need_doc_warning(self):
        QMessageBox.information(
            self, "先保存文档",
            "当前图片存放方式需要文档路径来计算位置。请先保存文档，\n"
            "或在「文件 → 设置…」里改成固定的自定义图片目录。")
        return

    def _insert_image(self, link, alt="图片"):
        label = (alt or "图片").replace("]", r"\]").replace("\n", " ")
        if any(ch.isspace() for ch in link):
            self.editor.textCursor().insertText(f"![{label}](<{link}>)")
        else:
            self.editor.textCursor().insertText(f"![{label}]({link})")

    def _insert_link(self, text, link):
        if any(ch.isspace() for ch in link):
            link = f"<{link}>"
        self.editor.textCursor().insertText(f"[{text}]({link})")

    def _adjust_link_for_unsaved(self, path, link):
        """未保存文档时相对路径没有参照目录，退用绝对路径保证能显示。"""
        return link if self.current_file else absolute_link(path)

    def _insert_mime(self, mime):
        if mime.hasImage():
            if not self._can_save_image_here():
                self._need_doc_warning()
                return
            img = mime.imageData()
            if not isinstance(img, QImage):
                return
            if self.image_compress:
                data, ext = optimize_image(img), ".png"
            else:
                buf = QByteArray()
                dev = QBuffer(buf)
                dev.open(QBuffer.OpenModeFlag.WriteOnly)
                img.save(dev, "PNG")
                dev.close()
                data, ext = bytes(buf), ".png"
            if not data:
                return
            doc_for_dir = self.current_file or str(Path(self.image_dir) / "_unsaved_.md")
            try:
                path, link = save_bytes(data, ext, doc_for_dir,
                                        self.image_mode, self.image_dir,
                                        self.image_naming)
            except Exception as e:
                QMessageBox.warning(self, "保存失败", f"图片写入失败：{e}")
                return
            self._insert_image(self._adjust_link_for_unsaved(path, link), alt="截图")
            self.statusBar().showMessage("图片已保存", 3000)
            return

        if mime.hasUrls():
            handled = False
            for u in mime.urls():
                local = u.toLocalFile()
                if not local:
                    # 网络地址：带图片后缀才按图片插入，普通网页链接插成超链接
                    if Path(u.path()).suffix.lower() in self._IMG_EXTS:
                        self._insert_image(u.toString())
                    else:
                        self._insert_link(u.toString(), u.toString())
                    handled = True
                    continue
                src = Path(local)
                if src.suffix.lower() in self._IMG_EXTS:
                    if not self._can_save_image_here():
                        self._need_doc_warning()
                        return
                    try:
                        path, link = self._store_image_file(src)
                        self._insert_image(self._adjust_link_for_unsaved(path, link),
                                           alt=src.stem)
                    except Exception as e:
                        self.statusBar().showMessage(f"复制失败：{e}", 4000)
                else:
                    # 非图片文件插入普通文件链接，不再伪装成图片
                    self._insert_link(src.name, src.as_posix())
                handled = True
            if handled:
                return

        # 从网页复制的富文本：转成等价的 Markdown，别把链接和格式一起丢掉
        if mime.hasHtml():
            markdown = html_to_markdown(mime.html())
            if markdown.strip():
                self.editor.textCursor().insertText(markdown)
                self.statusBar().showMessage("已按 Markdown 粘贴（保留链接与格式）", 3000)
                return

        if mime.hasText():
            self.editor.textCursor().insertText(mime.text())

    def _store_image_file(self, src):
        """拖入的图片：需要压缩时重新编码写入，否则保持原样复制。"""
        data = src.read_bytes()
        ext = src.suffix.lower()
        if not self.image_compress:
            return copy_file(src, self.current_file or src, self.image_mode,
                             self.image_dir, self.image_naming)
        new_data, new_ext = optimize_bytes(data, ext)
        if new_data is data:                 # 不需要压（或压不动）：走原来的复制
            return copy_file(src, self.current_file or src, self.image_mode,
                             self.image_dir, self.image_naming)
        doc_for_dir = self.current_file or str(Path(self.image_dir) / "_unsaved_.md")
        return save_bytes(new_data, new_ext, doc_for_dir, self.image_mode,
                          self.image_dir, self.image_naming, original=src.name)


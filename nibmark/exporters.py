# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
"""导出 PDF / HTML / Word 的整条链路。

PDF 是异步的：预览页需要先把 Mermaid、字体、KaTeX 全部渲染完才能打印，
所以这里用「记下目标 → 轮询 renderDone → printToPdf → 补页码」四段式收尾，
中途可取消，且上一次没写完时不允许再发起新的导出。

以 mixin 形式挂在 NibmarkWindow 上，依赖窗口的 editor / preview / pdf_options。
"""
import time
from pathlib import Path

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QFileDialog, QMessageBox, QProgressDialog

from .config import WORK_DIR
from .docx_export import write_docx
from .pdf_dialog import PdfExportDialog, build_layout
from .pdfinfo import page_count
from .pdfstamp import FOOTER_TEMPLATE, stamp_pdf
from .refcheck import missing_images
from .render import (
    inline_local_images,
    page_html,
    render_markdown,
    standalone_page_html,
)


class ExportMixin:
    """超长文档的「导出成别的格式」部分。"""

    # ------------------------------------------------------------ 图片检查
    def _image_base_dir(self):
        if self.current_file:
            return Path(self.current_file).resolve().parent
        return WORK_DIR

    def _confirm_missing_images(self):
        """导出前检查本地图片是否都在；缺图时让用户选择继续或回去补。"""
        missing = missing_images(self.current_text(), self._image_base_dir())
        if not missing:
            return True
        shown = missing[:8]
        detail = "\n".join(f"第 {line} 行：{target}" for line, target in shown)
        if len(missing) > len(shown):
            detail += f"\n… 还有 {len(missing) - len(shown)} 处"
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Warning)
        box.setWindowTitle("有图片找不到")
        box.setText(f"这篇文档里有 {len(missing)} 张图片找不到，导出后会缺图。")
        box.setInformativeText(
            "继续导出会在对应位置留空白；也可以先回到文档把图片补上再导出。")
        box.setDetailedText(detail)
        go = box.addButton("仍然导出", QMessageBox.ButtonRole.AcceptRole)
        box.addButton("返回修改", QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(go)
        box.exec()
        return box.clickedButton() is go

    # ------------------------------------------------------------ PDF
    def export_pdf(self):
        if self._pending_pdf:               # 上一次导出还没收尾
            self.statusBar().showMessage("上一个 PDF 还在生成，请稍候", 2500)
            return
        if not self._confirm_missing_images():
            return
        dlg = PdfExportDialog(self, **self.pdf_options)
        if not dlg.exec():
            return
        options = dlg.options()
        if dlg.should_remember():
            self.pdf_options = options
            self._save_pdf_options(options)

        suggested = "output.pdf"
        if self.current_file:
            suggested = str(Path(self.current_file).with_suffix(".pdf"))
        path, _ = QFileDialog.getSaveFileName(self, "导出 PDF", suggested, "PDF (*.pdf)")
        if not path:
            return
        if not path.lower().endswith(".pdf"):
            path += ".pdf"
        # 页面是异步渲染的：先记下目标，等预览与 Mermaid / 字体真正就绪再打印
        self._pending_pdf = path
        self._pdf_options = options
        self._pdf_pages = 0
        self._pdf_token += 1
        self._pdf_deadline = time.monotonic() + 15.0
        self._pdf_timer.stop()
        self._show_pdf_progress("正在准备版面…")
        self.statusBar().showMessage("正在生成 PDF …", 0)
        self.render_now(force=True)

    def _show_pdf_progress(self, text):
        dlg = QProgressDialog(text, "取消", 0, 0, self)
        dlg.setWindowTitle("导出 PDF")
        dlg.setWindowModality(Qt.WindowModality.NonModal)
        dlg.setMinimumDuration(0)
        dlg.setAutoClose(False)
        dlg.setAutoReset(False)
        dlg.setMinimumWidth(320)
        dlg.canceled.connect(self.cancel_export_pdf)
        dlg.show()
        self._pdf_progress = dlg

    def _close_pdf_progress(self):
        dlg, self._pdf_progress = self._pdf_progress, None
        if dlg is not None:
            dlg.close()
            dlg.deleteLater()

    def cancel_export_pdf(self):
        """取消导出：停掉轮询、清掉目标，已经打出来的文件不动。"""
        if not self._pending_pdf:
            return
        self._pending_pdf = None
        self._pdf_options = None
        self._pdf_token += 1
        self._pdf_timer.stop()
        self._close_pdf_progress()
        self.statusBar().showMessage("已取消导出 PDF", 3000)

    def _poll_pdf_ready(self):
        if not self._pending_pdf:
            return
        if time.monotonic() > self._pdf_deadline:
            self._print_pdf()
            return
        self.preview.page().runJavaScript(
            "window.__nib ? !!window.__nib.renderDone : true",
            self._on_pdf_ready_flag,
        )

    def _on_pdf_ready_flag(self, ready):
        if not self._pending_pdf:
            return
        if ready or time.monotonic() > self._pdf_deadline:
            self._pdf_timer.stop()
            if ready:
                # 顺手量一下正文高度，换算成页数写进提示
                token = self._pdf_token
                self.preview.page().runJavaScript(
                    "window.__nibPageEstimate ? window.__nibPageEstimate() : 0",
                    lambda pages, t=token: self._on_page_estimate(pages, t))
            else:
                self._print_pdf()
        elif not self._pdf_timer.isActive():
            self._pdf_timer.start(150)

    def _on_page_estimate(self, pages, token=None):
        if not self._pending_pdf:
            return
        if token is not None and token != self._pdf_token:
            return
        try:
            self._pdf_pages = max(0, int(pages))
        except (TypeError, ValueError):
            self._pdf_pages = 0
        if self._pdf_pages:
            self.statusBar().showMessage(
                f"正在生成 PDF（约 {self._pdf_pages} 页）…", 0)
            if self._pdf_progress is not None:
                self._pdf_progress.setLabelText(
                    f"正在生成 PDF（约 {self._pdf_pages} 页）…")
        self._print_pdf()

    def _print_pdf(self):
        self._pdf_timer.stop()
        target, self._pending_pdf = self._pending_pdf, None
        options, self._pdf_options = self._pdf_options, None
        if not target:
            return
        if options is None:
            options = self.pdf_options
        layout = build_layout(options.get("paper", "A4"),
                              options.get("landscape", False),
                              options.get("margin", 12))
        if self._pdf_progress is not None:
            self._pdf_progress.setLabelText("正在写入 PDF…")
        self.preview.page().printToPdf(target, layout)
        self._pdf_pending_after = (target, options)

    def _on_pdf_written(self, path, ok):
        self._close_pdf_progress()
        if not ok:
            self.statusBar().clearMessage()
            QMessageBox.warning(self, "导出失败", f"PDF 写入失败：{path}")
            return
        options = {}
        pending = getattr(self, "_pdf_pending_after", None)
        if pending and pending[0] == path:
            options = pending[1]
        self._pdf_pending_after = None
        want_footer = bool(options.get("page_number"))
        want_header = bool(options.get("title_header"))
        stamped = False
        if want_footer or want_header:
            title = ""
            if want_header:
                title = Path(self.current_file).stem if self.current_file else "未命名文档"
            result = stamp_pdf(path, title=title,
                               template=FOOTER_TEMPLATE if want_footer else "")
            stamped = bool(result.get("ok"))
            if not result.get("ok") and result.get("reason") == "no_pypdf":
                self.statusBar().showMessage(
                    "未装 pypdf，PDF 已导出但没有页码（pip install pypdf 后重试）", 6000)
        pages = page_count(path) or self._pdf_pages
        parts = []
        if pages:
            parts.append(f"共 {pages} 页")
        if stamped:
            parts.append("已加页码" if want_footer else "已加页眉")
        suffix = (" · " + " · ".join(parts)) if parts else ""
        self.statusBar().showMessage(f"已导出 PDF：{Path(path).name}{suffix}", 5000)

    # ------------------------------------------------------------ HTML / Word
    def export_html(self):
        body, _ = render_markdown(self.current_text())
        path, _ = QFileDialog.getSaveFileName(self, "导出 HTML", "output.html", "HTML (*.html)")
        if not path:
            return
        if not path.lower().endswith((".html", ".htm")):
            path += ".html"
        if not self._confirm_missing_images():
            return
        theme = self.current_theme()
        extra = self.highlight_css_for(self.theme_name)
        body, inlined, skipped = inline_local_images(
            body, self._image_base_dir())
        try:
            doc = standalone_page_html(body, theme, extra)
        except OSError:
            # libs/ 不完整时退回带 CDN 引用的版本，至少不会导出失败
            doc = page_html(body, theme, self.assets, extra)
        try:
            with open(path, "w", encoding="utf-8") as f:
                f.write(doc)
        except Exception as e:
            QMessageBox.critical(self, "导出失败", str(e))
            return
        detail = f"已导出 HTML · {inlined} 张本地图片已内联"
        if skipped:
            detail += f" · {skipped} 张未内联（远程 / data / 缺失 / 超 20 MB）"
        self.statusBar().showMessage(detail, 4000)

    def export_word(self):
        path, _ = QFileDialog.getSaveFileName(
            self, "导出 Word", "output.docx", "Word 文档 (*.docx)")
        if not path:
            return
        if not path.lower().endswith(".docx"):
            path += ".docx"
        if not self._confirm_missing_images():
            return
        try:
            stats = write_docx(self.current_text(), path,
                               self._image_base_dir(), Path(path).stem)
        except Exception as e:
            QMessageBox.critical(self, "导出失败", f"Word 写入失败：{e}")
            return
        detail = f"{stats.paragraphs} 段"
        if stats.images:
            detail += f" · {stats.images} 张图"
        if stats.tables:
            detail += f" · {stats.tables} 个表"
        self.statusBar().showMessage(
            f"已导出 Word：{Path(path).name} · {detail}", 4000)

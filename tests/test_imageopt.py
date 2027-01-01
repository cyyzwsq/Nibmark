# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
"""大图自动压缩：只动位图，不改动图与矢量图。"""
import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtCore import QBuffer  # noqa: E402
from PyQt6.QtGui import QColor, QImage  # noqa: E402
from PyQt6.QtWidgets import QApplication  # noqa: E402

from nibmark.imageopt import MAX_EDGE, load_image, optimize_bytes, optimize_image  # noqa: E402


def _image(width, height, fmt="PNG"):
    img = QImage(width, height, QImage.Format.Format_RGB32)
    img.fill(QColor("#3366cc"))
    buf = QBuffer()
    buf.open(QBuffer.OpenModeFlag.WriteOnly)
    img.save(buf, fmt)
    buf.close()
    return bytes(buf.data())


class OptimizeBytesTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_small_image_is_returned_untouched(self):
        data = _image(400, 300)
        out, ext = optimize_bytes(data, ".png")
        self.assertIs(out, data)
        self.assertEqual(ext, ".png")

    def test_large_png_is_scaled_to_max_edge(self):
        data = _image(3000, 1500)
        out, ext = optimize_bytes(data, ".png", max_edge=1000)
        self.assertEqual(ext, ".png")
        self.assertLess(len(out), len(data))
        img = load_image(out)
        self.assertEqual(img.width(), 1000)
        self.assertEqual(img.height(), 500)

    def test_gif_is_never_touched(self):
        data = b"GIF89a-not-really"
        out, ext = optimize_bytes(data, ".gif")
        self.assertIs(out, data)
        self.assertEqual(ext, ".gif")

    def test_svg_is_never_touched(self):
        data = b"<svg xmlns='http://www.w3.org/2000/svg'></svg>"
        out, ext = optimize_bytes(data, ".svg")
        self.assertIs(out, data)

    def test_bmp_is_converted_to_png(self):
        data = _image(2400, 1200, fmt="BMP")
        out, ext = optimize_bytes(data, ".bmp", max_edge=800)
        self.assertEqual(ext, ".png")
        self.assertEqual(load_image(out).width(), 800)

    def test_jpeg_keeps_extension(self):
        data = _image(2400, 1200, fmt="JPG")
        out, ext = optimize_bytes(data, ".jpg", max_edge=800)
        self.assertEqual(ext, ".jpg")
        self.assertEqual(load_image(out).height(), 400)

    def test_broken_bytes_are_returned_as_is(self):
        data = b"not an image"
        out, ext = optimize_bytes(data, ".png")
        self.assertIs(out, data)
        self.assertEqual(ext, ".png")

    def test_quality_zero_is_not_crashing(self):
        out, ext = optimize_bytes(_image(2000, 1000), ".png", max_edge=0)
        self.assertEqual(ext, ".png")

    def test_max_edge_constant(self):
        self.assertGreaterEqual(MAX_EDGE, 1024)


class OptimizeQImageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_screenshot_is_scaled(self):
        img = QImage(3000, 2000, QImage.Format.Format_RGB32)
        img.fill(QColor("#ffffff"))
        data = optimize_image(img, max_edge=1200)
        self.assertTrue(data.startswith(b"\x89PNG"))
        self.assertEqual(load_image(data).width(), 1200)

    def test_null_image_returns_empty(self):
        self.assertEqual(optimize_image(QImage()), b"")


if __name__ == "__main__":
    unittest.main()

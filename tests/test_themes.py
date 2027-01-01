# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
"""主题表的一致性：字段齐全、颜色可派生、Pygments 样式名有效。"""
import unittest

from pygments.styles import get_all_styles

from nibmark.themes import (
    THEME_ORDER,
    THEMES,
    absolutize_css_urls,
    blended,
    build_qss,
    is_dark_color,
)

REQUIRED = ("label", "dark", "pyg", "bg", "fg", "sub", "line", "accent",
            "code_bg", "code_fg", "quote_border", "quote_fg", "th_bg",
            "mermaid_bg", "panel", "toolbar", "hover")


class ThemeTableTests(unittest.TestCase):
    def test_order_covers_every_theme(self):
        self.assertEqual(sorted(THEME_ORDER), sorted(THEMES))
        self.assertEqual(len(THEME_ORDER), len(set(THEME_ORDER)))

    def test_required_keys_present(self):
        for name, theme in THEMES.items():
            missing = [k for k in REQUIRED if k not in theme]
            self.assertFalse(missing, f"{name} 缺少 {missing}")
            empty = [k for k in REQUIRED if k != "dark" and not theme.get(k)]
            self.assertFalse(empty, f"{name} 的空字段 {empty}")

    def test_dark_flag_matches_background_luminance(self):
        for name, theme in THEMES.items():
            self.assertEqual(theme["dark"], is_dark_color(theme["bg"]),
                             f"{name} 的 dark 标记与底色不符")

    def test_pygments_styles_exist(self):
        known = set(get_all_styles())
        for name, theme in THEMES.items():
            self.assertIn(theme["pyg"], known, f"{name} 的代码配色 {theme['pyg']} 不存在")

    def test_light_themes_do_not_use_dark_code_style(self):
        """亮色主题配深色代码配色会变成浅底浅字，这里守住这条线。"""
        dark_only = {"monokai", "dracula", "one-dark", "nord", "nord-darker",
                     "gruvbox-dark", "material", "native", "vim", "zenburn",
                     "paraiso-dark", "night-owl", "stata-dark", "solarized-dark",
                     "github-dark", "fruity", "inkpot", "rrt", "igor"}
        for name, theme in THEMES.items():
            if not theme["dark"]:
                self.assertNotIn(theme["pyg"], dark_only, f"{name} 用了深色代码配色")

    def test_removed_themes_are_gone(self):
        for name in ("solarized-light", "solarized-dark", "catppuccin-latte", "gruvbox"):
            self.assertNotIn(name, THEMES)
        self.assertEqual(set(THEME_ORDER), {
            "default", "github", "notion", "dracula", "nord",
            "catppuccin-mocha", "one-dark",
        })

    def test_build_qss_renders_for_every_theme(self):
        for name, theme in THEMES.items():
            qss = build_qss(theme)
            self.assertIn(theme["bg"], qss, f"{name} 的 QSS 没带上底色")
            self.assertNotIn("%(", qss, f"{name} 的 QSS 有未替换的占位符")


class ColorHelperTests(unittest.TestCase):
    def test_blended_mixes_towards_foreground(self):
        self.assertEqual(blended("#000000", "#ffffff", 0.5), "#808080")
        self.assertEqual(blended("#ffffff", "#000000", 0.0), "#ffffff")

    def test_blended_tolerates_short_hex(self):
        self.assertEqual(blended("#fff", "#000", 0.5), "#808080")

    def test_blended_bad_input_returns_background(self):
        self.assertEqual(blended("not-a-color", "#000", 0.2), "not-a-color")

    def test_is_dark_color(self):
        self.assertTrue(is_dark_color("#000000"))
        self.assertFalse(is_dark_color("#ffffff"))
        self.assertFalse(is_dark_color("broken"))


class CssHelperTests(unittest.TestCase):
    def test_is_dark_and_blended_support_rgb_strings(self):
        self.assertTrue(is_dark_color("rgb(30, 30, 30)"))
        self.assertFalse(is_dark_color("rgb(250, 250, 250)"))
        self.assertEqual(blended("rgb(255, 0, 0)", "#000000", 0.5), "#800000")

    def test_absolutize_css_urls_only_rewrites_relative_urls(self):
        import tempfile
        from pathlib import Path
        base = Path(tempfile.mkdtemp())
        (base / "bg.png").write_bytes(b"x")
        css = 'a{background:url("bg.png")} b{background:url(https://x.com/a.png)} c{background:url(data:image/png;base64,AA)}'
        out = absolutize_css_urls(css, base)
        self.assertIn((base / "bg.png").as_uri(), out)
        self.assertIn('url("https://x.com/a.png")', out)
        self.assertIn('url("data:image/png;base64,AA")', out)


if __name__ == "__main__":
    unittest.main()

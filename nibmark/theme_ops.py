# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
"""主题：内置主题 + themes/*.css 自定义主题的加载、分组、切换与应用。

规则（也是这块最容易踩的地方）：

- 自定义 CSS 只从两处读：随包内嵌的 `themes/`、用户目录 `%APPDATA%/Nibmark/themes/`，
  同名时用户目录后读覆盖；与内置主题撞名一律加 `custom:` 前缀，绝不抢占内置 key。
- CSS 里的相对 url() 在读取时就改写成 file:// 绝对路径，否则预览页取不到图。
- 主题里的主色从 CSS 里正则提取（body 背景 / --bg、--fg、--accent），
  取不到就回落到中性色，再用 `blended()` 派生面板、边框、代码块等衍生色。
- 分组展示：内置主题、随包样式（bundled）、我的主题（user），空组不出现。

以 mixin 形式挂在 NibmarkWindow 上，依赖窗口的 settings / theme_combo / theme_menu。
"""
import re

from PyQt6.QtGui import QAction, QActionGroup, QColor, QPalette
from PyQt6.QtWidgets import QApplication

from .config import BUILTIN_THEME_DIR, KEY_THEME, THEME_DIR
from .themes import (
    THEME_ORDER,
    THEMES,
    absolutize_css_urls,
    blended,
    build_qss,
    is_dark_color,
)


class ThemeMixin:
    """主题文件扫描、分组、切换与 QSS/调色板应用。"""

    # ------------------------------------------------------------ 加载
    def _theme_source_dirs(self):
        """内置主题目录 + 用户主题目录（去重，用户目录后读可覆盖同名自定义主题）。"""
        dirs = []
        for d in (BUILTIN_THEME_DIR, THEME_DIR):
            try:
                if d.exists() and all(d.resolve() != x.resolve() for x in dirs):
                    dirs.append(d)
            except OSError:
                continue
        return dirs

    def reload_theme_files(self):
        """扫描内置与用户 themes/*.css、themes/highlight/*.css（不重启即可生效）。"""
        self.custom_themes = {}
        self.custom_origin = {}
        self.highlight_css = {}
        dirs = self._theme_source_dirs()

        for d in dirs:
            try:
                bundled = d.resolve() == BUILTIN_THEME_DIR.resolve()
            except OSError:
                bundled = False
            for f in sorted(d.glob("*.css")):
                try:
                    css_text = f.read_text(encoding="utf-8", errors="replace")
                except OSError:
                    continue
                css_text = absolutize_css_urls(css_text, f.parent)
                # 不抢占内置主题 key；撞名时加 custom: 前缀单独作为一项
                key = f.stem if f.stem not in THEMES else "custom:" + f.stem
                self.custom_themes[key] = self._make_custom_theme(f.stem, css_text)
                # 随包自带的 CSS 与用户后加的 CSS 分开，选主题时不再混成一堆「自定义」
                self.custom_origin[key] = "bundled" if bundled else "user"

        for d in dirs:
            hl_dir = d / "highlight"
            if hl_dir.exists():
                for f in sorted(hl_dir.glob("*.css")):
                    try:
                        text = f.read_text(encoding="utf-8", errors="replace")
                    except OSError:
                        continue
                    self.highlight_css[f.stem] = absolutize_css_urls(text, hl_dir)

    @staticmethod
    def _make_custom_theme(name: str, css_text: str) -> dict:
        # 支持 #hex 与 rgb(...)；body 取不到时回落 :root 里的 --bg / --bg-color 变量
        color = r"(#[0-9a-fA-F]{3,8}\b|rgba?\(\s*\d+\s*,\s*\d+\s*,\s*\d+[^)]*\))"

        def match_color(pattern):
            m = re.search(pattern, css_text, re.S | re.I)
            return m.group(1).strip() if m else ""

        bg = (match_color(r"body\s*\{[^}]*?background(?:-color)?\s*:\s*" + color)
              or match_color(r"--bg(?:-color)?\s*:\s*" + color)
              or "#ffffff")
        fg = (match_color(r"body\s*\{[^}]*?(?<!-)color\s*:\s*" + color)
              or match_color(r"--fg\s*:\s*" + color)
              or match_color(r"--text-color\s*:\s*" + color)
              or "#222222")
        accent = (match_color(r"--accent\s*:\s*" + color)
                  or match_color(r"(?<!-)a\s*\{[^}]*?color\s*:\s*" + color)
                  or "#3b82f6")
        dark = is_dark_color(bg)
        return {
            "label": name, "dark": dark, "pyg": "monokai" if dark else "default",
            "bg": bg, "panel": blended(bg, fg, 0.04), "toolbar": blended(bg, fg, 0.07),
            "fg": fg, "sub": blended(bg, fg, 0.55), "line": blended(bg, fg, 0.16),
            "accent": accent, "hover": blended(bg, fg, 0.10),
            "code_bg": blended(bg, fg, 0.08), "code_fg": fg,
            "quote_border": blended(bg, fg, 0.35), "quote_fg": blended(bg, fg, 0.75),
            "th_bg": blended(bg, fg, 0.06), "mermaid_bg": bg,
            "css_content": css_text,
        }

    # ------------------------------------------------------------ 分组
    def all_themes(self):
        merged = {k: dict(v) for k, v in THEMES.items()}
        merged.update(self.custom_themes)
        return merged

    def theme_keys(self):
        return THEME_ORDER + sorted(self.custom_themes.keys())

    def theme_groups(self):
        """按来源分组：内置、随包 CSS、用户自己加的 CSS。"""
        bundled, user = [], []
        for key in sorted(self.custom_themes):
            (bundled if self.custom_origin.get(key) == "bundled" else user).append(key)
        groups = [("内置主题", list(THEME_ORDER)),
                  ("随包样式", bundled),
                  ("我的主题", user)]
        return [group for group in groups if group[1]]

    def _theme_label(self, key):
        theme = THEMES.get(key) or self.custom_themes.get(key, {})
        return theme.get("label", key)

    def theme_group_title(self, key):
        if key in THEMES:
            return "内置主题"
        return "随包样式" if self.custom_origin.get(key) == "bundled" else "我的主题"

    # ------------------------------------------------------------ 界面
    def rebuild_theme_combo(self):
        self.theme_combo.blockSignals(True)
        self.theme_combo.clear()
        for i, (title, keys) in enumerate(self.theme_groups()):
            if i:
                self.theme_combo.insertSeparator(self.theme_combo.count())
            self.theme_combo.addItem(f"— {title} —", None)
            header = self.theme_combo.model().item(self.theme_combo.count() - 1)
            if header is not None:            # 分组标题只是标签，点不到
                header.setEnabled(False)
            for key in keys:
                self.theme_combo.addItem(self._theme_label(key), key)
        idx = self.theme_combo.findData(self.theme_name)
        self.theme_combo.setCurrentIndex(max(idx, 0))
        self.theme_combo.blockSignals(False)
        if getattr(self, "theme_menu", None) is not None:
            self._rebuild_theme_menu()

    def _rebuild_theme_menu(self):
        self.theme_menu.clear()
        for title, keys in self.theme_groups():
            sub = self.theme_menu.addMenu(title)
            group = QActionGroup(self)
            group.setExclusive(True)
            for key in keys:
                act = QAction(
                    ("● " if key == self.theme_name else "    ") + self._theme_label(key), self)
                act.setCheckable(True)
                act.setChecked(key == self.theme_name)
                act.triggered.connect(lambda _=False, k=key: self.set_theme(k))
                group.addAction(act)
                sub.addAction(act)
        self.theme_menu.addSeparator()
        self.theme_menu.addAction("刷新主题列表", self.refresh_themes)
        self.theme_menu.addAction("打开主题文件夹", self.open_theme_folder)

    def current_theme(self):
        return self.all_themes().get(self.theme_name, THEMES["default"])

    def on_theme_changed(self, index):
        key = self.theme_combo.itemData(index)
        if key and key != self.theme_name:
            self.set_theme(key, from_combo=True)

    def set_theme(self, key, from_combo=False):
        if key not in self.all_themes():
            return
        self.theme_name = key
        self.settings.setValue(KEY_THEME, key)
        self.settings.sync()
        if not from_combo and self.theme_combo.currentData() != key:
            idx = self.theme_combo.findData(key)
            if idx >= 0:
                self.theme_combo.blockSignals(True)
                self.theme_combo.setCurrentIndex(idx)
                self.theme_combo.blockSignals(False)
        self._rebuild_theme_menu()
        self.apply_theme()
        self.render_now()
        self._refresh_status(self.current_text())
        self.statusBar().showMessage(f"已切换主题：{self.current_theme()['label']}", 2000)

    @staticmethod
    def _apply_app_palette(theme):
        """QSS 管不到的原生细节（勾选框的对勾、下拉箭头、数值框按钮）也跟着主题走。"""
        app = QApplication.instance()
        if app is None:
            return
        palette = QPalette()
        role = QPalette.ColorRole
        for key, name in (
            (role.Window, "bg"), (role.WindowText, "fg"),
            (role.Base, "bg"), (role.AlternateBase, "panel"),
            (role.Text, "fg"), (role.Button, "panel"),
            (role.ButtonText, "fg"), (role.Highlight, "accent"),
            (role.HighlightedText, "bg"), (role.BrightText, "accent"),
            (role.ToolTipBase, "panel"), (role.ToolTipText, "fg"),
            (role.Link, "accent"), (role.Mid, "line"),
            (role.Dark, "line"), (role.PlaceholderText, "sub"),
        ):
            palette.setColor(key, QColor(theme[name]))
        for key in (role.WindowText, role.Text, role.ButtonText, role.PlaceholderText):
            palette.setColor(QPalette.ColorGroup.Disabled, key, QColor(theme["sub"]))
        app.setPalette(palette)

    def next_theme(self):
        keys = self.theme_keys()
        if not keys:
            return
        try:
            idx = keys.index(self.theme_name)
        except ValueError:
            idx = -1
        self.set_theme(keys[(idx + 1) % len(keys)])

    def apply_theme(self):
        theme = self.current_theme()
        self.setStyleSheet(build_qss(theme))
        self._apply_app_palette(theme)
        highlighter = getattr(self, "highlighter", None)
        if highlighter is not None:
            highlighter.set_theme(theme)
        editor = getattr(self, "editor", None)
        if editor is not None:
            editor.apply_gutter_theme(theme)
            self._band_color = editor.line_band_color()
            self._refresh_extra_selections()

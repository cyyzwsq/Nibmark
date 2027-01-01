# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
"""7 套内置主题与 Qt 样式表。

主题字典同时驱动界面 QSS、预览 CSS、代码高亮和 Mermaid 底色，
换主题时整块换掉，不会出现半边亮半边暗。
"""
import re

THEMES = {
    "default": {
        "label": "Default", "dark": False, "pyg": "default",
        "bg": "#ffffff", "panel": "#fbfcfd", "toolbar": "#f6f8fa",
        "fg": "#24292f", "sub": "#6e7781", "line": "#e5e7eb",
        "accent": "#0969da", "hover": "#eef1f4",
        "code_bg": "#f6f8fa", "code_fg": "#b31d28",
        "quote_border": "#d0d7de", "quote_fg": "#57606a", "th_bg": "#f6f8fa",
        "mermaid_bg": "#ffffff",
    },
    "github": {
        "label": "GitHub", "dark": False, "pyg": "vs",
        "bg": "#ffffff", "panel": "#fbfcfd", "toolbar": "#f6f8fa",
        "fg": "#24292f", "sub": "#656d76", "line": "#d1d9e0",
        "accent": "#0969da", "hover": "#f2f5f8",
        "code_bg": "#f6f8fa", "code_fg": "#cf222e",
        "quote_border": "#d1d9e0", "quote_fg": "#656d76", "th_bg": "#f6f8fa",
        "mermaid_bg": "#ffffff",
    },
    "notion": {
        "label": "Notion", "dark": False, "pyg": "friendly",
        "bg": "#ffffff", "panel": "#fbfaf8", "toolbar": "#f7f6f3",
        "fg": "#37352f", "sub": "#787774", "line": "#e9e7e4",
        "accent": "#2383e2", "hover": "#f1f0ee",
        "code_bg": "#f7f6f3", "code_fg": "#eb5757",
        "quote_border": "#e5e7eb", "quote_fg": "#787774", "th_bg": "#f7f6f3",
        "mermaid_bg": "#ffffff",
    },
    "dracula": {
        "label": "Dracula", "dark": True, "pyg": "dracula",
        "bg": "#282a36", "panel": "#22232d", "toolbar": "#21222c",
        "fg": "#f8f8f2", "sub": "#6272a4", "line": "#44475a",
        "accent": "#8be9fd", "hover": "#353746",
        "code_bg": "#21222c", "code_fg": "#ff79c6",
        "quote_border": "#6272a4", "quote_fg": "#bd93f9", "th_bg": "#21222c",
        "mermaid_bg": "#282a36",
    },
    "nord": {
        "label": "Nord", "dark": True, "pyg": "nord",
        "bg": "#2e3440", "panel": "#2a2f3a", "toolbar": "#3b4252",
        "fg": "#eceff4", "sub": "#7b88a1", "line": "#434c5e",
        "accent": "#88c0d0", "hover": "#3b4252",
        "code_bg": "#3b4252", "code_fg": "#88c0d0",
        "quote_border": "#5e81ac", "quote_fg": "#b48ead", "th_bg": "#3b4252",
        "mermaid_bg": "#2e3440",
    },
    "catppuccin-mocha": {
        "label": "Catppuccin Mocha", "dark": True, "pyg": "dracula",
        "bg": "#1e1e2e", "panel": "#191926", "toolbar": "#181825",
        "fg": "#cdd6f4", "sub": "#a6adc8", "line": "#313244",
        "accent": "#89b4fa", "hover": "#313244",
        "code_bg": "#181825", "code_fg": "#f38ba8",
        "quote_border": "#a4e3a1", "quote_fg": "#bac2de", "th_bg": "#181825",
        "mermaid_bg": "#1e1e2e",
    },
    "one-dark": {
        "label": "One Dark", "dark": True, "pyg": "one-dark",
        "bg": "#282c34", "panel": "#24282f", "toolbar": "#21252b",
        "fg": "#abb2bf", "sub": "#7f848e", "line": "#3a404b",
        "accent": "#61afef", "hover": "#2c313a",
        "code_bg": "#21252b", "code_fg": "#e06c75",
        "quote_border": "#5c6370", "quote_fg": "#98c379", "th_bg": "#21252b",
        "mermaid_bg": "#282c34",
    },
}

THEME_ORDER = [
    "default", "github", "notion", "dracula", "nord", "catppuccin-mocha",
    "one-dark",
]


def build_qss(t) -> str:
    return """
    QMainWindow,QWidget{background:%(bg)s;color:%(fg)s;}

    /* ---- 菜单栏：仿 VS Code，一条细栏 ---- */
    QMenuBar{background:%(toolbar)s;color:%(fg)s;border-bottom:1px solid %(line)s;
             padding:3px 6px;font-size:12px;}
    QMenuBar::item{background:transparent;padding:5px 11px;border-radius:5px;}
    QMenuBar::item:selected{background:%(hover)s;}
    QMenuBar::item:pressed{background:%(hover)s;}
    QMenu{background:%(panel)s;color:%(fg)s;border:1px solid %(line)s;
          border-radius:8px;padding:6px;font-size:12px;}
    QMenu::item{padding:7px 30px 7px 22px;border-radius:5px;background:transparent;}
    QMenu::item:selected{background:%(accent)s;color:%(bg)s;}
    QMenu::item:disabled{color:%(sub)s;}
    QMenu::separator{height:1px;background:%(line)s;margin:6px 10px;}
    QMenu::indicator{width:0px;height:0px;}   /* 勾选状态用文字符号表示 */
    QMenu::right-arrow{width:0px;height:0px;}
    QMenu::scroller{background:%(panel)s;}

    /* ---- 菜单栏右侧的布局按钮与主题下拉 ---- */
    QToolButton#cornerButton{color:%(sub)s;background:transparent;padding:4px 10px;
                             border:1px solid transparent;border-radius:6px;font-size:12px;}
    QToolButton#cornerButton:hover{background:%(hover)s;color:%(fg)s;}
    QToolButton#cornerButton:checked{background:%(hover)s;color:%(accent)s;
                             border-color:%(line)s;font-weight:600;}

    /* ---- 格式工具条 ---- */
    QToolBar#formatBar{background:%(toolbar)s;border:none;
              border-bottom:1px solid %(line)s;padding:4px 8px;spacing:2px;}
    QToolBar#formatBar::separator{background:%(line)s;margin:4px 7px;}
    QToolBar#formatBar::handle{background:transparent;}
    QToolButton#fmtBtn{color:%(sub)s;background:transparent;border:1px solid transparent;
              border-radius:5px;padding:4px 8px;font-size:12px;}
    QToolButton#fmtBtn:hover{background:%(hover)s;color:%(fg)s;}
    QToolButton#fmtBtn:pressed{background:%(accent)s;color:%(bg)s;}

    QComboBox{background:%(panel)s;color:%(fg)s;border:1px solid %(line)s;
              border-radius:6px;padding:4px 8px;font-size:12px;min-width:118px;}
    QComboBox:hover{border-color:%(accent)s;}
    QComboBox QAbstractItemView{background:%(panel)s;color:%(fg)s;border:1px solid %(line)s;
              border-radius:6px;padding:4px;outline:none;
              selection-background-color:%(accent)s;selection-color:%(bg)s;}

    QFrame#findBar{background:%(panel)s;border-bottom:1px solid %(line)s;}
    QFrame#findBar QLabel{color:%(sub)s;font-size:12px;}
    QLineEdit{background:%(bg)s;border:1px solid %(line)s;border-radius:6px;
              padding:5px 9px;color:%(fg)s;selection-background-color:%(accent)s;
              selection-color:%(bg)s;}
    QLineEdit:focus{border-color:%(accent)s;}
    QPushButton{background:%(panel)s;border:1px solid %(line)s;border-radius:6px;
                padding:5px 12px;color:%(fg)s;font-size:12px;}
    QPushButton:hover{background:%(hover)s;}
    QPushButton:pressed{background:%(accent)s;color:%(bg)s;}
    QPushButton#flatBtn{background:transparent;border:none;padding:4px 8px;
                border-radius:5px;color:%(sub)s;}
    QPushButton#flatBtn:hover{background:%(hover)s;color:%(fg)s;}
    QPushButton#flatBtn:pressed{background:%(accent)s;color:%(bg)s;}
    QToolButton#flatBtn{background:transparent;border:none;padding:3px 8px;
                border-radius:5px;color:%(sub)s;font-size:12px;}
    QToolButton#flatBtn:hover{background:%(hover)s;color:%(fg)s;}
    QToolButton#flatBtn:pressed{background:%(accent)s;color:%(bg)s;}
    QCheckBox{color:%(sub)s;font-size:12px;spacing:6px;}
    QWidget#outlinePane{background:%(panel)s;}
    QWidget#sideHead{background:%(panel)s;border-bottom:1px solid %(line)s;}
    QToolButton#sideTab{color:%(sub)s;background:transparent;padding:4px 10px;
             border-radius:5px;font-size:12px;}
    QToolButton#sideTab:hover{background:%(hover)s;color:%(fg)s;}
    QToolButton#sideTab:checked{background:%(hover)s;color:%(accent)s;font-weight:600;}
    QTreeView#fileTree{background:%(panel)s;border:none;color:%(fg)s;
             outline:none;font-size:12px;}
    QTreeView#fileTree::item{padding:4px 2px;border-radius:5px;}
    QTreeView#fileTree::item:hover{background:%(hover)s;}
    QTreeView#fileTree::item:selected{background:%(accent)s;color:%(bg)s;}
    QLabel#paneTitle{color:%(sub)s;font-size:11px;letter-spacing:1px;padding:8px 4px 2px 8px;}
    QWidget#treeFilterRow{background:%(panel)s;}
    QLineEdit#treeFilter{background:%(bg)s;color:%(fg)s;border:1px solid %(line)s;
             border-radius:5px;padding:1px 6px;font-size:11px;
             selection-background-color:%(accent)s;selection-color:%(bg)s;}
    QLineEdit#treeFilter:focus{border-color:%(accent)s;}
    QToolButton#treeTool{color:%(sub)s;background:transparent;border:1px solid transparent;
             border-radius:5px;padding:2px 6px;font-size:11px;}
    QToolButton#treeTool:hover{background:%(hover)s;color:%(fg)s;}
    QLabel#treeCrumb{color:%(sub)s;font-size:11px;background:transparent;}
    QWidget#welcomePage{background:%(panel)s;}
    QLabel#welcomeTitle{color:%(fg)s;font-size:16px;font-weight:600;
             letter-spacing:1px;padding-bottom:1px;}
    QLabel#welcomeSub{color:%(sub)s;font-size:11px;padding-bottom:6px;}
    QPushButton#welcomePrimary{background:%(accent)s;color:%(bg)s;border:none;
             border-radius:6px;padding:7px 8px;font-size:12px;font-weight:600;}
    QPushButton#welcomePrimary:hover{background:%(accent)s;}
    QPushButton#welcomePrimary:pressed{background:%(sub)s;}
    QPushButton#welcomeBtn{background:%(bg)s;color:%(fg)s;border:1px solid %(line)s;
             border-radius:6px;padding:6px 8px;font-size:12px;text-align:left;}
    QPushButton#welcomeBtn:hover{border-color:%(accent)s;}
    QPushButton#welcomeBtn:pressed{background:%(hover)s;}
    QLabel#welcomeLabel{color:%(sub)s;font-size:10px;letter-spacing:1px;
             padding:8px 2px 2px 2px;}
    QListWidget#welcomeList{background:transparent;border:none;color:%(fg)s;
             font-size:12px;outline:none;}
    QListWidget#welcomeList::item{padding:4px 6px;border-radius:5px;}
    QListWidget#welcomeList::item:hover{background:%(hover)s;}
    QListWidget#welcomeList::item:selected{background:%(accent)s;color:%(bg)s;}
    QLabel#welcomeHint{color:%(sub)s;font-size:10px;padding-top:6px;}
    QListWidget#outline{background:%(panel)s;border:none;color:%(fg)s;outline:none;}
    QListWidget#outline::item{padding:5px 8px;border-radius:5px;margin:1px 5px;}
    QListWidget#outline::item:hover{background:%(hover)s;}
    /* 当前章节是"跟随"状态，用轻底色＋强调色文字，避免整块色条随打字乱跳 */
    QListWidget#outline::item:selected{background:%(hover)s;color:%(accent)s;}
    QTreeWidget#searchTree{background:%(panel)s;border:none;color:%(sub)s;
             outline:none;font-size:12px;}
    QTreeWidget#searchTree::item{padding:4px 2px;border-radius:5px;}
    QTreeWidget#searchTree::item:hover{background:%(hover)s;}
    QTreeWidget#searchTree::item:selected{background:%(accent)s;color:%(bg)s;}
    QLabel#searchHint{color:%(sub)s;font-size:11px;padding:2px 4px 4px 2px;}
    QToolButton#searchOpt{color:%(sub)s;background:%(bg)s;
             border:1px solid %(line)s;border-radius:5px;padding:2px 7px;
             font-size:11px;}
    QToolButton#searchOpt:hover{border-color:%(sub)s;color:%(fg)s;}
    QToolButton#searchOpt:checked{background:%(hover)s;color:%(accent)s;
             border-color:%(accent)s;font-weight:600;}
    QToolButton#searchOpt:disabled{color:%(line)s;background:transparent;}
    QPlainTextEdit#editor{background:%(bg)s;color:%(fg)s;border:none;
              selection-background-color:%(accent)s;selection-color:%(bg)s;
              padding:22px 16px;}
    QStatusBar{background:%(panel)s;color:%(sub)s;border-top:1px solid %(line)s;}
    QStatusBar::item{border:none;}
    QStatusBar QLabel{color:%(sub)s;font-size:11px;padding:2px 10px;}
    QLabel#statusPos{color:%(fg)s;}
    QLabel#statusTheme{color:%(accent)s;font-weight:600;}
    QToolButton#saveState{background:transparent;border:none;color:%(sub)s;
             font-size:11px;padding:2px 8px;border-radius:5px;}
    QToolButton#saveState:hover{background:%(hover)s;color:%(fg)s;}
    QToolButton#saveState[state="dirty"]{color:%(accent)s;font-weight:600;}
    QSplitter::handle{background:%(bg)s;}
    QSplitter::handle:horizontal{border-left:1px solid %(line)s;}
    QSplitter::handle:vertical{border-top:1px solid %(line)s;}
    QSplitter::handle:horizontal:hover{border-left-color:%(accent)s;}
    QSplitter::handle:vertical:hover{border-top-color:%(accent)s;}

    /* ---- 滚动条：细、圆角、悬停加深 ---- */
    QScrollBar:vertical{background:transparent;width:10px;margin:0;border:none;}
    QScrollBar::handle:vertical{background:%(line)s;border-radius:5px;min-height:40px;}
    QScrollBar::handle:vertical:hover{background:%(sub)s;}
    QScrollBar:horizontal{background:transparent;height:10px;margin:0;border:none;}
    QScrollBar::handle:horizontal{background:%(line)s;border-radius:5px;min-width:40px;}
    QScrollBar::handle:horizontal:hover{background:%(sub)s;}
    QScrollBar::add-line,QScrollBar::sub-line{width:0;height:0;border:none;}
    QScrollBar::add-page,QScrollBar::sub-page{background:transparent;}

    QDialog{background:%(bg)s;color:%(fg)s;}
    QDialog QLabel{color:%(fg)s;}
    QLabel#hintLabel{color:%(sub)s;font-size:11px;}
    QRadioButton{color:%(fg)s;font-size:12px;spacing:6px;}
    QRadioButton::indicator{width:13px;height:13px;border-radius:7px;
              border:1px solid %(line)s;background:%(bg)s;}
    QRadioButton::indicator:hover{border-color:%(accent)s;}
    QRadioButton::indicator:checked{background:%(accent)s;border:3px solid %(bg)s;}
    QDialogButtonBox QPushButton{min-width:76px;}
    QScrollArea{border:none;background:%(bg)s;}

    /* ---- 设置对话框的页签与数值输入 ---- */
    QTabWidget::pane{border:1px solid %(line)s;border-radius:8px;top:-1px;background:%(bg)s;}
    QTabBar::tab{background:transparent;color:%(sub)s;padding:7px 15px;margin-right:2px;
              border-radius:6px;font-size:12px;}
    QTabBar::tab:hover{background:%(hover)s;color:%(fg)s;}
    QTabBar::tab:selected{background:%(hover)s;color:%(accent)s;font-weight:600;}
    QSpinBox{background:%(bg)s;color:%(fg)s;border:1px solid %(line)s;border-radius:6px;
              padding:4px 7px;font-size:12px;min-width:74px;}
    QSpinBox:focus{border-color:%(accent)s;}
    QToolTip{background:%(panel)s;color:%(fg)s;border:1px solid %(line)s;
              padding:5px 9px;border-radius:4px;}
    """ % t


def _parse_rgb(c: str):
    """把 #rgb / #rrggbb / rgb(r,g,b) 解析成 (r, g, b)，失败抛异常。"""
    c = (c or "").strip()
    if c.startswith("#"):
        h = c.lstrip("#")
        if len(h) == 3:
            h = "".join(ch * 2 for ch in h)
        return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    m = re.match(r"rgba?\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)", c, re.I)
    if m:
        vals = tuple(min(255, int(v)) for v in m.groups())
        return vals
    raise ValueError(c)


def blended(bg_hex: str, fg_hex: str, ratio: float) -> str:
    """在 bg 上叠一层 fg，生成 panel / toolbar 这类派生色。"""
    try:
        b, f = _parse_rgb(bg_hex), _parse_rgb(fg_hex)
        mixed = tuple(round(b[i] + (f[i] - b[i]) * ratio) for i in range(3))
        return "#%02x%02x%02x" % mixed
    except Exception:
        return bg_hex


def is_dark_color(c: str) -> bool:
    try:
        r, g, b = _parse_rgb(c)
        return (0.299 * r + 0.587 * g + 0.114 * b) < 128
    except Exception:
        return False


_URL_RE = re.compile(r"url\(\s*(['\"]?)([^'\")]+)\1\s*\)", re.I)


def absolutize_css_urls(css_text: str, base_dir) -> str:
    """把自定义 CSS 里的相对 url(...) 改写成绝对 file URI。

    CSS 会被内联进预览页，而预览页 baseUrl 是 Markdown 文档目录；
    不改写的话主题里的背景图 / 字体相对路径会指错位置。
    """
    from pathlib import Path
    base = Path(base_dir)
    out = []
    pos = 0
    for m in _URL_RE.finditer(css_text or ""):
        out.append(css_text[pos:m.start()])
        u = m.group(2).strip()
        low = u.lower()
        if not low.startswith(("data:", "http://", "https://", "file:", "about:", "#")):
            try:
                p = Path(u)
                if not p.is_absolute():
                    p = base / p
                u = p.resolve().as_uri()
            except Exception:
                pass
        out.append(f'url("{u}")')
        pos = m.end()
    out.append(css_text[pos:])
    return "".join(out)

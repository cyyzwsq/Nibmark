# -*- coding: utf-8 -*-
"""Markdown 到 HTML 的渲染管线。

围栏代码块与公式先抽成占位符，交给 markdown 库处理正文，
再还原成真实标签，避免下划线和星号被当成强调吃掉。
"""
import html
import re
from html.parser import HTMLParser
from pathlib import Path

import markdown

from .config import RES_DIR, CDN, KATEX_VER, MERMAID_VER

try:
    from pygments import highlight as pyg_highlight
    from pygments.lexers import get_lexer_by_name, TextLexer
    from pygments.formatters import HtmlFormatter
    HAS_PYGMENTS = True
except ImportError:  # pragma: no cover
    HAS_PYGMENTS = False

def resolve_assets():
    """libs/ 齐全则用本地文件，否则回落 CDN。"""
    libs = RES_DIR / "libs"
    need = ["katex.min.css", "katex.min.js", "mermaid.min.js"]
    if all((libs / n).exists() for n in need):
        return {
            "katex_css": (libs / "katex.min.css").as_uri(),
            "katex_js": (libs / "katex.min.js").as_uri(),
            "mermaid_js": (libs / "mermaid.min.js").as_uri(),
            "offline": True,
        }
    return {
        "katex_css": f"{CDN}/katex@{KATEX_VER}/dist/katex.min.css",
        "katex_js": f"{CDN}/katex@{KATEX_VER}/dist/katex.min.js",
        "mermaid_js": f"{CDN}/mermaid@{MERMAID_VER}/dist/mermaid.min.js",
        "offline": False,
    }


# =====================================================================
# 三、Markdown → HTML（占位符保护代码块与公式）
# =====================================================================

_FENCE_RE = re.compile(r"^```([^\r\n`]*)\r?\n(.*?)^```[ \t]*\r?$", re.S | re.M)
_MATH_BLOCK_DOLLAR = re.compile(r"\$\$(.+?)\$\$", re.S)
_MATH_BLOCK_BRACKET = re.compile(r"\\\[(.+?)\\\]", re.S)
_MATH_INLINE_DOLLAR = re.compile(r"(?<![\\$])\$([^\n$]+?)\$(?!\$)")
_MATH_INLINE_PAREN = re.compile(r"\\\((.+?)\\\)", re.S)

_LANG_ALIAS = {
    "js": "javascript", "ts": "typescript", "py": "python", "sh": "bash",
    "shell": "bash", "zsh": "bash", "yml": "yaml", "c++": "cpp",
    "c#": "csharp", "cs": "csharp", "kt": "kotlin", "rs": "rust",
    "md": "markdown", "json5": "json", "htm": "html",
}
_PLAIN_LANGS = {"", "text", "plain", "plaintext", "txt", "none"}

_SAFE_TAGS = {
    "a", "article", "b", "blockquote", "br", "code", "div", "em",
    "h1", "h2", "h3", "h4", "h5", "h6", "hr", "i", "img", "kbd",
    "li", "ol", "p", "pre", "s", "span", "strong", "sub", "sup",
    "table", "tbody", "td", "tfoot", "th", "thead", "tr", "u", "ul",
}
_VOID_TAGS = {"br", "hr", "img"}
_SAFE_ATTRS = {
    "a": {"href", "title"},
    "img": {"src", "alt", "title", "width", "height"},
    "th": {"colspan", "rowspan", "align"},
    "td": {"colspan", "rowspan", "align"},
}
_GLOBAL_ATTRS = {"class", "id", "data-tex"}
_BLOCKED_TAGS = {"script", "style", "iframe", "object", "embed", "form", "input",
                 "button", "textarea", "select", "option", "link", "meta", "base"}


class _HTMLSanitizer(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []
        self.blocked_depth = 0

    @staticmethod
    def _safe_url(value, allow_data=False):
        raw = (value or "").strip()
        lowered = raw.lower()
        if lowered.startswith(("javascript:", "vbscript:", "file:", "data:")):
            if allow_data and lowered.startswith("data:image/"):
                return raw
            return ""
        return raw

    def handle_starttag(self, tag, attrs):
        tag = tag.lower()
        if tag in _BLOCKED_TAGS:
            self.blocked_depth += 1
            return
        if self.blocked_depth:
            return
        if tag not in _SAFE_TAGS:
            return

        safe_attrs = []
        allowed = _SAFE_ATTRS.get(tag, set()) | _GLOBAL_ATTRS
        for name, value in attrs:
            name = name.lower()
            if not name.startswith("on") and name in allowed and value is not None:
                if name in {"href", "src"}:
                    value = self._safe_url(value, allow_data=(tag == "img"))
                    if not value:
                        continue
                safe_attrs.append((name, value))

        rendered = "".join(
            ' %s="%s"' % (name, html.escape(value, quote=True))
            for name, value in safe_attrs
        )
        self.parts.append("<%s%s>" % (tag, rendered))

    def handle_startendtag(self, tag, attrs):
        if tag.lower() in _BLOCKED_TAGS:
            return
        self.handle_starttag(tag, attrs)
        if tag.lower() not in _VOID_TAGS:
            self.handle_endtag(tag)

    def handle_endtag(self, tag):
        tag = tag.lower()
        if tag in _BLOCKED_TAGS:
            if self.blocked_depth:
                self.blocked_depth -= 1
            return
        if self.blocked_depth:
            return
        if tag in _SAFE_TAGS and tag not in _VOID_TAGS:
            self.parts.append("</%s>" % tag)

    def handle_data(self, data):
        if not self.blocked_depth:
            self.parts.append(html.escape(data))


def sanitize_html(html_text):
    parser = _HTMLSanitizer()
    parser.feed(html_text or "")
    parser.close()
    return "".join(parser.parts)


def _code_html(lang: str, body: str) -> str:
    raw = (lang or "").strip()
    real = _LANG_ALIAS.get(raw.lower(), raw.lower())
    badge = html.escape(raw.lower() or "code")

    if real in _PLAIN_LANGS or not HAS_PYGMENTS:
        return ('<div class="code-wrap"><span class="code-lang">%s</span>'
                "<pre><code>%s</code></pre></div>" % (badge, html.escape(body)))

    try:
        lexer = get_lexer_by_name(real, stripnl=False, ensurenl=False)
    except Exception:
        lexer = TextLexer(stripnl=False, ensurenl=False)

    fmt = HtmlFormatter(cssclass="highlight", nowrap=False, noclasses=False)
    return ('<div class="code-wrap"><span class="code-lang">%s</span>%s</div>'
            % (badge, pyg_highlight(body, lexer, fmt)))


def extract_blocks(text, stash):
    """把围栏代码与公式换成占位符，避免被 markdown 洗掉。"""

    def key(prefix):
        return "@@%s%d@@" % (prefix, len(stash))

    def code_repl(m):
        lang = m.group(1) or ""
        k = key("CB")
        if lang.strip().lower() == "mermaid":
            stash[k] = '<div class="mermaid">%s</div>' % html.escape(m.group(2))
        else:
            stash[k] = _code_html(lang, m.group(2))
        return "\n\n" + k + "\n\n"

    text = _FENCE_RE.sub(code_repl, text)

    def block_math(m):
        k = key("MB")
        stash[k] = ('<div class="math-block" data-tex="%s"></div>'
                    % html.escape(m.group(1).strip(), quote=True))
        return "\n\n" + k + "\n\n"

    text = _MATH_BLOCK_DOLLAR.sub(block_math, text)
    text = _MATH_BLOCK_BRACKET.sub(block_math, text)

    def inline_math(m):
        k = key("MI")
        stash[k] = ('<span class="math-inline" data-tex="%s"></span>'
                    % html.escape(m.group(1), quote=True))
        return k

    text = _MATH_INLINE_DOLLAR.sub(inline_math, text)
    text = _MATH_INLINE_PAREN.sub(inline_math, text)
    return text


def restore_blocks(body, stash):
    for k, v in stash.items():
        body = re.sub(r"<p>\s*" + re.escape(k) + r"\s*</p>", lambda m, val=v: val, body)
        body = body.replace(k, v)
    return body


def _flatten(tokens, out):
    for t in tokens:
        out.append((t["level"], t["name"], t["id"]))
        if t.get("children"):
            _flatten(t["children"], out)
    return out


def render_markdown(md_text):
    """返回 (html_body, [(level, title, anchor)])"""
    stash = {}
    text = (md_text or "").replace("\r\n", "\n").replace("\r", "\n")
    prepared = extract_blocks(text, stash)
    md = markdown.Markdown(extensions=["extra", "toc", "sane_lists"])
    body = restore_blocks(md.convert(prepared), stash)
    return sanitize_html(body), _flatten(getattr(md, "toc_tokens", []), [])


# ---------- Pygments 样式（按主题缓存） ----------
_PYG_CACHE = {}


def pygments_css(style_name: str) -> str:
    if not HAS_PYGMENTS:
        return ""
    if style_name in _PYG_CACHE:
        return _PYG_CACHE[style_name]
    try:
        raw = HtmlFormatter(style=style_name).get_style_defs(".highlight")
        lines = [l for l in raw.splitlines() if "background" not in l]
        css = "\n".join(lines)
    except Exception:
        css = ""
    _PYG_CACHE[style_name] = css
    return css


# =====================================================================
# 四、预览页模板
# =====================================================================

_COMMON_CSS = """
*{box-sizing:border-box;}
body{margin:0;padding:36px 44px 120px;background:var(--bg);color:var(--fg);
     font:16px/1.75 -apple-system,"Segoe UI","Microsoft YaHei","PingFang SC",sans-serif;
     -webkit-font-smoothing:antialiased;}
article{max-width:820px;margin:0 auto;}
h1,h2,h3,h4,h5,h6{line-height:1.35;margin:1.1em 0 .55em;font-weight:700;color:inherit;}
h1{font-size:1.95em;padding-bottom:.28em;border-bottom:1px solid var(--line);}
h2{font-size:1.5em;padding-bottom:.22em;border-bottom:1px solid var(--line);}
h3{font-size:1.26em;}p{margin:.6em 0;}
a{color:var(--accent);text-decoration:none;}a:hover{text-decoration:underline;}
ul,ol{padding-left:1.6em;margin:.5em 0;}li{margin:.2em 0;}
blockquote{margin:.8em 0;padding:.2em 0 .2em 16px;
           border-left:3px solid var(--quote-border);color:var(--quote-fg);}
table{border-collapse:collapse;width:100%;margin:1em 0;font-size:.94em;display:block;overflow-x:auto;}
th,td{border:1px solid var(--line);padding:7px 12px;text-align:left;}
th{background:var(--th-bg);font-weight:600;}
hr{border:none;border-top:1px solid var(--line);margin:1.8em 0;}
img{max-width:100%;border-radius:6px;}
.mermaid{display:flex;justify-content:center;margin:1.2em 0;padding:12px;
         border:1px solid var(--line);border-radius:8px;background:var(--mermaid-bg);}
.math-block{margin:1em 0;text-align:center;overflow-x:auto;overflow-y:hidden;}
.math-inline{padding:0 1px;}
:not(pre)>code{font-family:Consolas,"SF Mono",Menlo,monospace;font-size:.88em;
  background:var(--code-bg);color:var(--code-fg);padding:.15em .38em;border-radius:4px;}
.code-wrap{position:relative;margin:.95em 0;}
.code-wrap .code-lang{position:absolute;right:10px;top:7px;font-size:11px;
  letter-spacing:.05em;color:var(--sub);text-transform:lowercase;user-select:none;pointer-events:none;}
.highlight{background:var(--code-bg);border:1px solid var(--line);border-radius:8px;
  overflow:hidden;margin:0;}
.highlight pre{margin:0;padding:16px 18px;overflow-x:auto;background:transparent;
  font:13.5px/1.62 Consolas,"SF Mono",Menlo,monospace;}
.highlight code{background:none;padding:0;font-size:inherit;}
.code-wrap>pre{margin:0;background:var(--code-bg);border:1px solid var(--line);border-radius:8px;
  padding:16px 18px;overflow-x:auto;font:13.5px/1.62 Consolas,"SF Mono",Menlo,monospace;}
.code-wrap>pre code{background:none;padding:0;color:var(--fg);}
"""

_VARS = """
:root{--bg:%(bg)s;--fg:%(fg)s;--sub:%(sub)s;--line:%(line)s;--accent:%(accent)s;
      --code-bg:%(code_bg)s;--code-fg:%(code_fg)s;--quote-border:%(quote_border)s;
      --quote-fg:%(quote_fg)s;--th-bg:%(th_bg)s;--mermaid-bg:%(mermaid_bg)s;}
"""

_INIT_JS = """
(function () {
  var dark = %(dark)s;
  function runAll() {
    if (window.katex) {
      document.querySelectorAll('.math-inline,.math-block').forEach(function (el) {
        var tex = el.getAttribute('data-tex') || '';
        if (!tex.trim()) return;
        try {
          katex.render(tex, el, {
            displayMode: el.classList.contains('math-block'),
            throwOnError: false, strict: false
          });
        } catch (e) { el.textContent = tex; }
      });
    }
    if (window.mermaid) {
      try {
        mermaid.initialize({
          startOnLoad: false,
          theme: dark ? 'dark' : 'default',
          securityLevel: 'strict',
          flowchart: { useMaxWidth: true },
          fontFamily: 'inherit'
        });
        var nodes = document.querySelectorAll('.mermaid');
        if (nodes.length) mermaid.run({ nodes: nodes });
      } catch (e) { console.warn('mermaid failed', e); }
    }
  }
  if (document.readyState === 'loading')
    document.addEventListener('DOMContentLoaded', runAll);
  else runAll();
})();
"""

_PAGE = """<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<link rel="stylesheet" href="%(katex_css)s">
<style>%(css)s</style>
</head>
<body><article>
%(body)s
</article>
<script src="%(katex_js)s"></script>
<script src="%(mermaid_js)s"></script>
<script>%(init_js)s</script>
</body>
</html>
"""


def theme_css(theme, highlight_extra=""):
    base = (_VARS % theme) + _COMMON_CSS + "\n/* pygments */\n" + pygments_css(theme["pyg"])
    if theme.get("css_content"):
        base += "\n/* custom theme css */\n" + theme["css_content"]
    if highlight_extra:
        base += "\n/* custom highlight css */\n" + highlight_extra
    return base


def page_html(body, theme, assets, highlight_extra=""):
    return _PAGE % {
        "katex_css": assets["katex_css"],
        "katex_js": assets["katex_js"],
        "mermaid_js": assets["mermaid_js"],
        "css": theme_css(theme, highlight_extra),
        "body": body,
        "init_js": _INIT_JS % {"dark": "true" if theme["dark"] else "false"},
    }

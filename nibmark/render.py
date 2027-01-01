# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
"""Markdown 到 HTML 的渲染管线。

围栏代码块与公式先抽成占位符，交给 markdown 库处理正文，
再还原成真实标签，避免下划线和星号被当成强调吃掉。
"""
import base64
import functools
import html
import mimetypes
import re
import uuid
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote, urlparse

import markdown

from .config import CDN, KATEX_VER, MERMAID_VER, RES_DIR

try:
    from pygments import highlight as pyg_highlight
    from pygments.formatters import HtmlFormatter
    from pygments.lexers import TextLexer, get_lexer_by_name
    HAS_PYGMENTS = True
except ImportError:  # pragma: no cover
    HAS_PYGMENTS = False

# 复用实例（见 _formatter / _markdown / _lexer_for）
_FMT = None
_MD = None
_LEXERS = {}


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

# 围栏代码：支持 ``` 与 ~~~，允许缩进（列表内代码块）；闭合围栏字符与长度与开始一致
_FENCE_RE = re.compile(
    r"^[ \t]{0,4}(?P<fence>`{3,}|~{3,})[ \t]*(?P<lang>[^\r\n`~]*)\r?\n"
    r"(?P<body>.*?)^[ \t]{0,4}(?P=fence)[ \t]*\r?$",
    re.S | re.M,
)
# 行内代码：起止反引号串长度一致，支持 ``a`b`` 这类内含反引号的写法
_INLINE_CODE_RE = re.compile(r"(?<!`)(`+)(?!`)([^\n]+?)(?<!`)\1(?!`)")
_MATH_BLOCK_DOLLAR = re.compile(r"\$\$(.+?)\$\$", re.S)
_MATH_BLOCK_BRACKET = re.compile(r"\\\[(.+?)\\\]", re.S)
# 行内公式：$...$ 按 Pandoc 习惯排除货币（起始 $ 后非空格，结尾 $ 前非空格且后非数字），不跨行
_MATH_INLINE = re.compile(
    r"(?<![\\$])\$(?!\s)([^\n$]+?)(?<!\s)\$(?!\d)|\\\(([^\n]+?)\\\)"
)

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
        # 浏览器解析 scheme 时会忽略 tab / 换行 / 控制字符，判定时先全部剥掉防绕过
        compact = re.sub(r"[\x00-\x20]+", "", raw).lower()
        if compact.startswith(("javascript:", "vbscript:", "file:", "data:")):
            if allow_data and re.match(
                r"data:image/(?:png|jpeg|jpg|gif|webp);", compact
            ):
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


@functools.lru_cache(maxsize=256)
def _code_html(lang: str, body: str) -> str:
    """代码块高亮按 (语言, 源码) 缓存；长文档里没改过的代码块不再每次重算 Pygments。"""
    raw = (lang or "").strip()
    real = _LANG_ALIAS.get(raw.lower(), raw.lower())
    badge = html.escape(raw.lower() or "code")

    if real in _PLAIN_LANGS or not HAS_PYGMENTS:
        return ('<div class="code-wrap"><span class="code-lang">%s</span>'
                "<pre><code>%s</code></pre></div>" % (badge, html.escape(body)))

    return ('<div class="code-wrap"><span class="code-lang">%s</span>%s</div>'
            % (badge, pyg_highlight(body, _lexer_for(real), _formatter())))


def _lexer_for(name: str):
    """lexer 构造要走一遍插件查找，按语言名缓存起来。"""
    try:
        return _LEXERS[name]
    except KeyError:
        pass
    try:
        lexer = get_lexer_by_name(name, stripnl=False, ensurenl=False)
    except Exception:
        lexer = TextLexer(stripnl=False, ensurenl=False)
    _LEXERS[name] = lexer
    return lexer


def _formatter():
    """HtmlFormatter 构造成本不低，全局复用一份。"""
    global _FMT
    if _FMT is None:
        _FMT = HtmlFormatter(cssclass="highlight", nowrap=False, noclasses=False)
    return _FMT


def _markdown():
    """复用同一个 Markdown 实例（每次 convert 前 reset）。"""
    global _MD
    if _MD is None:
        _MD = markdown.Markdown(extensions=["extra", "toc", "sane_lists"])
    return _MD


def _sub_outside_code(pattern, repl, text):
    """只在行内代码之外做替换，`$x$` 这类代码示例不该被当成公式。"""
    out, pos = [], 0
    for m in _INLINE_CODE_RE.finditer(text):
        out.append(pattern.sub(repl, text[pos:m.start()]))
        out.append(m.group(0))
        pos = m.end()
    out.append(pattern.sub(repl, text[pos:]))
    return "".join(out)


def extract_blocks(text, stash, nonce):
    """把围栏代码与公式换成带随机后缀的占位符，避免被 markdown 洗掉或与正文撞车。"""

    def key(prefix):
        return "@@%s_%s%d@@" % (nonce, prefix, len(stash))

    def code_repl(m):
        lang = m.group("lang") or ""
        k = key("CB")
        if lang.strip().lower() == "mermaid":
            stash[k] = '<div class="mermaid">%s</div>' % html.escape(m.group("body"))
        else:
            stash[k] = _code_html(lang, m.group("body"))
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
        tex = m.group(1) if m.group(1) is not None else m.group(2)
        stash[k] = ('<span class="math-inline" data-tex="%s"></span>'
                    % html.escape(tex, quote=True))
        return k

    text = _sub_outside_code(_MATH_INLINE, inline_math, text)
    return text


def restore_blocks(body, stash, nonce):
    """一次扫描还原全部占位符。"""
    if not stash:
        return body
    pattern = re.compile(
        r"<p>\s*(@@%s_(?:CB|MB|MI)\d+@@)\s*</p>|(@@%s_(?:CB|MB|MI)\d+@@)"
        % (re.escape(nonce), re.escape(nonce))
    )

    def repl(m):
        key = m.group(1) or m.group(2)
        return stash.get(key, key)

    return pattern.sub(repl, body)


def _flatten(tokens, out):
    for t in tokens:
        out.append((t["level"], t["name"], t["id"]))
        if t.get("children"):
            _flatten(t["children"], out)
    return out


# YAML front matter：开头一段 `---` 包起来的元信息（Obsidian / Hugo / Hexo 都这么写）。
# 只认"至少有一行 key: value"的块，避免把文档开头的分割线误判成元信息。
_FRONT_MATTER_RE = re.compile(r"\A---[ \t]*\n(?P<meta>.*?)\n---[ \t]*(?:\n|\Z)", re.S)
_YAML_KEY_RE = re.compile(r"^[ \t]*[^\s:#][^:\n]*:", re.M)


def split_front_matter(text):
    """拆出 (元信息原文, 正文)。没有 front matter 时返回 ("", 原文)。"""
    text = text or ""
    m = _FRONT_MATTER_RE.match(text)
    if not m:
        return "", text
    meta = m.group("meta")
    if not meta.strip() or not _YAML_KEY_RE.search(meta):
        return "", text
    return meta, text[m.end():]


def front_matter_html(meta):
    """元信息渲染成一张浅色卡片：能看见，但不参与标题层级与大纲。"""
    return '<pre class="frontmatter">%s</pre>' % html.escape(meta)


def _front_matter_lines(text):
    """front matter 占掉的行数（用于让行号扫描跳过它）。"""
    meta, rest = split_front_matter(text)
    if not meta:
        return 0, text
    consumed = text[: len(text) - len(rest)]
    lines = consumed.count("\n") + (0 if consumed.endswith("\n") else 1)
    return lines, rest


def render_markdown(md_text):
    """返回 (html_body, [(level, title, anchor)])"""
    stash = {}
    text = (md_text or "").replace("\r\n", "\n").replace("\r", "\n")
    meta, rest = split_front_matter(text)
    nonce = uuid.uuid4().hex[:10]
    while nonce in rest:                      # 极小概率撞上用户原文时换一个
        nonce = uuid.uuid4().hex[:10]
    prepared = extract_blocks(rest, stash, nonce)
    md = _markdown()
    md.reset()
    body = restore_blocks(md.convert(prepared), stash, nonce)
    body = sanitize_html(body)
    if meta:
        body = front_matter_html(meta) + body
    return body, _flatten(getattr(md, "toc_tokens", []), [])


# 与 Python-Markdown 的 ATX 口径保持一致：`#标题`（无空格）也算标题，
# 只写 `#` 的空标题同样计入 toc，否则大纲与源码的行号会对不上。
_ATX_RE = re.compile(r"^ {0,3}(#{1,6})(.*?)\s*#*\s*$")
_SETEXT_RE = re.compile(r"^ {0,3}(=+|-+)\s*$")


def heading_lines(md_text):
    """扫描 Markdown 标题在源码里的行号（1 起）：[(level, text, line_no)]。

    只认自己实现能可靠判断的形式：ATX（`#`）与 setext（下划 `===` / `---`），
    跳过围栏代码块与缩进代码，避免把代码里的 `#` 当成标题。
    开头的 YAML front matter 整块跳过，否则它的收尾 `---` 会被当成 setext 标题，
    与 `render_markdown()` 的 toc 对不上。
    返回顺序与 markdown 的 toc 顺序一致，窗口据此把大纲条目对回源码行。
    """
    normalized = (md_text or "").replace("\r\n", "\n").replace("\r", "\n")
    skipped, rest = _front_matter_lines(normalized)
    lines = rest.split("\n")
    out = []
    fence = None
    for i, raw in enumerate(lines, skipped + 1):
        s = raw.strip()
        if fence:
            if s.startswith(fence):
                fence = None
            continue
        if s.startswith("```") or s.startswith("~~~"):
            fence = s[:3]
            continue
        m = _ATX_RE.match(raw)
        if m:
            out.append((len(m.group(1)), m.group(2).strip(), i))
            continue
        if i >= skipped + 2 and _SETEXT_RE.match(raw):
            prev = lines[i - 2 - skipped]
            body = prev.strip()
            # 上一行得是普通文本：空行、列表、引用、表格、缩进代码都不算
            if body and not body.startswith(("#", ">", "|", "-", "*", "+", "`")) \
                    and not prev.startswith("    "):
                out.append((1 if s[0] == "=" else 2, body, i - 1))
    return out


# ---------- Pygments 样式（按主题缓存） ----------
_PYG_CACHE = {}


def pygments_css(style_name: str) -> str:
    if not HAS_PYGMENTS:
        return ""
    if style_name in _PYG_CACHE:
        return _PYG_CACHE[style_name]
    try:
        raw = HtmlFormatter(style=style_name).get_style_defs(".highlight")
        lines = [line for line in raw.splitlines() if "background" not in line]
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
li.nib-task{list-style:none;}
li.nib-task>input.nib-task{margin:0 8px 0 0;vertical-align:-2px;
  width:14px;height:14px;accent-color:var(--accent);cursor:pointer;}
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
/* YAML front matter：当元信息卡展示，而不是被当成一条分割线 */
.frontmatter{margin:.2em 0 1.4em;padding:10px 14px;border:1px dashed var(--line);
  border-radius:8px;background:var(--code-bg);color:var(--sub);white-space:pre-wrap;
  font:12.5px/1.65 Consolas,"SF Mono",Menlo,monospace;}
@media print{
  body{background:#ffffff !important;color:#1f2328 !important;padding:0;}
  article{max-width:none;}
  a{color:#1f2328;}
  .mermaid,.highlight,.code-wrap,blockquote,tr{break-inside:avoid;}
}
"""

_VARS = """
:root{--bg:%(bg)s;--fg:%(fg)s;--sub:%(sub)s;--line:%(line)s;--accent:%(accent)s;
      --code-bg:%(code_bg)s;--code-fg:%(code_fg)s;--quote-border:%(quote_border)s;
      --quote-fg:%(quote_fg)s;--th-bg:%(th_bg)s;--mermaid-bg:%(mermaid_bg)s;}
"""

_INIT_JS = """
(function () {
  var dark = %(dark)s;

  function renderMath(root) {
    if (!window.katex) return;
    var nodes = root.querySelectorAll('.math-inline,.math-block');
    for (var i = 0; i < nodes.length; i++) {
      var el = nodes[i];
      if (el.getAttribute('data-rendered')) continue;
      var tex = el.getAttribute('data-tex') || '';
      if (!tex.replace(/\\s/g, '')) continue;
      try {
        katex.render(tex, el, {
          displayMode: el.classList.contains('math-block'),
          throwOnError: false, strict: false
        });
        el.setAttribute('data-rendered', '1');
      } catch (e) { el.textContent = tex; }
    }
  }

  var seq = 0;

  function runAll() {
    var mySeq = ++seq;
    window.__nib.renderDone = false;
    enhanceTasks();
    renderMath(document);
    var jobs = [];
    if (document.fonts && document.fonts.ready) jobs.push(document.fonts.ready);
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
        if (nodes.length) jobs.push(mermaid.run({ nodes: nodes }));
      } catch (e) { console.warn('mermaid failed', e); }
    }
    Promise.all(jobs.map(function (p) {
      return Promise.resolve(p).catch(function (e) { console.warn('render failed', e); });
    })).then(function () {
      if (mySeq === seq) window.__nib.renderDone = true;
    });
  }

  // 供 Python 端增量更新：只换正文，不重载 KaTeX / Mermaid 脚本
  window.__nib = {
    renderDone: false,
    update: function (html) {
      try {
        var art = document.querySelector('article');
        if (!art) return false;
        art.innerHTML = html;
        runAll();
        return true;
      } catch (e) { return false; }
    },
    scrollY: function () { return window.scrollY || 0; },
    // 同步滚动：按可滚动高度比例定位，页面不可滚动时返回 false
    scrollToRatio: function (ratio) {
      var max = Math.max(0, document.documentElement.scrollHeight - window.innerHeight);
      if (max <= 0) return false;
      ratio = Math.max(0, Math.min(1, Number(ratio) || 0));
      window.scrollTo(0, Math.round(max * ratio));
      return true;
    },
    // 同步滚动：当前位于可滚动范围的比例
    scrollRatio: function () {
      var max = Math.max(0, document.documentElement.scrollHeight - window.innerHeight);
      return max <= 0 ? 0 : (window.scrollY || 0) / max;
    }
  };

  // 滚动时用 console.log 上报当前位置比例，Python 端拦截后同步编辑器
  var scrollPending = false;
  window.addEventListener('scroll', function () {
    if (scrollPending) return;
    scrollPending = true;
    window.requestAnimationFrame(function () {
      scrollPending = false;
      try {
        if (window.__nib)
          console.log('__nib_scroll:' + window.__nib.scrollRatio().toFixed(5));
      } catch (e) { /* 忽略 */ }
    });
  }, { passive: true });

  // 点预览里的文字：把命中的块交给 Python 端定位源码行（点哪跳哪）
  // 导出的独立 HTML 由浏览器直接打开，没有编辑器可跳，故不启用
  var ENABLE_GOTO = %(goto)s;
  var BLOCK_TAGS = { H1: 1, H2: 1, H3: 1, H4: 1, H5: 1, H6: 1, P: 1,
                     LI: 1, PRE: 1, BLOCKQUOTE: 1, TD: 1, TH: 1, FIGCAPTION: 1 };
  function blockOf(el) {
    while (el && el !== document.body) {
      if (el.tagName && BLOCK_TAGS[el.tagName]) return el;
      el = el.parentElement;
    }
    return null;
  }

  // 任务清单：把 "- [ ]" 变成可点的复选框，点击时回报给 Python 改源码
  function firstTextNode(root) {
    var walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT, {
      acceptNode: function (node) {
        if (!node.nodeValue || !node.nodeValue.replace(/\\s/g, ''))
          return NodeFilter.FILTER_REJECT;
        var p = node.parentElement;
        while (p && p !== root) {
          if (p.tagName === 'UL' || p.tagName === 'OL')
            return NodeFilter.FILTER_REJECT;
          p = p.parentElement;
        }
        return NodeFilter.FILTER_ACCEPT;
      }
    });
    return walker.nextNode();
  }
  function taskText(li) {
    var clone = li.cloneNode(true);
    var subs = clone.querySelectorAll('ul,ol');
    for (var i = 0; i < subs.length; i++) subs[i].remove();
    return (clone.textContent || '').replace(/\\s+/g, ' ').trim().slice(0, 80);
  }
  function enhanceTasks() {
    if (!ENABLE_GOTO) return;
    var items = document.querySelectorAll('article li');
    for (var i = 0; i < items.length; i++) {
      var li = items[i];
      if (li.classList.contains('nib-task')) continue;
      var node = firstTextNode(li);
      if (!node) continue;
      var m = /^\\s*\\[([ xX])\\]\\s+/.exec(node.nodeValue || '');
      if (!m) continue;
      var checked = m[1].toLowerCase() === 'x';
      node.nodeValue = node.nodeValue.slice(m[0].length);
      var box = document.createElement('input');
      box.type = 'checkbox';
      box.className = 'nib-task';
      box.checked = checked;
      box.setAttribute('data-nib-text', taskText(li));
      li.insertBefore(box, li.firstChild);
      li.classList.add('nib-task');
    }
  }

  // 复选框比「点哪跳哪」优先：截住点击，交给 Python 勾选 / 取消
  document.addEventListener('click', function (ev) {
    var box = ev.target;
    if (!box || !box.classList || !box.classList.contains('nib-task')) return;
    // 只截断跳转，不拦截默认动作：复选框照常翻转，checked 即用户想要的新状态
    ev.stopPropagation();
    var total = Math.max(1, document.documentElement.scrollHeight);
    var ratio = Math.min(1, Math.max(0, (window.scrollY + ev.clientY) / total));
    try {
      console.log('__nib_task:' + JSON.stringify({
        text: box.getAttribute('data-nib-text') || '',
        checked: !!box.checked,
        ratio: ratio
      }));
    } catch (e) { /* 忽略 */ }
  }, true);

  document.addEventListener('click', function (ev) {
    if (!ENABLE_GOTO) return;
    if (ev.defaultPrevented || ev.button !== 0) return;
    if (ev.target && ev.target.closest && ev.target.closest('a')) return;
    var sel = window.getSelection();
    if (sel && !sel.isCollapsed && String(sel).trim()) return;
    var el = blockOf(ev.target);
    if (!el) return;
    var text = (el.innerText || '').replace(/\\s+/g, ' ').trim().slice(0, 80);
    if (!text) return;
    var total = Math.max(1, document.documentElement.scrollHeight);
    var ratio = Math.min(1, Math.max(0, (window.scrollY + ev.clientY) / total));
    try {
      console.log('__nib_goto:' + JSON.stringify({
        id: el.id || '', text: text, tag: el.tagName, ratio: ratio
      }));
    } catch (e) { /* 忽略 */ }
  }, false);

  // 导出 PDF 前估页数：按 A4 版心（186 × 273 mm）克隆正文量高度，只用于提示
  function pageEstimate() {
    var art = document.querySelector('article');
    if (!art) return 0;
    var px = 96 / 25.4;
    var probe = art.cloneNode(true);
    var ids = probe.querySelectorAll('[id]');
    for (var i = 0; i < ids.length; i++) ids[i].removeAttribute('id');
    probe.style.cssText = 'position:absolute;left:-100000px;top:0;width:' +
      (186 * px) + 'px;max-width:none;margin:0;padding:0;';
    document.body.appendChild(probe);
    var height = probe.getBoundingClientRect().height;
    probe.remove();
    if (!height) return 0;
    return Math.max(1, Math.ceil(height / (273 * px)));
  }
  window.__nibPageEstimate = pageEstimate;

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


def theme_css(theme, highlight_extra="", content_width=None):
    base = (_VARS % theme) + _COMMON_CSS + "\n/* pygments */\n" + pygments_css(theme["pyg"])
    if theme.get("css_content"):
        base += "\n/* custom theme css */\n" + theme["css_content"]
    if highlight_extra:
        base += "\n/* custom highlight css */\n" + highlight_extra
    if content_width is not None:
        try:
            width = int(content_width)
        except (TypeError, ValueError):
            width = None
        if width is not None:
            # 只改屏幕阅读宽度；@media print 里的 max-width:none 必须保持不变
            rule = "none" if width <= 0 else "%dpx" % width
            base += "\n@media screen{article{max-width:%s;}}" % rule
    return base


def page_html(body, theme, assets, highlight_extra="", content_width=None):
    return _PAGE % {
        "katex_css": assets["katex_css"],
        "katex_js": assets["katex_js"],
        "mermaid_js": assets["mermaid_js"],
        "css": theme_css(theme, highlight_extra, content_width),
        "body": body,
        "init_js": _INIT_JS % {"dark": "true" if theme["dark"] else "false",
                               "goto": "true"},
    }


# =====================================================================
# 五、导出为真正的单文件 HTML（样式、脚本、字体全部内联）
# =====================================================================

_FONT_URL_RE = re.compile(
    r"url\(\s*(['\"]?)(fonts/[^'\"\)]+?)\1\s*\)(?:\s*format\([^)]*\))?", re.I)
_SRC_LIST_RE = re.compile(r"(src\s*:\s*)([^;}]+)")

_FONT_MIME = {".woff2": "font/woff2", ".woff": "font/woff", ".ttf": "font/ttf",
              ".otf": "font/otf", ".eot": "application/vnd.ms-fontobject"}


def _data_uri(path: Path) -> str:
    mime = _FONT_MIME.get(path.suffix.lower()) or mimetypes.guess_type(str(path))[0]
    if not mime:
        mime = "application/octet-stream"
    return "data:%s;base64,%s" % (
        mime, base64.b64encode(path.read_bytes()).decode("ascii"))


def inline_katex_css(css_text, libs_dir):
    """把 KaTeX 样式里的 fonts/ 引用换成 data URI，脱离 libs 目录也能渲染公式。

    只有 woff2 字体会内置，样式里指向缺失格式（woff/ttf）的 url 连同 format 一起删掉，
    避免导出文件里留下悬空相对引用。
    """
    base = Path(libs_dir)

    def repl(m):
        p = base / m.group(2)
        if not p.is_file():
            return ""
        return 'url("%s")' % _data_uri(p)

    css = _FONT_URL_RE.sub(repl, css_text)

    def clean_src(m):
        items = [x.strip() for x in m.group(2).split(",")]
        items = [x for x in items if x]
        return m.group(1) + ", ".join(items)

    return _SRC_LIST_RE.sub(clean_src, css)


def _inline_safe(text, tag):
    """脚本/样式标签内不能出现自身的闭合串，转义后再内联。"""
    return re.sub(r"</(%s)" % tag, r"<\\/\1", text, flags=re.I)


def standalone_page_html(body, theme, highlight_extra="", libs_dir=None):
    """生成不依赖任何外部文件与网络的 HTML，供导出使用。

    libs/ 缺少离线脚本时抛 OSError，由调用方决定是否退回 CDN 版本。
    """
    libs = Path(libs_dir) if libs_dir else RES_DIR / "libs"
    katex_css = libs / "katex.min.css"
    katex_js = libs / "katex.min.js"
    mermaid_js = libs / "mermaid.min.js"
    missing = [p.name for p in (katex_css, katex_js, mermaid_js) if not p.is_file()]
    if missing:
        raise FileNotFoundError("缺少离线资源：" + ", ".join(missing))

    def read(p):
        return p.read_text(encoding="utf-8", errors="replace")

    css = (theme_css(theme, highlight_extra) + "\n/* katex */\n"
           + inline_katex_css(read(katex_css), libs))
    init_js = _INIT_JS % {"dark": "true" if theme["dark"] else "false",
                          "goto": "false"}
    return "".join([
        '<!DOCTYPE html>\n<html lang="zh-CN">\n<head>\n<meta charset="utf-8">\n<style>',
        _inline_safe(css, "style"),
        "</style>\n</head>\n<body><article>\n",
        body,
        "\n</article>\n<script>",
        _inline_safe(read(katex_js), "script"),
        "</script>\n<script>",
        _inline_safe(read(mermaid_js), "script"),
        "</script>\n<script>",
        _inline_safe(init_js, "script"),
        "</script>\n</body>\n</html>\n",
    ])


_IMG_SRC_RE = re.compile(
    r"(<img\b[^>]*?\bsrc\s*=\s*)(?:(['\"])(.*?)\2|([^\s>]+))",
    flags=re.I | re.S)
_MAX_INLINE_IMAGE_BYTES = 20 * 1024 * 1024


def inline_local_images(body, base_dir, max_bytes=_MAX_INLINE_IMAGE_BYTES):
    """把 Markdown 生成的本地 img src 转成 data URI。

    返回 (HTML, 内联张数, 跳过张数)。网络图、data URI、缺失文件和超过
    max_bytes 的文件会保留原 src；调用方应在状态栏说明跳过原因。
    """
    base = Path(base_dir) if base_dir else None
    inlined = 0
    skipped = 0

    def repl(m):
        nonlocal inlined, skipped
        quote = m.group(2) or ""
        raw = m.group(3) if quote else m.group(4)
        src = html.unescape(raw or "").strip()
        lower = src.lower()
        if (not src or lower.startswith(("http://", "https://", "data:",
                                         "mailto:", "ftp://", "//"))
                or src.startswith("#")):
            skipped += 1
            return m.group(0)
        target = src.split("#", 1)[0].split("?", 1)[0]
        target = unquote(target)
        if target.lower().startswith("file://"):
            parsed = urlparse(target)
            target = parsed.path
        if target.startswith("/D:/") and re.match(r"^/[A-Za-z]:/", target):
            target = target[1:]
        path = Path(target)
        if not path.is_absolute():
            if base is None:
                skipped += 1
                return m.group(0)
            path = base / path
        try:
            data = path.read_bytes()
        except OSError:
            skipped += 1
            return m.group(0)
        if len(data) > max_bytes:
            skipped += 1
            return m.group(0)
        mime = mimetypes.guess_type(str(path))[0] or "application/octet-stream"
        uri = "data:%s;base64,%s" % (
            mime, base64.b64encode(data).decode("ascii"))
        inlined += 1
        prefix = m.group(1)
        if quote:
            return prefix + quote + uri + quote
        return prefix + uri

    return _IMG_SRC_RE.sub(repl, body or ""), inlined, skipped

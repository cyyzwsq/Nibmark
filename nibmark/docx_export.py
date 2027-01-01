# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
"""Markdown → Word（.docx）导出。

不依赖 python-docx：直接用标准库拼 OOXML，把 Markdown 渲染出的 HTML
转成标题、段落、列表、引用、代码块、表格、链接和图片。公式与 Mermaid
图无法在 Word 里排版，按源码保留（公式为 TeX，Mermaid 为文本）。
"""
import hashlib
import io
import re
import struct
import zipfile
from dataclasses import dataclass, field, replace
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote, urlparse
from urllib.request import url2pathname
from xml.sax.saxutils import escape

from .render import render_markdown, split_front_matter

_NS = (
    'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" '
    'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" '
    'xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing" '
    'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
    'xmlns:pic="http://schemas.openxmlformats.org/drawingml/2006/picture"'
)
_VOID = {"br", "hr", "img", "input", "meta", "link", "col", "source", "wbr"}
_HEADINGS = {"h1": 1, "h2": 2, "h3": 3, "h4": 4, "h5": 5, "h6": 6}
_TEXT_WIDTH = 9026          # A4 减去左右各 1440 twips 的版心宽度
_MAX_IMAGE_W = 5760000      # 16 cm，单位 EMU
_MAX_IMAGE_H = 7000000      # 约 19.4 cm
_CJK = "\u2e80-\u9fff\uf900-\ufaff\uff00-\uffef"


class _Node:
    __slots__ = ("tag", "attrs", "children")

    def __init__(self, tag, attrs=None):
        self.tag = tag
        self.attrs = attrs or {}
        self.children = []


class _TreeParser(HTMLParser):
    """把渲染后的 HTML 收成一棵树；只处理成对标签，忽略自闭合细节。"""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.root = _Node("root")
        self.stack = [self.root]

    def handle_starttag(self, tag, attrs):
        node = _Node(tag, {k.lower(): (v or "") for k, v in attrs})
        self.stack[-1].children.append(node)
        if tag not in _VOID:
            self.stack.append(node)

    def handle_startendtag(self, tag, attrs):
        node = _Node(tag, {k.lower(): (v or "") for k, v in attrs})
        self.stack[-1].children.append(node)

    def handle_endtag(self, tag):
        for i in range(len(self.stack) - 1, 0, -1):
            if self.stack[i].tag == tag:
                del self.stack[i:]
                return

    def handle_data(self, data):
        self.stack[-1].children.append(data)


@dataclass
class DocxStats:
    paragraphs: int = 0
    images: int = 0
    tables: int = 0


@dataclass
class _Piece:
    text: str = ""
    image: bytes = None
    ext: str = ""
    width: int = 0
    height: int = 0
    alt: str = ""
    href: str = ""
    bold: bool = False
    italic: bool = False
    strike: bool = False
    code: bool = False


@dataclass
class _Style:
    bold: bool = False
    italic: bool = False
    strike: bool = False
    code: bool = False
    href: str = ""


@dataclass
class _ImageRef:
    rid: str
    target: str
    width: int
    height: int
    alt: str


@dataclass
class _Package:
    body: list = field(default_factory=list)
    rels: list = field(default_factory=list)
    media: dict = field(default_factory=dict)
    hyperlinks: dict = field(default_factory=dict)
    image_cache: dict = field(default_factory=dict)
    stats: DocxStats = field(default_factory=DocxStats)
    next_rid: int = 1
    next_pic: int = 1


def _clean_text(text):
    """把 HTML 里的换行收成空格；中文之间的换行直接去掉，避免多出空格。"""
    text = re.sub(r"(?<=[%s])[ \t]*\n[ \t]*(?=[%s])" % (_CJK, _CJK), "", text)
    text = re.sub(r"[ \t]*\n[ \t]*", " ", text)
    return re.sub(r"[ \t]{2,}", " ", text)


def _text_escape(text):
    return escape(text, {'"': "&quot;"})


def _attr(value):
    return escape(str(value), {'"': "&quot;"})


def _add_piece(pieces, piece):
    if piece.text:
        if pieces and not pieces[-1].image and pieces[-1].href == piece.href \
                and pieces[-1].bold == piece.bold and pieces[-1].italic == piece.italic \
                and pieces[-1].strike == piece.strike and pieces[-1].code == piece.code:
            pieces[-1].text += piece.text
            return
    if not piece.text and not piece.image:
        return
    pieces.append(piece)


def _inline(node, style, pieces, exporter):
    if isinstance(node, str):
        text = node if style.code else _clean_text(node)
        if text:
            _add_piece(pieces, _Piece(
                text=text, href=style.href, bold=style.bold,
                italic=style.italic, strike=style.strike, code=style.code))
        return
    tag = node.tag
    if tag in ("strong", "b"):
        style = replace(style, bold=True)
    elif tag in ("em", "i"):
        style = replace(style, italic=True)
    elif tag in ("s", "del", "strike"):
        style = replace(style, strike=True)
    elif tag == "code":
        style = replace(style, code=True)
    elif tag == "a":
        style = replace(style, href=node.attrs.get("href", "").strip())
    elif tag == "br":
        _add_piece(pieces, _Piece(text="\n", href=style.href,
                                  bold=style.bold, italic=style.italic,
                                  strike=style.strike, code=style.code))
        return
    elif tag == "img":
        src = node.attrs.get("src", "").strip()
        alt = node.attrs.get("alt", "").strip()
        image = exporter.load_image(src)
        if image is None:
            _add_piece(pieces, _Piece(
                text="[图片%s]" % ("：" + alt if alt else ""),
                href=style.href, italic=True))
            return
        data, ext, width, height = image
        _add_piece(pieces, _Piece(image=data, ext=ext, width=width,
                                  height=height, alt=alt, href=style.href))
        return
    elif tag == "span" and "math-inline" in node.attrs.get("class", ""):
        tex = node.attrs.get("data-tex", "")
        _add_piece(pieces, _Piece(text="$%s$" % tex, href=style.href, code=True))
        return
    for child in node.children:
        _inline(child, style, pieces, exporter)


def _node_text(node):
    if isinstance(node, str):
        return node
    return "".join(_node_text(c) for c in node.children)


def _find_tag(node, tag):
    if isinstance(node, str):
        return None
    if node.tag == tag:
        return node
    for child in node.children:
        found = _find_tag(child, tag)
        if found is not None:
            return found
    return None


def _image_kind(data):
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if data.startswith(b"\xff\xd8\xff"):
        return "jpg"
    if data[:6] in (b"GIF87a", b"GIF89a"):
        return "gif"
    return ""


def _image_size(data, kind):
    """读像素宽高；只支持 PNG / JPEG / GIF，读不出来按 0 处理。"""
    try:
        if kind == "png" and len(data) >= 24:
            return struct.unpack(">II", data[16:24])
        if kind == "gif" and len(data) >= 10:
            return struct.unpack("<HH", data[6:10])
        if kind == "jpg":
            i = 2
            while i + 9 < len(data):
                if data[i] != 0xFF:
                    i += 1
                    continue
                marker = data[i + 1]
                if marker in (0xD8, 0xD9) or 0xD0 <= marker <= 0xD7:
                    i += 2
                    continue
                seg = struct.unpack(">H", data[i + 2:i + 4])[0]
                if marker in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7,
                              0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
                    h, w = struct.unpack(">HH", data[i + 5:i + 9])
                    return w, h
                i += 2 + seg
    except (struct.error, IndexError):
        return 0, 0
    return 0, 0


def _resolve_src(src, base_dir):
    """返回本地图片路径；远程地址与无法识别的位置返回 None。"""
    src = (src or "").strip()
    if not src:
        return None
    if src.startswith("data:"):
        return None
    if re.match(r"^[A-Za-z]:[\\/]", src):
        path = Path(src)
        return path
    parsed = urlparse(src)
    if parsed.scheme in ("http", "https"):
        return None
    if parsed.scheme == "file":
        path = Path(url2pathname(parsed.path))
    elif parsed.scheme:
        return None
    else:
        path = Path(unquote(src))
    if not path.is_absolute():
        path = Path(base_dir) / path
    try:
        return path.resolve()
    except OSError:
        return path


def _emu(width, height):
    """像素按 96 dpi 换算成 EMU，并限制在版心内。"""
    if width <= 0 or height <= 0:
        width, height = 320, 240
    cx, cy = width * 9525, height * 9525
    scale = min(1.0, _MAX_IMAGE_W / cx, _MAX_IMAGE_H / cy)
    return max(1, int(cx * scale)), max(1, int(cy * scale))


class _Exporter:
    def __init__(self, base_dir):
        self.base_dir = Path(base_dir)
        self.pkg = _Package()
        # 文档必须显式挂上样式部件，Word 才会用我们定义的标题 / 正文样式
        self.pkg.rels.append((
            "rId1",
            "http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles",
            "styles.xml", None))
        self.pkg.next_rid = 2

    # ------------------------------------------------------------ 图片与链接
    def load_image(self, src):
        path = _resolve_src(src, self.base_dir)
        if path is None:
            return None
        try:
            key = str(path)
            if key in self.pkg.image_cache:
                return self.pkg.image_cache[key]
            data = path.read_bytes()
        except OSError:
            return None
        kind = _image_kind(data)
        if not kind:
            return None
        width, height = _image_size(data, kind)
        result = (data, kind, width, height)
        self.pkg.image_cache[key] = result
        return result

    def _image_rel(self, data, ext):
        digest = hashlib.sha1(data).hexdigest()
        for rid, (target, _) in self.pkg.media.items():
            if target == digest:
                return rid, digest
        name = "image%d.%s" % (len(self.pkg.media) + 1, ext)
        rid = self._new_rid()
        self.pkg.media[rid] = (digest, name)
        self.pkg.rels.append((rid,
                              "http://schemas.openxmlformats.org/officeDocument/"
                              "2006/relationships/image",
                              "media/" + name, None))
        return rid, digest

    def _link_rel(self, href):
        href = (href or "").strip()
        if not href or href.startswith("#"):
            return None
        if href in self.pkg.hyperlinks:
            return self.pkg.hyperlinks[href]
        rid = self._new_rid()
        self.pkg.hyperlinks[href] = rid
        self.pkg.rels.append((rid,
                              "http://schemas.openxmlformats.org/officeDocument/"
                              "2006/relationships/hyperlink",
                              href, "External"))
        return rid

    def _new_rid(self):
        rid = "rId%d" % self.pkg.next_rid
        self.pkg.next_rid += 1
        return rid

    # ------------------------------------------------------------ 行内内容
    def drawing(self, piece):
        rid, _ = self._image_rel(piece.image, piece.ext)
        cx, cy = _emu(piece.width, piece.height)
        pid = self.pkg.next_pic
        self.pkg.next_pic += 1
        name = "图片 %d" % pid
        alt = _attr(piece.alt or name)
        self.pkg.stats.images += 1
        return (
            '<w:r><w:drawing><wp:inline distT="0" distB="0" distL="0" distR="0">'
            '<wp:extent cx="%d" cy="%d"/><wp:docPr id="%d" name="%s" descr="%s"/>'
            '<a:graphic><a:graphicData uri="http://schemas.openxmlformats.org/'
            'drawingml/2006/picture"><pic:pic>'
            '<pic:nvPicPr><pic:cNvPr id="%d" name="%s"/><pic:cNvPicPr/></pic:nvPicPr>'
            '<pic:blipFill><a:blip r:embed="%s"/><a:stretch><a:fillRect/>'
            '</a:stretch></pic:blipFill>'
            '<pic:spPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="%d" cy="%d"/></a:xfrm>'
            '<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></pic:spPr>'
            '</pic:pic></a:graphicData></a:graphic></wp:inline></w:drawing></w:r>'
        ) % (cx, cy, pid, name, alt, pid, name, rid, cx, cy)

    def run(self, piece):
        if piece.image:
            return self.drawing(piece)
        text = piece.text
        if not text:
            return ""
        rpr = []
        if piece.code:
            rpr.append(
                '<w:rFonts w:ascii="Consolas" w:hAnsi="Consolas" w:eastAsia="宋体"/>'
                '<w:sz w:val="18"/><w:szCs w:val="18"/>'
                '<w:shd w:val="clear" w:color="auto" w:fill="F2F3F5"/>')
        if piece.bold:
            rpr.append("<w:b/><w:bCs/>")
        if piece.italic:
            rpr.append("<w:i/><w:iCs/>")
        if piece.strike:
            rpr.append("<w:strike/>")
        if piece.href:
            rpr.append('<w:rStyle w:val="Hyperlink"/>')
        rpr_xml = "<w:rPr>%s</w:rPr>" % "".join(rpr) if rpr else ""
        chunks = []
        parts = text.split("\n")
        for i, part in enumerate(parts):
            if i:
                chunks.append("<w:br/>")
            if part:
                chunks.append('<w:t xml:space="preserve">%s</w:t>' % _text_escape(part))
        if not chunks:
            return ""
        content = "<w:r>%s%s</w:r>" % (rpr_xml, "".join(chunks))
        rid = self._link_rel(piece.href) if piece.href else None
        if rid:
            return '<w:hyperlink r:id="%s" w:history="1">%s</w:hyperlink>' % (rid, content)
        return content

    # ------------------------------------------------------------ 段落与块
    def paragraph(self, pieces, style=None, indent=None, hanging=None,
                  marker=None, align=None, spacing=None, borders=None,
                  keep_next=False, count=True):
        ppr = []
        if style:
            ppr.append('<w:pStyle w:val="%s"/>' % style)
        if keep_next:
            ppr.append("<w:keepNext/><w:keepLines/>")
        if borders:
            ppr.append(borders)
        if spacing:
            ppr.append(spacing)
        if indent is not None or hanging is not None:
            attrs = []
            if indent is not None:
                attrs.append('w:left="%d"' % indent)
            if hanging is not None:
                attrs.append('w:hanging="%d"' % hanging)
            ppr.append("<w:ind %s/>" % " ".join(attrs))
        if align:
            ppr.append('<w:jc w:val="%s"/>' % align)
        ppr_xml = "<w:pPr>%s</w:pPr>" % "".join(ppr) if ppr else ""
        runs = []
        if marker:
            runs.append(self.run(_Piece(text=marker + "\u00a0")))
        for piece in pieces:
            runs.append(self.run(piece))
        if count:
            self.pkg.stats.paragraphs += 1
        return "<w:p>%s%s</w:p>" % (ppr_xml, "".join(runs))

    def code_block(self, text, label=""):
        text = text.replace("\r\n", "\n").replace("\r", "\n").strip("\n")
        pieces = [_Piece(text=text or " ")]
        p = self.paragraph(
            pieces, style="CodeBlock",
            spacing='<w:spacing w:before="0" w:after="0" w:line="240" '
                    'w:lineRule="auto"/>')
        return p

    def math_block(self, tex):
        return self.paragraph(
            [_Piece(text="$$%s$$" % tex, code=True)],
            align="center",
            spacing='<w:spacing w:before="120" w:after="120"/>')

    def table(self, node):
        rows = []
        for tr in _iter_tag(node, "tr"):
            cells = [c for c in tr.children
                     if not isinstance(c, str) and c.tag in ("td", "th")]
            if cells:
                rows.append((cells, any(c.tag == "th" for c in cells)))
        if not rows:
            return
        cols = max(len(cells) for cells, _ in rows)
        width = _TEXT_WIDTH // cols
        self.pkg.stats.tables += 1
        parts = [
            '<w:tbl><w:tblPr><w:tblW w:w="%d" w:type="dxa"/><w:tblLayout w:type="autofit"/>'
            '<w:tblBorders>%s</w:tblBorders>'
            '<w:tblCellMar><w:top w:w="80" w:type="dxa"/><w:left w:w="120" w:type="dxa"/>'
            '<w:bottom w:w="80" w:type="dxa"/><w:right w:w="120" w:type="dxa"/></w:tblCellMar>'
            '</w:tblPr><w:tblGrid>%s</w:tblGrid>' % (
                _TEXT_WIDTH,
                "".join('<w:%s w:val="single" w:sz="4" w:space="0" w:color="D0D7DE"/>' % side
                        for side in ("top", "left", "bottom", "right", "insideH", "insideV")),
                "".join('<w:gridCol w:w="%d"/>' % width for _ in range(cols))),
        ]
        for cells, header in rows:
            parts.append("<w:tr><w:trPr><w:cantSplit/>%s</w:trPr>"
                         % ("<w:tblHeader/>" if header else ""))
            for i in range(cols):
                cell = cells[i] if i < len(cells) else None
                pieces = []
                if cell is not None:
                    style = _Style(bold=header)
                    for child in cell.children:
                        _inline(child, style, pieces, self)
                shading = '<w:shd w:val="clear" w:color="auto" w:fill="F6F8FA"/>' \
                    if header else ""
                parts.append(
                    '<w:tc><w:tcPr><w:tcW w:w="%d" w:type="dxa"/>%s'
                    '<w:vAlign w:val="center"/></w:tcPr>%s</w:tc>' % (
                        width, shading,
                        self.paragraph(pieces, spacing='<w:spacing w:before="0" w:after="0"/>',
                                       count=False)))
            parts.append("</w:tr>")
        parts.append("</w:tbl>")
        self.pkg.body.append("".join(parts))

    def list_block(self, node, ordered, depth=0):
        index = 0
        for li in node.children:
            if isinstance(li, str) or li.tag != "li":
                continue
            index += 1
            pieces, nested = [], []
            for child in li.children:
                if isinstance(child, str):
                    _inline(child, _Style(), pieces, self)
                elif child.tag in ("ul", "ol"):
                    nested.append(child)
                elif child.tag == "p":
                    for sub in child.children:
                        _inline(sub, _Style(), pieces, self)
                else:
                    _inline(child, _Style(), pieces, self)
            marker = "•" if not ordered else "%d." % index
            self.pkg.body.append(self.paragraph(
                pieces, indent=360 + depth * 360, hanging=360, marker=marker,
                spacing='<w:spacing w:after="60"/>'))
            for sub in nested:
                self.list_block(sub, sub.tag == "ol", depth + 1)

    def blocks(self, nodes, quote=False):
        for node in nodes:
            if isinstance(node, str):
                if node.strip():
                    self.pkg.body.append(self.paragraph(
                        [_Piece(text=_clean_text(node))]))
                continue
            tag = node.tag
            if tag in _HEADINGS:
                pieces = []
                for child in node.children:
                    _inline(child, _Style(bold=True), pieces, self)
                self.pkg.body.append(self.paragraph(
                    pieces, style="Heading%d" % _HEADINGS[tag],
                    keep_next=True,
                    spacing='<w:spacing w:before="240" w:after="120"/>'))
            elif tag == "p":
                pieces = []
                for child in node.children:
                    _inline(child, _Style(), pieces, self)
                self.pkg.body.append(self.paragraph(
                    pieces, style="Quote" if quote else None))
            elif tag in ("ul", "ol"):
                self.list_block(node, tag == "ol")
            elif tag == "blockquote":
                self.blocks(node.children, quote=True)
            elif tag == "pre":
                self.pkg.body.append(self.code_block(_node_text(node)))
            elif tag == "div":
                cls = node.attrs.get("class", "")
                if "code-wrap" in cls:
                    # 外面的 code-lang 徽标是网页上的装饰，Word 里只取代码本身
                    pre = _find_tag(node, "pre")
                    self.pkg.body.append(
                        self.code_block(_node_text(pre) if pre is not None else ""))
                elif "highlight" in cls:
                    pre = _find_tag(node, "pre")
                    self.pkg.body.append(
                        self.code_block(_node_text(pre) if pre is not None else ""))
                elif "mermaid" in cls:
                    self.pkg.body.append(self.code_block(_node_text(node)))
                elif "math-block" in cls:
                    self.pkg.body.append(self.math_block(node.attrs.get("data-tex", "")))
                else:
                    self.blocks(node.children, quote=quote)
            elif tag == "table":
                self.table(node)
            elif tag == "hr":
                self.pkg.body.append(
                    '<w:p><w:pPr><w:pBdr><w:bottom w:val="single" w:sz="6" '
                    'w:space="1" w:color="D0D7DE"/></w:pBdr></w:pPr></w:p>')
            elif tag == "img":
                pieces = []
                _inline(node, _Style(), pieces, self)
                self.pkg.body.append(self.paragraph(pieces, align="center"))
            else:
                self.blocks(node.children, quote=quote)

    def build(self, md_text, title):
        # front matter 是给编辑器/静态站用的元信息，不进 Word 正文
        _, body_text = split_front_matter(md_text or "")
        html, _ = render_markdown(body_text)
        parser = _TreeParser()
        parser.feed(html)
        parser.close()
        self.blocks(parser.root.children)
        document = _document_xml(self.pkg)
        return _zip_bytes(self.pkg, document, title)


def _iter_tag(node, tag):
    for child in node.children:
        if isinstance(child, str):
            continue
        if child.tag == tag:
            yield child
        else:
            yield from _iter_tag(child, tag)


def _document_xml(pkg):
    body = "".join(pkg.body)
    sect = (
        '<w:sectPr><w:pgSz w:w="11906" w:h="16838"/>'
        '<w:pgMar w:top="1440" w:right="1440" w:bottom="1440" w:left="1440" '
        'w:header="720" w:footer="720" w:gutter="0"/>'
        '<w:cols w:space="720"/><w:docGrid w:linePitch="312"/></w:sectPr>'
    )
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
        '<w:document %s><w:body>%s%s</w:body></w:document>' % (_NS, body, sect)
    )


_STYLES = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:styles %(ns)s>
<w:docDefaults><w:rPrDefault><w:rPr>
<w:rFonts w:ascii="Calibri" w:hAnsi="Calibri" w:eastAsia="宋体" w:cs="Calibri"/>
<w:sz w:val="21"/><w:szCs w:val="21"/><w:lang w:val="en-US" w:eastAsia="zh-CN"/>
</w:rPr></w:rPrDefault><w:pPrDefault><w:pPr>
<w:spacing w:after="120" w:line="320" w:lineRule="auto"/>
</w:pPr></w:pPrDefault></w:docDefaults>
<w:style w:type="paragraph" w:default="1" w:styleId="Normal">
<w:name w:val="Normal"/><w:qFormat/></w:style>
<w:style w:type="paragraph" w:styleId="Heading1"><w:name w:val="heading 1"/>
<w:basedOn w:val="Normal"/><w:next w:val="Normal"/><w:qFormat/>
<w:pPr><w:keepNext/><w:outlineLvl w:val="0"/></w:pPr>
<w:rPr><w:rFonts w:ascii="微软雅黑" w:hAnsi="微软雅黑" w:eastAsia="微软雅黑"/>
<w:b/><w:bCs/><w:color w:val="1F2328"/><w:sz w:val="36"/><w:szCs w:val="36"/></w:rPr></w:style>
<w:style w:type="paragraph" w:styleId="Heading2"><w:name w:val="heading 2"/>
<w:basedOn w:val="Normal"/><w:next w:val="Normal"/><w:qFormat/>
<w:pPr><w:keepNext/><w:outlineLvl w:val="1"/></w:pPr>
<w:rPr><w:rFonts w:ascii="微软雅黑" w:hAnsi="微软雅黑" w:eastAsia="微软雅黑"/>
<w:b/><w:bCs/><w:color w:val="1F2328"/><w:sz w:val="30"/><w:szCs w:val="30"/></w:rPr></w:style>
<w:style w:type="paragraph" w:styleId="Heading3"><w:name w:val="heading 3"/>
<w:basedOn w:val="Normal"/><w:next w:val="Normal"/><w:qFormat/>
<w:pPr><w:keepNext/><w:outlineLvl w:val="2"/></w:pPr>
<w:rPr><w:rFonts w:ascii="微软雅黑" w:hAnsi="微软雅黑" w:eastAsia="微软雅黑"/>
<w:b/><w:bCs/><w:color w:val="1F2328"/><w:sz w:val="26"/><w:szCs w:val="26"/></w:rPr></w:style>
<w:style w:type="paragraph" w:styleId="Heading4"><w:name w:val="heading 4"/>
<w:basedOn w:val="Normal"/><w:next w:val="Normal"/><w:qFormat/>
<w:pPr><w:keepNext/><w:outlineLvl w:val="3"/></w:pPr>
<w:rPr><w:rFonts w:ascii="微软雅黑" w:hAnsi="微软雅黑" w:eastAsia="微软雅黑"/>
<w:b/><w:bCs/><w:sz w:val="23"/><w:szCs w:val="23"/></w:rPr></w:style>
<w:style w:type="paragraph" w:styleId="Heading5"><w:name w:val="heading 5"/>
<w:basedOn w:val="Normal"/><w:next w:val="Normal"/><w:qFormat/>
<w:pPr><w:keepNext/><w:outlineLvl w:val="4"/></w:pPr>
<w:rPr><w:rFonts w:ascii="微软雅黑" w:hAnsi="微软雅黑" w:eastAsia="微软雅黑"/>
<w:b/><w:bCs/><w:sz w:val="21"/><w:szCs w:val="21"/></w:rPr></w:style>
<w:style w:type="paragraph" w:styleId="Heading6"><w:name w:val="heading 6"/>
<w:basedOn w:val="Normal"/><w:next w:val="Normal"/><w:qFormat/>
<w:pPr><w:keepNext/><w:outlineLvl w:val="5"/></w:pPr>
<w:rPr><w:rFonts w:ascii="微软雅黑" w:hAnsi="微软雅黑" w:eastAsia="微软雅黑"/>
<w:b/><w:bCs/><w:color w:val="57606A"/><w:sz w:val="20"/><w:szCs w:val="20"/></w:rPr></w:style>
<w:style w:type="paragraph" w:styleId="Quote"><w:name w:val="Quote"/>
<w:basedOn w:val="Normal"/><w:qFormat/>
<w:pPr>
<w:pBdr><w:left w:val="single" w:sz="18" w:space="8" w:color="D0D7DE"/></w:pBdr>
<w:spacing w:before="80" w:after="120"/><w:ind w:left="480" w:right="240"/></w:pPr>
<w:rPr><w:color w:val="57606A"/></w:rPr></w:style>
<w:style w:type="paragraph" w:styleId="CodeBlock"><w:name w:val="Code Block"/>
<w:basedOn w:val="Normal"/><w:qFormat/>
<w:pPr>
<w:pBdr><w:top w:val="single" w:sz="4" w:space="4" w:color="E4E8EC"/>
<w:left w:val="single" w:sz="4" w:space="4" w:color="E4E8EC"/>
<w:bottom w:val="single" w:sz="4" w:space="4" w:color="E4E8EC"/>
<w:right w:val="single" w:sz="4" w:space="4" w:color="E4E8EC"/></w:pBdr>
<w:shd w:val="clear" w:color="auto" w:fill="F6F8FA"/>
<w:spacing w:before="80" w:after="160" w:line="240" w:lineRule="auto"/>
<w:ind w:left="240" w:right="240"/></w:pPr>
<w:rPr><w:rFonts w:ascii="Consolas" w:hAnsi="Consolas" w:eastAsia="宋体"/>
<w:sz w:val="18"/><w:szCs w:val="18"/></w:rPr></w:style>
<w:style w:type="character" w:styleId="Hyperlink"><w:name w:val="Hyperlink"/>
<w:rPr><w:color w:val="0969DA"/><w:u w:val="single"/></w:rPr></w:style>
</w:styles>"""


def _rels_xml(pkg):
    root = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/'
        'officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>'
        '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/'
        'package/2006/relationships/metadata/core-properties" Target="docProps/core.xml"/>'
        '</Relationships>'
    )
    doc = [
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
    ]
    for rid, typ, target, mode in pkg.rels:
        extra = ' TargetMode="%s"' % mode if mode else ""
        doc.append('<Relationship Id="%s" Type="%s" Target="%s"%s/>'
                   % (rid, typ, _attr(target), extra))
    doc.append("</Relationships>")
    return root, "".join(doc)


def _content_types(pkg):
    exts = {".rels", ".xml"}
    for _, (_, name) in pkg.media.items():
        exts.add(Path(name).suffix)
    defaults = []
    types = {".rels": "application/vnd.openxmlformats-package.relationships+xml",
             ".xml": "application/xml",
             ".png": "image/png", ".jpg": "image/jpeg", ".gif": "image/gif"}
    for ext in sorted(exts):
        defaults.append('<Default Extension="%s" ContentType="%s"/>'
                        % (ext.lstrip("."), types.get(ext, "application/octet-stream")))
    overrides = [
        ('/word/document.xml',
         'application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml'),
        ('/word/styles.xml',
         'application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml'),
        ('/docProps/core.xml',
         'application/vnd.openxmlformats-package.core-properties+xml'),
    ]
    body = "".join('<Override PartName="%s" ContentType="%s"/>' % pair
                   for pair in overrides)
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        + "".join(defaults) + body + "</Types>"
    )


def _core_xml(title):
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
        '<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/'
        'metadata/core-properties" xmlns:dc="http://purl.org/dc/elements/1.1/" '
        'xmlns:dcterms="http://purl.org/dc/terms/" '
        'xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">'
        '<dc:title>%s</dc:title><dc:creator>Nibmark</dc:creator>'
        '<cp:lastModifiedBy>Nibmark</cp:lastModifiedBy>'
        '<dcterms:created xsi:type="dcterms:W3CDTF">%s</dcterms:created>'
        '<dcterms:modified xsi:type="dcterms:W3CDTF">%s</dcterms:modified>'
        '</cp:coreProperties>' % (_text_escape(title or "Nibmark 文档"), now, now)
    )


def _zip_bytes(pkg, document, title):
    root_rels, doc_rels = _rels_xml(pkg)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", _content_types(pkg))
        z.writestr("_rels/.rels", root_rels)
        z.writestr("docProps/core.xml", _core_xml(title))
        z.writestr("word/document.xml", document)
        z.writestr("word/styles.xml", _STYLES % {"ns": _NS})
        z.writestr("word/_rels/document.xml.rels", doc_rels)
        for _, (data, name) in pkg.media.items():
            z.writestr("word/media/" + name, data)
    return buf.getvalue()


def build_docx(md_text, base_dir=".", title=""):
    """返回 (docx 字节, DocxStats)，不落盘，方便测试。"""
    exporter = _Exporter(base_dir)
    data = exporter.build(md_text, title)
    return data, exporter.pkg.stats


def write_docx(md_text, path, base_dir=".", title=""):
    data, stats = build_docx(md_text, base_dir, title)
    Path(path).write_bytes(data)
    return stats


def image_count(md_text, base_dir="."):
    """导出前统计能嵌入的本地图片数，给界面提示用（不生成整份文档）。"""
    exporter = _Exporter(base_dir)
    html, _ = render_markdown(md_text or "")
    parser = _TreeParser()
    parser.feed(html)
    parser.close()
    count = 0
    for node in _iter_tag(parser.root, "img"):
        if exporter.load_image(node.attrs.get("src", "")) is not None:
            count += 1
    return count

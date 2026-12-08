"""A finished Word paper (.docx) -> text the scan model can read, with its pictures (docs/WORD_PAPER_QUESTION_MARKS_PLAN.md).

The file's own XML is read (nothing is OCR'd, so the wording is exact): paragraphs with Word's automatic numbers
worked out, tables row by row, text boxes, equations as LaTeX and ``[pic N]`` where a picture sits. A Word file is a
zip from an untrusted person, so its size is checked before anything is unpacked, XML entities are never resolved and
linked (outside) pictures are never fetched.
"""
import io
import posixpath
import re
import zipfile
from typing import Any, Dict, List, Optional

from lxml import etree

MAX_FILE_BYTES = 10 * 1024 * 1024
MAX_UNPACKED_BYTES = 80 * 1024 * 1024
MAX_ENTRIES = 3000
MAX_TEXT = 45000
MAX_PIXELS = 40_000_000
# A picture printed at least 100 x 40 mm (in Word's EMU units) may be a scan of whole questions, not a drawing.
LARGE_WIDTH, LARGE_HEIGHT = 3_600_000, 1_440_000

MSG_NOT_DOCX = 'This is not a Word .docx file. In Word choose File, Save As, "Word Document (.docx)" and upload that.'
MSG_NOT_PAPER = 'Choose a Word .docx or PDF file. For an older Word file choose File, Save As, "Word Document (.docx)".'
MSG_TOO_BIG = 'The file is too big (10 MB at most). Make its pictures smaller and try again.'
MSG_UNREADABLE = 'This Word file could not be opened. Open it in Word, save it again as .docx and retry.'
MSG_TOO_LONG = 'This Word file is too long to be one paper. Upload one paper at a time.'
MSG_EMPTY = 'No text was found in this Word file. If its pages are pictures, use the photo scan instead.'

W = '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'
M = '{http://schemas.openxmlformats.org/officeDocument/2006/math}'
R = '{http://schemas.openxmlformats.org/officeDocument/2006/relationships}'
MC = '{http://schemas.openxmlformats.org/markup-compatibility/2006}'
A = '{http://schemas.openxmlformats.org/drawingml/2006/main}'
V = '{urn:schemas-microsoft-com:vml}'
REL = '{http://schemas.openxmlformats.org/package/2006/relationships}'


class DocxError(Exception):
    """A problem whose message is safe to show the teacher."""


class WordPaper:
    """``lines``: the paper as text. ``pictures``: number -> the picture file's bytes. ``large``: the numbers of pictures
    printed big enough to be a scan of whole questions (some teachers paste them in)."""

    def __init__(self):
        self.lines: List[str] = []
        self.pictures: Dict[int, bytes] = {}
        self.large: set = set()
        self.floating: set = set()  # pictures laid over the page, perhaps over another picture
        self.tables = 0
        self.bidi_tables: set = set()  # which tables (0, 1, 2...) Word draws right to left

    @property
    def text(self) -> str:
        return '\n'.join(self.lines)


def _parse(data: bytes):
    return etree.fromstring(data, etree.XMLParser(resolve_entities=False, no_network=True, load_dtd=False, huge_tree=False))


def _int(value: Any, default: int) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _roman(n: int) -> str:
    out = ''
    for value, letters in ((100, 'c'), (90, 'xc'), (50, 'l'), (40, 'xl'), (10, 'x'), (9, 'ix'), (5, 'v'), (4, 'iv'), (1, 'i')):
        while n >= value:
            out, n = out + letters, n - value
    return out


def _number(n: int, fmt: str) -> str:
    if fmt in ('lowerLetter', 'upperLetter'):
        text = chr(97 + (n - 1) % 26)
    elif fmt in ('lowerRoman', 'upperRoman') and n < 1000:
        text = _roman(n)
    else:
        return str(n)
    return text.upper() if fmt.startswith('upper') else text


class _Numbering:
    """Word's automatic numbers: they are not in the text, only counted from numbering.xml."""

    def __init__(self, root, styles=None):
        # A paragraph can get its number from its style ("List Number"), or a style that one is based on.
        self.styles = {s.get(W + 'styleId'): s for s in styles.findall(W + 'style')} if styles is not None else {}
        self.levels: Dict[tuple, Dict[str, Any]] = {}
        self.counts: Dict[tuple, int] = {}
        if root is None:
            return
        abstract = {a.get(W + 'abstractNumId'): a for a in root.findall(W + 'abstractNum')}
        for num in root.findall(W + 'num'):
            ref = num.find(W + 'abstractNumId')
            base = abstract.get(ref.get(W + 'val')) if ref is not None else None
            if base is None:
                continue
            for lvl in base.findall(W + 'lvl'):
                self.levels[(num.get(W + 'numId'), lvl.get(W + 'ilvl'))] = self._level(lvl)
            for override in num.findall(W + 'lvlOverride'):
                key = (num.get(W + 'numId'), override.get(W + 'ilvl'))
                if override.find(W + 'lvl') is not None:
                    self.levels[key] = self._level(override.find(W + 'lvl'))
                start = override.find(W + 'startOverride')
                if start is not None and key in self.levels:
                    self.levels[key] = dict(self.levels[key], start=_int(start.get(W + 'val'), 1))

    @staticmethod
    def _level(lvl) -> Dict[str, Any]:
        def val(name, default):
            found = lvl.find(W + name)
            return found.get(W + 'val') if found is not None else default
        return {'fmt': val('numFmt', 'decimal'), 'text': val('lvlText', '%1.') or '', 'start': _int(val('start', '1'), 1)}

    def _of(self, paragraph):
        """(numId, level) of a paragraph: its own, else its style's."""
        num_id = level = None
        node, seen = paragraph, set()
        style = paragraph.find(f'{W}pPr/{W}pStyle')
        while node is not None:
            for name in ('numId', 'ilvl'):
                found = node.find(f'{W}pPr/{W}numPr/{W}{name}')
                if found is not None and name == 'numId':
                    num_id = num_id or found.get(W + 'val')
                elif found is not None:
                    level = level or found.get(W + 'val')
            if num_id is not None or style is None or style.get(W + 'val') in seen:
                break
            seen.add(style.get(W + 'val'))
            node = self.styles.get(style.get(W + 'val'))
            style = node.find(W + 'basedOn') if node is not None else None
        return num_id, level or '0'

    def prefix(self, paragraph) -> str:
        num_id, level = self._of(paragraph)
        spec = self.levels.get((num_id, level))
        if spec is None:
            return ''
        key = (num_id, level)
        self.counts[key] = self.counts.get(key, spec['start'] - 1) + 1
        # A new "1." starts its sub-list (a), (b) again.
        for other in [k for k in self.counts if k[0] == num_id and _int(k[1], 0) > _int(level, 0)]:
            del self.counts[other]
        if spec['fmt'] in ('bullet', 'none'):
            return '- ' if spec['fmt'] == 'bullet' else ''

        def fill(match):
            lvl = str(int(match.group(1)) - 1)
            part = self.levels.get((num_id, lvl), spec)
            return _number(max(self.counts.get((num_id, lvl), part['start']), 1), part['fmt'])
        return re.sub(r'%([1-9])', fill, spec['text']).strip() + ' '


def _latex(node) -> str:
    """A Word equation as LaTeX: fractions, powers, roots and brackets; anything else as its text."""
    def child(element, name):
        found = element.find(M + name)
        return _latex(found) if found is not None else ''

    out = ''
    for e in node:
        if not isinstance(e.tag, str):
            continue
        name = e.tag.replace(M, '')
        if name == 'f':
            out += rf'\frac{{{child(e, "num")}}}{{{child(e, "den")}}}'
        elif name == 'sSup':
            out += f'{child(e, "e")}^{{{child(e, "sup")}}}'
        elif name == 'sSub':
            out += f'{child(e, "e")}_{{{child(e, "sub")}}}'
        elif name == 'sSubSup':
            out += f'{child(e, "e")}_{{{child(e, "sub")}}}^{{{child(e, "sup")}}}'
        elif name == 'rad':
            degree = child(e, 'deg')
            out += rf'\sqrt[{degree}]{{{child(e, "e")}}}' if degree else rf'\sqrt{{{child(e, "e")}}}'
        elif name == 'd':
            out += '(' + ', '.join(_latex(x) for x in e.findall(M + 'e')) + ')'
        elif name == 't':
            out += (e.text or '').replace('×', r'\times ').replace('÷', r'\div ')
        elif not name.endswith('Pr'):
            out += _latex(e)
    return out


# Private-use characters round underlined words; a teacher cannot type them. Two others are maths in html_sanitize.
U_OPEN, U_CLOSE = '\ue002', '\ue003'
_LONG_GAP = re.compile(r'_{80,}|ـ{200,}')
GAP_LINE = 66   # underscores across a printed page when its size is not known
KASHIDA_LINE = 150  # the Urdu stretching letter is much narrower


def _underlined(run) -> bool:
    u = run.find(f'{W}rPr/{W}u')
    return u is not None and u.get(W + 'val') not in ('none', '0', 'false')


def _empty_shape(shape) -> bool:
    return (shape.find(f'.//{W}txbxContent') is None
            and shape.find(f'.//{V}imagedata') is None)


def _unseen(shape) -> bool:
    return shape.get('stroked') in ('f', 'false')


def _box_height(shape) -> int:
    """In points."""
    found = re.search(r'(?:^|;)height:([\d.]+)(pt|in)?', shape.get('style') or '')
    if found:
        return round(float(found.group(1)) * (72 if found.group(2) == 'in' else 1))
    for parent in shape.iterancestors():
        if str(parent.tag).endswith(('}inline', '}anchor')):
            extent = next((c for c in parent if str(c.tag).endswith('}extent')), None)
            return _int(extent.get('cy'), 0) // 12700 if extent is not None else 0
    return 0


def _exact(text: str, per_line: float = GAP_LINE) -> str:
    text = text.replace(U_CLOSE + U_OPEN, '')
    # Underlined spaces are a blank to write on; an underlined blank, a sign or a whole line is decoration.
    text = re.sub(f'{U_OPEN}([^{U_CLOSE}]*){U_CLOSE}', _underline, text)
    words = re.sub(r'\[[^\]]*\]|[\s_.:;\-\u0640]', '', text)
    if re.fullmatch(f'{U_OPEN}[^{U_CLOSE}]*{U_CLOSE}', words):
        text = text.replace(U_OPEN, '').replace(U_CLOSE, '')
    return _LONG_GAP.sub(lambda m: ' '.join(
        ['____'] * max(round(len(m[0]) / (per_line if m[0][0] == '_' else KASHIDA_LINE)), 1)), text)


def _underline(match) -> str:
    inner = match.group(1)
    if not inner.strip():
        return '____' if len(inner.replace('\t', '    ')) >= 4 else inner
    words = re.match(r'(\s*)([^_\u0640]*?[^\W_][^_\u0640]*?)(\s*(?:[_\u0640].*)?)$', inner, re.S)
    if not words or '[' in words.group(2) or '$' in words.group(2):
        return inner
    return f'{words.group(1)}{U_OPEN}{words.group(2)}{U_CLOSE}{words.group(3)}'


class _Reader:
    def __init__(self, archive: zipfile.ZipFile, exact: bool = False):
        self.archive = archive
        self.exact = exact
        self.names = set(archive.namelist())
        self.paper = WordPaper()
        self.rels = self._relationships()
        # (file, crop): a picture cropped in two ways is two pictures.
        self.picture_numbers: Dict[tuple, int] = {}
        self.page_width, self.text_size = 468.0, 22
        self.numbering = _Numbering(
            _parse(archive.read('word/numbering.xml')) if 'word/numbering.xml' in self.names else None,
            _parse(archive.read('word/styles.xml')) if 'word/styles.xml' in self.names else None)

    def _relationships(self) -> Dict[str, str]:
        name = 'word/_rels/document.xml.rels'
        if name not in self.names:
            return {}
        out = {}
        for rel in _parse(self.archive.read(name)).findall(REL + 'Relationship'):
            target = rel.get('Target') or ''
            if rel.get('TargetMode') != 'External' and target:
                out[rel.get('Id')] = posixpath.normpath(posixpath.join('/word', target)).lstrip('/')
        return out

    def read(self) -> WordPaper:
        body = _parse(self.archive.read('word/document.xml')).find(W + 'body')
        if body is not None:
            if self.exact:
                self.measure(body)
            self.blocks(body)
        return self.paper

    def measure(self, body) -> None:
        """The width to write on (points) and the usual letter size (half points): they say how many _ fill a line."""
        page, margin = (next(iter(body.iter(W + name)), None) for name in ('pgSz', 'pgMar'))
        if page is not None and margin is not None:
            width = _int(page.get(W + 'w'), 0) - _int(margin.get(W + 'left'), 0) - _int(margin.get(W + 'right'), 0)
            self.page_width = width / 20 if width > 2000 else self.page_width
        if 'word/styles.xml' in self.names:
            styles = _parse(self.archive.read('word/styles.xml'))
            size = styles.find(f'{W}docDefaults/{W}rPrDefault/{W}rPr/{W}sz')
            self.text_size = _int(size.get(W + 'val'), 20) if size is not None else 20

    def per_line(self, p) -> float:
        run = next((r for r in p.iter(W + 'r') if '____' in ''.join(t.text or '' for t in r.iter(W + 't'))), None)
        size = run.find(f'{W}rPr/{W}sz') if run is not None else None
        indent = p.find(f'{W}pPr/{W}ind')
        left = _int(indent.get(W + 'left'), 0) / 20 if indent is not None else 0
        points = (_int(size.get(W + 'val'), 22) if size is not None else self.text_size) / 2
        return max((self.page_width - left) / (points * 0.5), 30)

    # ---- blocks: paragraphs and tables

    def blocks(self, parent) -> None:
        for e in parent:
            if e.tag == W + 'p':
                self.paper.lines.extend(self.paragraph(e))
            elif e.tag == W + 'tbl':
                bidi = e.find(f'{W}tblPr/{W}bidiVisual')
                if bidi is not None and bidi.get(W + 'val') not in ('0', 'false', 'off'):
                    self.paper.bidi_tables.add(self.paper.tables)
                self.paper.tables += 1
                self.paper.lines.extend(['<table>'] + self.table(e) + ['</table>'])
            elif e.tag in (W + 'sdt', W + 'sdtContent', W + 'ins', W + 'customXml'):
                self.blocks(e)

    def cell(self, cell) -> str:
        """Everything in one table cell on one line; a table inside it becomes [a ; b]."""
        bits: List[str] = []

        def walk(parent):
            for e in parent:
                if e.tag == W + 'p':
                    bits.extend(self.paragraph(e))
                elif e.tag == W + 'tbl':
                    bits.append('[' + ' ; '.join(self.table(e)) + ']')
                elif e.tag in (W + 'sdt', W + 'sdtContent', W + 'ins'):
                    walk(e)
        walk(cell)
        return ' / '.join(bits)

    def table(self, table) -> List[str]:
        rows = []
        for row in table.iter(W + 'tr'):
            # iter() also finds the rows of inner tables; those are written inside their own cell.
            if next(row.iterancestors(W + 'tbl')) is not table:
                continue
            cells = [c for c in row.iter(W + 'tc') if next(c.iterancestors(W + 'tr')) is row]
            rows.append('| ' + ' | '.join(self.cell(c) for c in cells) + ' |')
        return rows

    def paragraph(self, p) -> List[str]:
        boxes: List[str] = []
        text = self.inline(p, boxes)
        if self.exact:
            text = _exact(text, self.per_line(p))
        # Long runs of spaces, tabs and underscores are how Word papers draw gaps: one is enough to show it.
        text = re.sub(r'[  ]{3,}', '   ', text)
        text = re.sub(r'_{4,}|ـ{6,}|(?:\.\s?){6,}|…{2,}', '____', text)
        text = re.sub(r'\t+', '\t', text)
        lines = [line.strip() for line in text.split('\n') if line.strip()]
        if lines:
            lines[0] = self.numbering.prefix(p) + lines[0]
        return lines + boxes

    # ---- what is inside a paragraph

    def inline(self, node, boxes: List[str]) -> str:
        out = ''
        for e in node:
            tag = e.tag
            if not isinstance(tag, str):
                continue
            if tag == W + 't':
                out += e.text or ''
            elif tag == W + 'tab':
                out += '\t'
            elif tag in (W + 'br', W + 'cr'):
                out += '\n' if e.get(W + 'type') != 'page' else ''
            elif tag == W + 'noBreakHyphen':
                out += '-'
            elif tag == W + 'sym':
                out += '[symbol]'
            elif tag == M + 'oMath':
                latex = _latex(e).strip()
                out += f'${latex}$' if latex else ''
            elif tag == A + 'blip':
                out += self.picture(e.get(R + 'embed'), e)
            elif tag == V + 'imagedata':
                out += self.picture(e.get(R + 'id'))
            elif tag == A + 'prstGeom':
                shape = e.get('prst') or ''
                drawn = next((a for a in e.iterancestors() if str(a.tag).endswith('}wsp')), None)
                if self.exact and shape in ('rect', 'roundRect') and drawn is not None and drawn.find(f'.//{W}txbxContent') is None:
                    unseen = e.getparent().find(f'{A}ln/{A}noFill') is not None
                    out += '[cover]' if unseen else f'[abox {_box_height(e)}]'
                    continue
                # A picture has a "rect" outline of its own; only drawn shapes are worth naming.
                if not any(str(a.tag).endswith('}pic') for a in e.iterancestors()):
                    out += '[line]' if 'onnector' in shape or shape == 'line' else f'[shape {shape}]'
            elif tag == W + 'txbxContent':
                inner = [line for q in e.iter(W + 'p') if next(q.iterancestors(W + 'txbxContent')) is e
                         for line in self.paragraph(q)]
                if inner:
                    boxes.append('[box: ' + ' / '.join(inner) + ']')
            elif tag == W + 'r' and e.find(f'{W}rPr/{W}vanish') is not None:
                continue
            elif self.exact and tag == W + 'r' and _underlined(e):
                out += U_OPEN + self.inline(e, boxes) + U_CLOSE
            elif self.exact and tag in (V + 'rect', V + 'roundrect') and _empty_shape(e):
                # A white box with no edge hides part of what is under it.
                out += f'[abox {_box_height(e)}]' if not _unseen(e) else '[cover]' if e.get('filled') not in ('f', 'false') else ''
            elif self.exact and tag in (V + 'oval', V + 'shape', V + 'polyline') and _empty_shape(e) and not _unseen(e):
                # A plain straight line is a border; an arrow is part of the question.
                plain = re.search(r'_t32$', e.get('type') or '') and not any(
                    s.get('endarrow') or s.get('startarrow') for s in e.iter(V + 'stroke'))
                out += '' if plain else '[shape drawn]'
            # Fallback repeats the drawing for old versions of Word; deleted and moved-away text is not on the page.
            elif tag in (MC + 'Fallback', W + 'del', W + 'moveFrom', W + 'pPr', W + 'rPr', W + 'instrText'):
                continue
            else:
                out += self.inline(e, boxes)
        return out

    @staticmethod
    def _is_large(blip) -> bool:
        for parent in blip.iterancestors():
            if str(parent.tag).endswith(('}inline', '}anchor')):
                extent = next((c for c in parent if str(c.tag).endswith('}extent')), None)
                return (extent is not None and _int(extent.get('cx'), 0) >= LARGE_WIDTH
                        and _int(extent.get('cy'), 0) >= LARGE_HEIGHT)
        return False

    @staticmethod
    def _crop_of(blip) -> Optional[tuple]:
        """What Word's crop tool hides, as (left, top, right, bottom) shares of the picture, or None. The file keeps the
        whole picture: many teachers paste a screenshot and crop it to one drawing (2026-12-08)."""
        rect = blip.getparent().find(A + 'srcRect') if blip is not None and blip.getparent() is not None else None
        if rect is None:
            return None
        # Thousandths of a percent; below zero is a margin added round the picture.
        edges = tuple(max(_int(rect.get(side), 0), 0) / 100_000 for side in 'ltrb')
        left, top, right, bottom = edges
        return edges if any(edges) and left + right < 0.99 and top + bottom < 0.99 else None

    def picture(self, rel_id: Optional[str], blip=None) -> str:
        path = self.rels.get(rel_id or '')
        if not path or path not in self.names:
            return '[picture]'
        crop = self._crop_of(blip)
        key = (path, crop)
        if key not in self.picture_numbers:
            number = len(self.picture_numbers) + 1
            self.picture_numbers[key] = number
            data = self.archive.read(path)
            self.paper.pictures[number] = cut_picture(data, crop) or data if crop else data
        number = self.picture_numbers[key]
        if blip is not None and self._is_large(blip):
            self.paper.large.add(number)
        if blip is not None and any(str(a.tag).endswith('}anchor') and any(str(c.tag).endswith('}wrapNone') for c in a)
                                    for a in blip.iterancestors()):
            self.paper.floating.add(number)
        return f'[pic {number}]'


def read_docx(data: bytes, exact: bool = False) -> WordPaper:
    """Raises DocxError with a message for the teacher. ``exact`` is for reading by rules: it also marks underlined words
    (U_OPEN, U_CLOSE) and empty boxes ([abox <height in points>]), and gives a long gap one ____ for each line it fills."""
    if len(data) > MAX_FILE_BYTES:
        raise DocxError(MSG_TOO_BIG)
    try:
        archive = zipfile.ZipFile(io.BytesIO(data))
        entries = archive.infolist()
    except (zipfile.BadZipFile, ValueError, OSError):
        raise DocxError(MSG_NOT_DOCX)
    if 'word/document.xml' not in archive.namelist():
        raise DocxError(MSG_NOT_DOCX)
    if len(entries) > MAX_ENTRIES or sum(e.file_size for e in entries) > MAX_UNPACKED_BYTES:
        raise DocxError(MSG_TOO_BIG)
    try:
        paper = _Reader(archive, exact).read()
    except (etree.XMLSyntaxError, zipfile.BadZipFile, KeyError, RuntimeError, OSError, ValueError):
        raise DocxError(MSG_UNREADABLE)
    if len(re.sub(r'\[[^\]]*\]|</?table>|[\s|_/]', '', paper.text)) < 20:
        raise DocxError(MSG_EMPTY)
    if len(paper.text) > MAX_TEXT:
        raise DocxError(MSG_TOO_LONG)
    return paper


def cut_picture(data: bytes, edges: tuple) -> Optional[bytes]:
    """The picture without ``edges`` (left, top, right, bottom shares) as a PNG, or None when it cannot be cut."""
    from PIL import Image
    try:
        image = Image.open(io.BytesIO(data))
        if image.format in ('WMF', 'EMF') or image.width * image.height > MAX_PIXELS:
            return None
        left, top, right, bottom = edges
        box = (round(image.width * left), round(image.height * top),
               round(image.width * (1 - right)), round(image.height * (1 - bottom)))
        if box[2] - box[0] < 2 or box[3] - box[1] < 2:
            return None
        buffer = io.BytesIO()
        image.convert('RGBA').crop(box).save(buffer, format='PNG')
        return buffer.getvalue()
    except Exception:
        # Any broken or unknown picture: the caller falls back to the whole one.
        return None


def picture_jpeg(data: bytes, max_side: int) -> Optional[bytes]:
    """A Word picture as a small JPEG on white, or None when it cannot be drawn (WMF/EMF clip art)."""
    from PIL import Image
    try:
        image = Image.open(io.BytesIO(data))
        if image.format in ('WMF', 'EMF') or image.width * image.height > MAX_PIXELS:
            return None
        image = image.convert('RGBA')
        image.thumbnail((max_side, max_side))
        page = Image.new('RGB', image.size, 'white')
        page.paste(image, mask=image.getchannel('A'))
        buffer = io.BytesIO()
        page.save(buffer, format='JPEG', quality=85)
        return buffer.getvalue()
    except Exception:
        # Any broken or unknown picture: the question is kept, the teacher picks another picture.
        return None


# ---------------------------------------------------------------- the marks printed in the file

_DIGITS = str.maketrans('۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩', '01234567890123456789')
_QUESTION = re.compile(
    r'^\W*(?:Q(?:uestion)?\s*\.?\s*(?:no\s*\.?)?\s*|سوال\s*(?:نمبر)?\s*)[:.#\-]?\s*(\d{1,2}(?:\s*\([a-z]\)|[a-z]\b)?)', re.I)
_NUM = r'\d{1,3}(?:\.\d{1,2})?'
_TIMES = re.compile(rf'[(\[]\s*({_NUM})\s*[x×*]\s*({_NUM})\s*[)\]]\s*$', re.I)
# At the end of the line: (5x2=10), (5), [5 marks], 5 marks, marks: 5, /10
_MARKS = [
    re.compile(rf'=\s*({_NUM})\s*(?:marks?)?\s*[)\]]\s*$', re.I),
    re.compile(rf'[(\[]\s*/?\s*({_NUM})\s*(?:marks?|نمبر)?\s*[)\]]\s*[.۔]?\s*$', re.I),
    re.compile(rf'({_NUM})\s*marks?\s*[)\]]?\s*$', re.I),
    re.compile(rf'(?:marks?|نمبر)\s*[:=]?\s*({_NUM})\s*[)\]]?\s*$', re.I),
    re.compile(rf'\s/\s*({_NUM})\s*$'),
]


def printed_marks(line: str) -> Optional[float]:
    text = line.translate(_DIGITS).strip().strip('|').strip()
    times = _TIMES.search(text)
    if times:
        return float(times.group(1)) * float(times.group(2))
    for pattern in _MARKS:
        found = pattern.search(text)
        if found:
            return float(found.group(1))
    return None


def printed_questions(lines: List[str]) -> List[Dict[str, Any]]:
    """Every line that starts a question: its printed number, its words and its marks (None when not printed)."""
    out = []
    for line in lines:
        plain = line.translate(_DIGITS).strip().strip('|').strip()
        found = _QUESTION.match(plain)
        if found:
            out.append({'label': re.sub(r'\s+', '', found.group(1)).lower(), 'marks': printed_marks(plain[found.end():]),
                        'text': plain[found.end():].strip(' :.-۔')})
    return out

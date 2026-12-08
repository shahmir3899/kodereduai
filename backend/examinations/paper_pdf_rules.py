"""An English PDF with real text -> blocks with no AI (docs/PAPER_UPLOAD_NEXT_PLAN.md, step 2).

The PDF is turned into the lines and tables the Word reader gives, and the Word rules do the rest, so a paper comes out the
same whichever file it was. A PDF has no paragraphs, tables or blanks, only letters and strokes at places on a page: most of
this file works out which is which. Pictures are cut from the page pictures ``read_pdf`` makes, so they show what is printed.
"""
import io
import logging
import re
from typing import Any, Dict, List, Optional, Tuple

from .paper_docx_reader import _DIGITS, _QUESTION, U_CLOSE, U_OPEN, DocxError, WordPaper, cut_picture, printed_marks
from .paper_docx_rules import _HEADER, _MARKER, _MATHS, _SECTION, _TOTAL, _TRUE_FALSE, scan_rules
from .paper_pdf_reader import _ARABIC, _LATIN, page_facts, read_pdf
from .paper_scan_blocks import ScanError
from .paper_scan_docx import MSG_FAILED

logger = logging.getLogger(__name__)

NOTE_FREE = 'Read from a PDF without AI: compare the wording, blanks and pictures with your file.'
MAX_STROKES = 4000  # more on one page is a drawing, and finding tables in it would take minutes
LARGE_WIDTH, LARGE_HEIGHT = 283, 113  # points: 100 x 40 mm, as for a Word picture
GAP = 14  # points between two words that are in separate columns

_FOOTER = re.compile(r'\bpage\s+\d+\s*(?:of|/)\s*\d+|^\d{1,2}$', re.I)
_OFFICE = re.compile(r"^\W*(?:teacher.{0,3}s?\b|for office use|(?:question|total|obtained)\W*$)", re.I)
_PART = re.compile(r'^(\W*(?:part|section)\W{0,4}[a-e1-5ivx]{1,3}\W*?)\s+((?:total\s*)?marks\s*:?\s*\d+)\s*$', re.I)
_PART_TOTAL = re.compile(r'^\W*(?:part|section)\b.*\s{3}total\s*marks', re.I)
_JUNK = re.compile('[-�]|\\(cid:\\d+\\)')

Box = Tuple[float, float, float, float]


# ---------------------------------------------------------------- can it be read without AI

def is_free(data: bytes) -> bool:
    """True when every page is English text. Urdu letters are broken apart inside a PDF, and a scan has none: for those, and
    for a paper in both languages, the AI reads the whole file."""
    seen = False
    for text, picture in page_facts(data):
        letters, arabic = len(_LATIN.findall(text)), len(_ARABIC.findall(text))
        if arabic > 3 or len(_JUNK.findall(text)) * 20 > letters + 20:
            return False
        if letters < 40 and picture > 0.3:
            return False  # a scanned page, or one whose questions are a picture
        seen = seen or letters >= 40
    return seen


# ---------------------------------------------------------------- one page

def _inside(x: float, y: float, box: Box, slack: float = 1) -> bool:
    return box[0] - slack <= x <= box[2] + slack and box[1] - slack <= y <= box[3] + slack


def _mid(w: Dict[str, Any]) -> Tuple[float, float]:
    return (w['x0'] + w['x1']) / 2, (w['top'] + w['bottom']) / 2


def _strokes(page) -> List[Tuple[float, float, float]]:
    """(left, right, height on the page) of each level stroke; the pieces of a dotted one are joined."""
    flat = sorted(((s['x0'], s['x1'], (s['top'] + s['bottom']) / 2) for s in [*page.rects, *page.lines]
                   if abs(s['bottom'] - s['top']) < 2.5), key=lambda s: (round(s[2]), s[0]))
    out: List[Tuple[float, float, float]] = []
    for s in flat:
        if out and abs(out[-1][2] - s[2]) < 1.5 and s[0] - out[-1][1] < 4:
            out[-1] = (out[-1][0], max(out[-1][1], s[1]), out[-1][2])
        else:
            out.append(s)
    return out


def _join(words: List[Dict[str, Any]]) -> str:
    """The words of one line, left to right: a wide gap stays wide, and none where one word changes size (2nd, SMALL CAPS)."""
    out = ''
    for i, w in enumerate(words):
        gap = w['x0'] - words[i - 1]['x1'] if i else 0
        out += ('' if not i or gap < w.get('size', 10) * 0.12 else '   ' if gap > GAP else ' ') + w['text']
    return out.strip()


def _fractions(words: List[Dict[str, Any]], strokes) -> Tuple[List[Dict[str, Any]], bool]:
    """A short stroke with a number above and one below is a fraction."""
    found = False
    for x0, x1, y in strokes:
        if not 3 < x1 - x0 < 24:
            continue
        near = [w for w in words if w['text'].isdigit() and x0 - 3 < _mid(w)[0] < x1 + 3]
        over = [w for w in near if 0 < y - _mid(w)[1] < 14]
        under = [w for w in near if 0 < _mid(w)[1] - y < 14]
        if len(over) == len(under) == 1:
            words = [w for w in words if w is not over[0] and w is not under[0]]
            words.append({**over[0], 'x0': x0, 'x1': x1, 'top': y - 5, 'bottom': y + 5,
                          'text': rf'$\frac{{{over[0]["text"]}}}{{{under[0]["text"]}}}$'})
            found = True
    return words, found


def _by_line(words: List[Dict[str, Any]]) -> List[List[Dict[str, Any]]]:
    rows: List[List[Dict[str, Any]]] = []
    for w in sorted(words, key=lambda w: _mid(w)[1]):
        tall = max(w['bottom'] - w['top'], 6)
        if rows and _mid(w)[1] - sum(_mid(x)[1] for x in rows[-1]) / len(rows[-1]) < tall * 0.5:
            rows[-1].append(w)
        else:
            rows.append([w])
    return [sorted(r, key=lambda w: w['x0']) for r in rows]


def _cell_text(words: List[Dict[str, Any]], box: Box) -> str:
    out = ''
    last: Optional[Dict[str, Any]] = None
    for line in _by_line([w for w in words if _inside(*_mid(w), box)]):
        text = _join(line).replace('|', '/')
        # A line that stops short was ended by the teacher; a full one only ran out of room.
        short = last is not None and last['x1'] - box[0] < (box[2] - box[0]) * 0.65
        out += (' / ' if short else ' ' if last else '') + text
        last = line[-1]
    return out


def _drawings(page) -> List[Box]:
    """Pictures, and groups of curved strokes that are a drawing. Not a page's background."""
    out = [(i['x0'], i['top'], i['x1'], i['bottom']) for i in page.images if i['x1'] - i['x0'] > 15 and i['bottom'] - i['top'] > 15]
    groups: List[List[Any]] = []
    for c in page.curves if len(page.curves) <= 500 else []:
        box = [c['x0'], c['top'], c['x1'], c['bottom'], 1]
        for g in [g for g in groups if g[0] - 5 < box[2] and box[0] < g[2] + 5 and g[1] - 5 < box[3] and box[1] < g[3] + 5]:
            groups.remove(g)
            box = [min(g[0], box[0]), min(g[1], box[1]), max(g[2], box[2]), max(g[3], box[3]), g[4] + box[4]]
        groups.append(box)
    # A round-cornered box is one or two curves.
    out += [tuple(g[:4]) for g in groups if g[4] > 2 and g[2] - g[0] > 30 and g[3] - g[1] > 30]
    clipped = [(max(b[0], 0), max(b[1], 0), min(b[2], page.width), min(b[3], page.height)) for b in out]
    return [b for b in clipped if b[2] - b[0] > 10 and b[3] - b[1] > 10
            and (b[2] - b[0]) * (b[3] - b[1]) < page.width * page.height * 0.85]


def _office_box(rows: List[List[str]]) -> bool:
    """The box where the school adds up the marks: "1 | 2 | 3 ... Total", or one with "Obtained" in it."""
    top = [c for c in rows[0] if c.isdigit()]
    return (any(r and (r[0].lower() == 'obtained' or re.search('office use', r[0], re.I)) for r in rows)
            or top[:5] == ['1', '2', '3', '4', '5'] and rows[0][-1].lower() == 'total')


class _Page:
    """``rows``: what is printed, top to bottom: {'text', 'x0', 'x1', 'top', 'bottom', 'first'} or {'table', 'top', 'bottom'}."""

    def __init__(self, page, paper: WordPaper, jpeg: Optional[bytes]):
        self.page, self.paper, self.jpeg = page, paper, jpeg
        self.width, self.height = float(page.width), float(page.height)
        self.rows: List[Dict[str, Any]] = []
        if len(page.rects) + len(page.lines) + len(page.curves) > MAX_STROKES:
            raise ScanError(MSG_FAILED)
        words = page.extract_words(x_tolerance_ratio=0.15, extra_attrs=['size'])
        words = [dict(w, text=_JUNK.sub('', w['text'])) for w in words if w.get('upright', True)]
        strokes = _strokes(page)
        words, fractions = _fractions([w for w in words if w['text']], strokes)
        self.maths = fractions or any('math' in str(c.get('fontname', '')).lower() for c in page.chars)
        starts = [line for line in _by_line(words) if _is_question(_join(line))]
        tables, boxes = self.tables([_mid(line[0]) for line in starts])
        drawings = _drawings(page)
        for box, cells in tables:
            rows = [[self.cell(c, words, drawings) for c in row] for row in cells]
            drawings = [d for d in drawings if not _inside((d[0] + d[2]) / 2, (d[1] + d[3]) / 2, box)]
            if not _office_box(rows):
                self.rows.append({'table': rows, 'box': box, 'top': box[1], 'bottom': box[3]})
        self.side_by_side()
        # Only the cells: words between the cells of an odd table must not be lost.
        areas = [c for _, cells in tables for row in cells for c in row if c]
        loose = [w for w in words if not any(_inside(*_mid(w), box) for box in areas)]
        strokes = [s for s in strokes if s[1] - s[0] > 18
                   and not any(_inside((s[0] + s[1]) / 2, s[2], b, 2) for b in areas)
                   and not any(_inside((s[0] + s[1]) / 2, s[2], b, 2) and min(abs(s[2] - b[1]), abs(s[2] - b[3])) < 3 for b in boxes)]
        lines = _by_line(loose)
        self.pictures(lines, drawings)
        self.blanks(lines, strokes)
        self.boxes(lines, boxes, words, drawings)
        for line in lines:
            line.sort(key=lambda w: w['x0'])
            self.rows.append({
                'text': _join(line).replace(U_CLOSE + ' ' + U_OPEN, ' '), 'x0': line[0]['x0'], 'x1': line[-1]['x1'],
                'top': min(w['top'] for w in line), 'bottom': max(w['bottom'] for w in line),
                'first': line[0]['x1'] - line[0]['x0'], 'boxed': any(w.get('boxed') for w in line)})
        self.rows.sort(key=lambda r: r['top'])

    def tables(self, questions):
        """([(box, rows of cells)], [single boxes])."""
        out, boxes = [], []
        for table in self.page.find_tables():
            # The thin cells between a double border's two lines are not cells.
            rows = [[c for c in row.cells if c is None or c[2] - c[0] > 6] for row in table.rows
                    if any(c and c[3] - c[1] > 6 for c in row.cells)]
            rows = [r for r in rows if any(r)]
            width = max((len(r) for r in rows), default=0)
            if not width:
                continue
            if width == 1 and len(rows) == 1:
                boxes.append(rows[0][0])
                continue
            # A row with a question's title in it only looks like a row: its words are lines.
            run: List[Any] = []
            for row in [*rows, None]:
                if row and not any(c and _inside(*at, c) for c in row for at in questions):
                    run.append(row)
                    continue
                cells = [c for r in run for c in r if c]
                if len(cells) > 1:
                    out.append(((min(c[0] for c in cells), min(c[1] for c in cells), max(c[2] for c in cells), max(c[3] for c in cells)), run))
                run = []
        # pdfplumber leaves out a table of one cell.
        for r in self.page.rects:
            box = (r['x0'], r['top'], r['x1'], r['bottom'])
            if r.get('stroke') and box[2] - box[0] > 8 and box[3] - box[1] > 8 and not any(
                    _inside((box[0] + box[2]) / 2, (box[1] + box[3]) / 2, other, 2) for other in [*boxes, *(t for t, _ in out)]):
                boxes.append(box)
        return out, boxes

    def side_by_side(self) -> None:
        """Tables beside each other with the same rows are one table (the two sides of a match)."""
        tables = sorted((r for r in self.rows if len(r['table']) > 1), key=lambda r: r['box'][0])
        gone: List[int] = []
        for n, a in enumerate(tables):
            for b in tables[n + 1:]:
                if id(a) in gone or id(b) in gone or len(a['table']) != len(b['table']) or b['box'][0] < a['box'][2] - 2:
                    continue
                if abs(a['top'] - b['top']) < 20 and abs(a['bottom'] - b['bottom']) < 20:
                    a['table'] = [x + y for x, y in zip(a['table'], b['table'])]
                    a['box'] = (a['box'][0], a['box'][1], b['box'][2], b['box'][3])
                    gone.append(id(b))
        self.rows = [r for r in self.rows if id(r) not in gone]

    def picture(self, box: Box) -> str:
        cut = cut_picture(self.jpeg, (box[0] / self.width, box[1] / self.height, 1 - box[2] / self.width, 1 - box[3] / self.height)) \
            if self.jpeg else None
        if not cut:
            return '[picture]'
        number = len(self.paper.pictures) + 1
        self.paper.pictures[number] = cut
        if box[2] - box[0] >= LARGE_WIDTH and box[3] - box[1] >= LARGE_HEIGHT:
            self.paper.large.add(number)
        return f'[pic {number}]'

    def cell(self, box: Optional[Box], words, drawings) -> str:
        if box is None:
            return ''  # part of a joined cell
        pictures = [self.picture(d) for d in drawings if _inside((d[0] + d[2]) / 2, (d[1] + d[3]) / 2, box)]
        return ' / '.join(filter(None, [' '.join(pictures), _cell_text(words, box)]))

    def pictures(self, lines, drawings) -> None:
        for box in sorted(drawings, key=lambda b: (b[1], b[0])):
            middle, tall = (box[1] + box[3]) / 2, box[3] - box[1]
            word = {'x0': box[0], 'x1': box[2], 'top': box[1], 'bottom': box[3], 'text': self.picture(box), 'drawn': True}
            # A small picture sits in a line of words; pictures side by side are one line.
            near = [line for line in lines if abs(middle - _mid(line[0])[1]) < tall * 0.5
                    and (tall < 60 or line[0].get('drawn'))]
            if near:
                min(near, key=lambda line: abs(middle - _mid(line[0])[1])).append(word)
            else:
                lines.append([word])

    @staticmethod
    def blanks(lines, strokes) -> None:
        """A stroke under words underlines them; any other is a blank, in its line or a line to write on."""
        for x0, x1, y in strokes:
            line = next((ln for ln in lines if any(not w.get('drawn') and w['top'] < y < w['bottom'] + 5 for w in ln)), None)
            over = [w for w in line or [] if w['x0'] < x1 - 1 and w['x1'] > x0 + 1 and not w.get('drawn') and not w.get('blank')]
            covered = sum(min(w['x1'], x1) - max(w['x0'], x0) for w in over)
            if over and covered > (x1 - x0) * 0.5:
                for w in over:
                    if min(w['x1'], x1) - max(w['x0'], x0) > (w['x1'] - w['x0']) * 0.8 and U_OPEN not in w['text']:
                        w['text'] = f'{U_OPEN}{w["text"]}{U_CLOSE}'
                continue
            start = max([x0, *(w['x1'] for w in over if w['x0'] <= x0 + 1)])
            blank = {'x0': start, 'x1': x1, 'top': y - 8, 'bottom': y, 'text': '____', 'blank': True}
            if line is not None:
                line.append(blank)
            else:
                lines.append([blank])

    def boxes(self, lines, boxes, words, drawings) -> None:
        for box in boxes:
            inner = [w for w in words if _inside(*_mid(w), box)]
            tall, wide = box[3] - box[1], box[2] - box[0]
            if inner:
                # One box round a list of words; a row of boxes is a row of choices, which the gaps show already.
                line = next((ln for ln in lines if any(w is inner[0] for w in ln)), None)
                if line and len(line) == len(inner) and tall < 60 and wide < 420:
                    inner[0]['boxed'] = True
                continue
            if tall < 8 or wide < 8 or tall > self.height * 0.5 or any(
                    _inside((d[0] + d[2]) / 2, (d[1] + d[3]) / 2, box) for d in drawings):
                continue
            line = next((ln for ln in lines if any(w['top'] - 4 < (box[1] + box[3]) / 2 < w['bottom'] + 4 for w in ln)), None)
            word = {'x0': box[0], 'x1': box[2], 'top': box[1], 'bottom': box[3], 'text': f'[abox {round(tall)}]'}
            if line and tall < 60:
                line.append(word)
            else:
                lines.append([word])


# ---------------------------------------------------------------- the whole file as the Word reader would give it

def _is_question(text: str) -> bool:
    # "Question 1 2 3 4" is the top of the office's marks box.
    return bool(_QUESTION.match(text.translate(_DIGITS))) and not re.match(r'question\s+1\s+2\s+3', text, re.I)


def _footers(pages: List[_Page]) -> set:
    """Lines printed at the same end of several pages, whatever number is in them."""
    count: Dict[str, int] = {}
    for p in pages:
        for text in {re.sub(r'\d+', '#', r['text']) for r in p.rows if 'text' in r and (
                r['bottom'] < p.height * 0.07 or r['top'] > p.height * 0.93)}:
            count[text] = count.get(text, 0) + 1
    return {text for text, n in count.items() if n > 1 and '____' not in text and not _is_question(text.replace('#', '1'))}


def _goes_on(last: Dict[str, Any], row: Dict[str, Any], right: float) -> bool:
    """The row is the rest of a sentence that ran out of room."""
    before, text = last['text'], row['text']
    # The end of a question's title can carry its marks.
    words = re.sub(r'\s{3,}[(\[][^()\[\]]*[)\]]$', '', text) if _is_question(before) else text
    if ('   ' in before or '   ' in words or row['top'] - last['bottom'] > (row['bottom'] - row['top']) * 0.9 or _is_question(text)
            or _MARKER.match(text) or _SECTION.match(text) or re.match(r'\W*(?:____|\[)', text)
            or re.search(r'\[\w+[^\]]*\]$|^\[', before) or _HEADER.search(before) or _SECTION.match(before)):
        return False
    if _is_question(before) and printed_marks(before) is not None:
        return False
    full = last['x1'] + row['first'] + 4 > right
    return full or (last['x1'] > right * 0.6 and text[:1].islower() and not re.search(r'[.?!:]$', before))


def _wrapped_title(last: Dict[str, Any], row: Dict[str, Any]) -> bool:
    """The marks at the right edge of a question's first line, with the rest of its words below."""
    return (_is_question(last['text']) and bool(re.search(r'[)\]]$', last['text'])) and printed_marks(last['text']) is not None
            and row['text'][:1].islower() and not _MARKER.match(row['text']) and '   ' not in row['text']
            and row['top'] - last['bottom'] < (row['bottom'] - row['top']) * 0.9)


def _is_rule(rows: List[Dict[str, Any]], n: int) -> bool:
    """A stroke that only divides the page: under a question's title, or round the name of a section."""
    if rows[n]['text'] != '____':
        return False
    before = rows[n - 1].get('text', '') if n else ''
    after = rows[n + 1] if n + 1 < len(rows) else {}
    if any(p.search(before) for p in (_SECTION, _PART_TOTAL)):
        return True
    if any(p.search(after.get('text', '')) for p in (_SECTION, _PART_TOTAL)):
        return rows[n]['page'] is after['page'] and after['top'] - rows[n]['bottom'] < 20
    return _is_question(before) and bool(after) and after.get('text') != '____' and not _is_question(after.get('text', ''))


def read_pdf_lines(data: bytes) -> WordPaper:
    """Raises DocxError or ScanError with a message for the teacher."""
    import pdfplumber

    pictures = read_pdf(data).pages
    paper = WordPaper()
    logging.getLogger('pdfminer').setLevel(logging.ERROR)  # it warns about every odd font
    pages: List[_Page] = []
    try:
        with pdfplumber.open(io.BytesIO(data)) as document:
            for n, page in enumerate(document.pages, start=1):
                pages.append(_Page(page, paper, pictures.get(n)))
                page.close()
    except ScanError:
        raise
    except Exception:
        # pdfminer raises many kinds of error for a file that breaks the rules; PDFium has already opened it.
        logger.exception('PDF paper: its text could not be placed')
        raise ScanError(MSG_FAILED)
    _write(pages, paper)
    return paper


def _write(pages: List[_Page], paper: WordPaper) -> None:
    footers = _footers(pages)
    right = max((r['x1'] for p in pages for r in p.rows if 'text' in r), default=0)
    rows: List[Dict[str, Any]] = []
    truth = asked = False
    for p in pages:
        fresh = True  # nothing kept from this page yet
        for row in p.rows:
            last = rows[-1] if rows else {}
            if 'table' in row and not asked:
                total = next((c for r in row['table'] for c in r if _TOTAL.search(c)), '')
                if total:
                    rows.append({'text': total, 'page': p, 'top': row['top'], 'bottom': row['bottom'], 'x0': 0, 'x1': 0})
                    continue
            if 'table' in row:
                if fresh and 'table' in last and len(last['table'][0]) == len(row['table'][0]):
                    last['table'] += row['table']  # it went on over the page
                else:
                    rows.append({**row, 'page': p})
                fresh = False
                continue
            text = row['text']
            low = row['top'] > p.height * 0.9 or row['bottom'] < p.height * 0.07
            if not text or low and (_FOOTER.search(text) or re.sub(r'\d+', '#', text) in footers) or not asked and _OFFICE.match(text):
                continue
            fresh = False
            if _is_question(text):
                asked = True
                if text.startswith(U_OPEN):  # the whole title is underlined, for looks
                    text = text.replace(U_OPEN, '').replace(U_CLOSE, '')
                total = re.search(r'\s{3}(?=total\s*marks)', text, re.I)
                if total:  # the paper's own total, printed beside the first question
                    rows.append({**row, 'text': text[total.end():], 'page': p})
                    text = text[:total.start()]
                    last = rows[-1]
                # Some schools print the marks as a bare number at the edge of the page.
                bare = re.search(r'\s{3}(\d{1,2})$', text)
                if bare and row['x1'] > p.width * 0.75:
                    text = f'{text[:bare.start()]}   ({bare.group(1)})'
                truth = bool(_TRUE_FALSE.search(text))
            elif truth:
                text = re.sub(r'\s*\[abox \d+\]$', '   (   )', text)
            part = _PART.match(text)
            if part:
                total = part.group(2).lower().startswith('total')
                text = part.group(1).strip() + (f'   {part.group(2)}' if total else '')
            if row['boxed']:
                text = '[box: ' + re.sub(r'\s*,\s*', '   ', text).strip() + ']'
            row = {**row, 'text': text, 'page': p}
            follows = 'text' in last and last['page'] is p
            if follows and not row['boxed'] and _goes_on(last, row, right):
                last.update(text=(last['text'] + text) if last['text'].endswith('-') else f'{last["text"]} {text}',
                            x1=row['x1'], bottom=row['bottom'])
            elif follows and _wrapped_title(last, row):
                found = re.search(r'\s*[(\[][^()\[\]]*\d[^()\[\]]*[)\]]$', last['text'])
                at = found.start() if found else len(last['text'])
                last.update(text=f'{last["text"][:at]} {text}   {last["text"][at:].strip()}', bottom=row['bottom'])
            else:
                rows.append(row)
    started = False
    for n, row in enumerate(rows):
        started = started or _is_question(row.get('text', ''))
        if 'text' in row and not started:
            row['text'] = row['text'].replace(U_OPEN, '').replace(U_CLOSE, '')  # an underlined heading
        if 'table' in row:
            paper.tables += 1
            paper.lines += ['<table>', *('| ' + ' | '.join(r) + ' |' for r in row['table']), '</table>']
        elif _PART_TOTAL.search(row['text']):
            paper.lines += re.split(r'\s{3,}', row['text'])[::-1]
        elif not _is_rule(rows, n):
            paper.lines.append(row['text'] + (_MATHS if row['page'].maths and re.search(r'\d', row['text']) else ''))


def scan_pdf_rules(data: bytes, context: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """PDF bytes -> the same result as ``scan_pdf``, with no AI call. Raises ScanError."""
    try:
        paper = read_pdf_lines(data)
    except DocxError as exc:
        raise ScanError(str(exc))
    result = scan_rules(paper, context, 'pdf')
    result['notes'].insert(0, NOTE_FREE)
    return result

"""A Word paper -> blocks with no AI (docs/WORD_PAPER_WITHOUT_AI_PLAN.md).

The rules write the same question structure the AI does, so everything after (cleaning, marks check, review, saving) is
shared with ``paper_scan_docx``. A layout they do not know is kept as its text, tables and pictures, never guessed at, and
``restore_lost`` puts back anything on the paper that did not make it into a question.
"""
import html
import io
import re
from collections import Counter
from typing import Any, Dict, List, Optional, Tuple

from .paper_blocks.parts_html import MM_PER_UNIT
from .paper_docx_reader import (
    _DIGITS, _MARKS, _QUESTION, _TIMES, MAX_PIXELS, U_CLOSE, U_OPEN, DocxError, printed_marks, printed_questions, read_docx,
)
from .paper_scan_blocks import ARABIC_SCRIPT, ScanError, clean_result, text_direction
from .paper_scan_docx import MSG_NO_QUESTIONS, _DICTATION, _ORAL, _unwritten, _WordPictures, check_marks, fill_notes, oral_questions
from .paper_scan_parts import SHAPE_PARTS

MAX_LINES, MAX_ROWS, MAX_COLS = 30, 30, 12
FLAG_CHECK = 'Check this question: its layout was not recognised, so it is kept as printed.'
FLAG_LOST = 'Check this question: something on the paper could not be placed and is at its end.'
FLAG_DRAWN = 'Check this question: a shape or symbol drawn in Word could not be read.'
FLAG_COVER = 'Check this question: in Word something is laid over a picture. What it hides may show here.'
FLAG_MATHS = 'Check this question: sums and fractions are not always read correctly from a PDF.'
FLAG_PICTURES = 'No question number was found here; the questions may be pictures. "Read with AI" can read those.'

_GAP = re.compile(r'_{3,}|-{4,}|۔{4,}|\.{5,}|…{2,}')
_GAPS_ONLY = re.compile(r'(?:____\s*)+[.۔]?')
_PIC = re.compile(r'\[pic (\d+)\]')
_DRAWN = re.compile(r'\[(?:line|shape [^\]]*|symbol|picture)\]')
_MARKER = re.compile(r'\s*(?:\(?([a-z]|[ivx]{1,4})\s?[.)]\s*|\(?(\d{1,2})(?:[.)]\s+|\)|۔\s*)|(س\s*\d{1,2})\s*[۔.:\-]\s*'
                     r'|\(?(الف|[ء-يٱ-ۓ])\s?[۔.\-)]\s*)', re.I)
_OPTION = re.compile(r'(?:^|(?<=[\s(]))\(?([a-f]|i{1,3}|iv|v|[1-6]|الف|[ابپتٹثجد])\s?[.)۔]\s*', re.I)
_OPTION_ORDERS = [list('abcdef'), ['i', 'ii', 'iii', 'iv', 'v'], list('123456'), list('ابتث'), list('ابجد'), list('ابپت'),
                  ['الف', 'ب', 'ج', 'د'], ['الف', 'ب', 'پ', 'ت']]

_SECTION = re.compile(r'^\W*(?:(?:part|section)\W{0,4}[a-e1-5ivx]{1,3}\W*$|حصہ)', re.I)
_HEADER = re.compile(r'\bname\s*:|\broll\s*no|office use|رول نمبر|نام\s*:', re.I)
_HEADING_LINE = re.compile(r'total\s*marks|max\w*\s*marks|ٹوٹل\s*نمبر|کل\s*نمبر|\btime\s*(?:allowed)?\s*:'
                           r'|^\s*(?:paper|class|subject|date)\s*:|\bterm\b.*\bexam|وقت\s*:', re.I)
_TOTAL = re.compile(r'(?:total\s*marks|max\w*\s*marks|ٹوٹل\s*نمبر|کل\s*نمبر)\W*(\d{1,3})', re.I)

_CHOOSE = re.compile(r'\b(?:choose|select|tick|encircle|circle|mark)\b|انتخاب|درست\s+جواب', re.I)
_TRUE_FALSE = re.compile(r'\btrue\b.*\bfalse\b|\bright\b.*\bwrong\b|(?:درست|صحیح).*غلط', re.I)
_MATCH = re.compile(r'\b(?:match|join)\b|ملائیں|ملایئں', re.I)
_READ = re.compile(r'\bread\b|passage|paragraph|comprehension|پیراگراف|عبارت|تفہیم', re.I)
_WORDS_LINE = re.compile(r'^\s*(?:words?(?:\s*bank)?|الفاظ)\s*:\s*(.+)$', re.I)
_SOLVE = re.compile(r'\b(?:solve|find|add|subtract|multiply|divide|simplify|calculate|evaluate|convert|express|round|equivalent)\b|حل\s+کریں', re.I)
_ESSAY = re.compile(r'\bessay\b|\bwrite\b.*\b(?:story|application)\b|\bletter\s+to\b|\bwrite\s+a\s+letter\b|مضمون|کہانی|درخواست|خط\s+لکھ', re.I)
_ANSWER = re.compile(r'\banswers?\b|\bquestions?\b|\btranslat|\brewrite\b|\bpunctuat|\bdefine\b|\bexplain\b|سوالات|جوابات|رموز', re.I)
ESSAY_LINES = 12
_ABOX = re.compile(r'\[abox (\d+)\]')
_COVER, _SHAPE, _MATHS = '[cover]', '[shape drawn]', '[maths]'
_BOX = re.compile(r'\[box: ((?:[^\[\]]|\[pic \d+\])*)\]')
_END_PICS = re.compile(r'(?:\s*\[pic \d+\])+\s*$')
_COLUMN = re.compile(r'\bcolumn\b|کالم', re.I)

Element = Dict[str, Any]  # {'text': ...} for a line, {'rows': ..., 'bidi': ...} for a table


# ---------------------------------------------------------------- the file as elements

def _gaps(text: str) -> str:
    return _GAP.sub('____', text)


def _cells(row: str) -> List[str]:
    return [_gaps(_BOX.sub(r'\1', c).strip()) for c in row[2:-2].split(' | ')] if len(row) >= 4 else ['']


def _elements(paper) -> List[Element]:
    """Lines and tables in order. A text box is opened out into the lines inside it."""
    out: List[Element] = []
    rows: Optional[List[List[str]]] = None
    tables, drawn = 0, False
    for line in paper.lines:
        if line == '<table>':
            rows, drawn = [], False
        elif line == '</table>' and rows is not None:
            out.append({'rows': rows, 'bidi': tables in paper.bidi_tables, 'drawn': drawn})
            tables, rows = tables + 1, None
        elif rows is not None:
            drawn = drawn or bool(_ABOX.search(line))
            rows.append(_cells(_ABOX.sub('', line).replace(_COVER, '')))
        elif line.startswith('[box: ') and line.endswith(']'):
            # The "for office use" box of question numbers is never part of a question.
            if not _HEADER.search(line):
                out += [{'text': _gaps(piece), 'box': True} for piece in _bare(_ABOX.sub('', line).replace(_COVER, ''))[6:-1].split(' / ') if piece.strip()]
        else:
            heights = [int(h) for h in _ABOX.findall(line)]
            text = _underlines(_ABOX.sub('', line).replace(_COVER, '').replace(_SHAPE, '').replace(_MATHS, '').strip())
            if text:
                out.append({'text': _gaps(text)})
            if heights and out:
                # An empty box floats beside the line it hangs on; a line with nothing else belongs to the one above.
                out[-1].setdefault('aboxes', []).extend(heights)
            if _MATHS in line and out:
                out[-1]['maths'] = True
            if _SHAPE in line and out:
                out[-1]['drawn'] = True
            if _COVER in line and out:
                out[-1]['cover'] = True
    return out


def _bare(text: str) -> str:
    return text.replace(U_OPEN, '').replace(U_CLOSE, '')


def _underlines(text: str) -> str:
    """Underlining stays inside a sentence; on a title, a number or a row of choices it is only decoration."""
    bare = _bare(text)
    if (bare == text or _QUESTION.match(bare.translate(_DIGITS)) or _SECTION.match(bare) or _HEADER.search(bare)
            or _HEADING_LINE.search(bare) or _options(bare) or text.startswith(U_OPEN) and _MARKER.match(bare)):
        return bare
    return text


def _strip_marks(text: str) -> str:
    pictures = _END_PICS.search(text)
    if pictures:
        return f'{_strip_marks(text[:pictures.start()])} {pictures.group(0).strip()}'.strip()
    if printed_marks(text) is None:
        return text
    plain = text.translate(_DIGITS).rstrip().rstrip('|').rstrip()
    for pattern in [re.compile(r'[(\[][^()\[\]]*=\s*\d[\d.]*\s*(?:marks?)?\s*[)\]]\s*$', re.I), _TIMES, *_MARKS]:
        found = pattern.search(plain)
        if found:
            return text[:found.start()].rstrip()
    return text


def _split(elements: List[Element]) -> Tuple[List[str], List[Dict[str, Any]]]:
    """(the heading's lines, questions and section headings with what is inside each)."""
    start = next((i for i, e in enumerate(elements) if _QUESTION.match(e.get('text', '').translate(_DIGITS))), len(elements))
    before = elements[:start]
    strong = [i for i, e in enumerate(before) if _HEADER.search(e.get('text', ''))]
    weak = [i for i, e in enumerate(before) if _HEADING_LINE.search(e.get('text', ''))]
    cut = (strong[-1] if strong else weak[-1] if weak else min(len(before), 3) - 1) + 1
    heading = [e['text'] for e in before[:cut] if 'text' in e]
    out: List[Dict[str, Any]] = []
    loose: List[Element] = []
    boxed: Optional[Dict[str, Any]] = None  # a question in a text box floats over the one it is printed beside

    def keep_loose():
        out.append({'number': '', 'title': '', 'marks': None, 'body': list(loose), 'loose': True})
        loose.clear()

    for e in before[cut:] + elements[start:]:
        text = e.get('text', '')
        found = _QUESTION.match(text.translate(_DIGITS)) if text else None
        in_question = bool(out) and 'number' in out[-1] and not out[-1].get('loose')
        oral = (text and in_question and len(text) < 60 and printed_marks(text) is not None and not _MARKER.match(text)
                and (_ORAL.search(text) or _DICTATION.search(text)))
        if found and e.get('box') and in_question:
            rest = text[found.end():].lstrip(' :.-۔)\t')
            boxed = {'number': re.sub(r'\s+', '', found.group(1)), 'title': _strip_marks(rest), 'marks': printed_marks(_END_PICS.sub('', rest)), 'body': []}
        elif oral and not e.get('box'):
            # "ناظرہ: زبانی (5)" under the last question is one of its own, without a number.
            out.append({'number': '', 'title': _strip_marks(text), 'marks': printed_marks(text), 'body': []})
        elif found:
            if boxed:
                out.append(boxed)
                boxed = None
            # Loose words just above a question are its word box; pictures or tables there are questions of their own.
            if any('rows' in x or _PIC.search(x.get('text', '')) for x in loose):
                keep_loose()
            rest = text[found.end():].lstrip(' :.-۔)\t')
            out.append({'number': re.sub(r'\s+', '', found.group(1)), 'title': _strip_marks(rest), 'marks': printed_marks(_END_PICS.sub('', rest)),
                        'body': list(loose), 'aboxes': e.get('aboxes', []), 'cover': e.get('cover'), 'drawn': e.get('drawn'), 'maths': e.get('maths')})
            loose.clear()
        elif text and len(text) < 80 and _SECTION.match(text):
            if loose:
                keep_loose()
            if _TOTAL.search(text.translate(_DIGITS)):
                heading.append(text)
            out.append({'section': re.split(r'ٹوٹل\s*نمبر|total\s*marks', text, flags=re.I)[0].strip()})
        elif text and not in_question and _HEADING_LINE.search(text):
            heading.append(text)
        elif in_question:
            alone = e.get('box') and re.fullmatch(r'[(\[]\s*[\d.]+\s*[)\]]', text.strip())
            if alone and out[-1]['marks'] is None:
                out[-1]['marks'] = printed_marks(text)
            else:
                out[-1]['body'].append(e)
        else:
            loose.append(e)
    if boxed:
        out.append(boxed)
    if loose:
        keep_loose()
    return heading, out


# ---------------------------------------------------------------- small pieces

def _picture(number: str, size: str = 'm') -> Dict[str, Any]:
    return {'kind': 'picture', 'picture': {'pic': int(number)}, 'size': size}


def _tidy(text: str) -> str:
    return re.sub(r'\s+', ' ', _DRAWN.sub(lambda m: '→' if m[0] == '[symbol]' else '', text)).strip()


def _text(text: str) -> Dict[str, Any]:
    return {'kind': 'blanks' if '____' in text else 'text', 'text': text}


def _inline(text: str) -> List[Dict[str, Any]]:
    """Words and pictures of one line, in order."""
    out = []
    for index, piece in enumerate(_PIC.split(text)):
        if index % 2:
            out.append(_picture(piece))
        elif _tidy(piece):
            out.append(_text(_tidy(piece)))
    return out


def _options(text: str) -> Optional[List[str]]:
    """"a. red   b. blue" -> [red, blue]; None when the line is not a row of choices."""
    text = text.strip()
    marks = list(_OPTION.finditer(text.translate(_DIGITS)))
    if len(marks) < 2 or marks[0].start() > 0:
        return None
    keys = [m.group(1).lower() for m in marks]
    if not any(keys == order[:len(keys)] for order in _OPTION_ORDERS):
        return None
    ends = [m.start() for m in marks[1:]] + [len(text)]
    words = [_tidy(text[m.end():end]).strip('، ,') for m, end in zip(marks, ends)]
    return words if all(words) and '____' not in text else None


def _bracket_options(text: str, choosing: bool) -> Optional[List[str]]:
    """"(red/ blue)" when the question is to choose, or "(1. red  2. blue)"."""
    found = re.fullmatch(r'\((.+)\)\s*[.۔]?', text.strip())
    if not found:
        return None
    inner = found.group(1).strip()
    words = _options(inner)
    if words:
        return words
    words = [w.strip() for w in inner.split('/')]
    return words if choosing and 2 <= len(words) <= 6 and all(words) and '____' not in inner else None


def _spaced_options(text: str) -> Optional[List[str]]:
    """"red   blue   green" under a part of a question to choose."""
    words = [w for w in re.split(r'\t|\s{3,}', text.strip()) if w]
    plain = not _MARKER.match(text) and '____' not in text and not _PIC.search(text)
    return [_tidy(w) for w in words] if plain and 2 <= len(words) <= 5 and all(len(w) < 40 for w in words) else None


def _option_cells(rows: List[List[str]]) -> Optional[List[str]]:
    rows = [r for r in rows if any(r)]
    if len(rows) != 1 or not 2 <= len(rows[0]) <= 6 or not all(rows[0]):
        return None
    cells = [re.sub(r'^\(?(?:[a-f]|[ivx]{1,3}|\d|[ء-ۓ])\s?[.)۔]\s+', '', c, flags=re.I) for c in rows[0]]
    return None if any('____' in c or ' / ' in c for c in cells) else cells


def _one_option(text: str) -> Dict[str, Any]:
    found = _PIC.fullmatch(text.strip())
    return {'picture': {'pic': int(found.group(1))}} if found else {'text': _tidy(_PIC.sub('', text)) or text}


# ---------------------------------------------------------------- one question

class _Question:
    def __init__(self, title: str, rtl: bool):
        self.title, self.rtl = title, rtl
        self.aboxes: List[int] = []  # heights in points of the empty boxes drawn in the question
        self.large: set = set()  # pictures printed big
        self.files: Dict[int, bytes] = {}
        self.unknown = False  # some of it is kept as printed
        self.drawn = False

    def rows(self, table: Element) -> List[List[str]]:
        """Cells in reading order: a Word table is stored left to right unless Word draws it right to left."""
        width = max((len(r) for r in table['rows']), default=0)
        rows = [r + [''] * (width - len(r)) for r in table['rows']]
        return [r[::-1] for r in rows] if self.rtl != table['bidi'] else rows

    @staticmethod
    def blank_lines(e: Element) -> int:
        """Lines to write on; 0 when the element is something else."""
        if 'rows' in e:
            return len(e['rows']) if all(len(r) == 1 and not r[0] for r in e['rows']) else 0
        return e['text'].count('____') if _GAPS_ONLY.fullmatch(e['text'].strip()) else 0

    # ---- numbered parts

    def items(self, body: List[Element]) -> Tuple[List[Element], List[Dict[str, Any]]]:
        """(what comes before the first numbered part, the numbered parts)."""
        choosing = bool(_CHOOSE.search(self.title))
        before: List[Element] = []
        items: List[Dict[str, Any]] = []
        for e in body:
            text = e.get('text', '')
            unanswered = bool(items) and items[-1]['options'] is None and not items[-1]['more']
            if text and unanswered:
                # The choices start again at a / i / 1; "b. ... c. ..." goes on with the questions.
                words = _options(text) or _bracket_options(text, choosing) or (_spaced_options(text) if choosing else None)
                if words:
                    items[-1]['options'] = words
                    continue
            pieces = re.split(r'(?:\t|\s{3,})(?=\(?(?:[a-z]|[ivx]{1,4})[.)]\s)', text, flags=re.I) if text else []
            if pieces and _MARKER.match(pieces[0]):
                for piece in pieces:
                    m = _MARKER.match(piece)
                    items.append({'mark': next(g for g in m.groups() if g), 'text': piece[m.end():].strip(), 'raw': piece,
                                  'options': None, 'more': []})
            elif not items:
                before.append(e)
            elif 'rows' in e and unanswered and _option_cells(self.rows(e)):
                items[-1]['options'] = _option_cells(self.rows(e))
            else:
                items[-1]['more'].append(e)
        return before, items

    @staticmethod
    def numbering(mark: str) -> str:
        if re.search(r'\d', mark):
            return 'number'
        return 'roman' if re.fullmatch('[ivx]+', mark, re.I) else 'letter'

    def item_list(self, items: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
        """Parts that share one design, as a list; None when they do not."""
        choosing = bool(_CHOOSE.search(self.title))
        truth = bool(_TRUE_FALSE.search(self.title))
        texts, lines, options, boxes, whole = [], [], [], [], []
        for item in items:
            text, chosen, count = item['text'], item['options'], 0
            for e in item['more']:
                if self.blank_lines(e):
                    count += self.blank_lines(e)
                elif 'text' in e and not _PIC.search(e['text']) and not count and chosen is None:
                    text = f"{text} {e['text']}"
                else:
                    return None
            whole.append(text)
            tail = re.search(r'\([^()]*\)\s*[.۔]?$', text)
            if chosen is None and tail and tail.start() and _bracket_options(tail.group(0), choosing):
                chosen, text = _bracket_options(tail.group(0), choosing), text[:tail.start()].strip()
            box = re.search(r'\(\s*(?:____)?\s*\)\s*[.۔]?$', text)
            if truth and box:
                text = text[:box.start()].strip()
            texts.append(text)
            lines.append(count)
            options.append(chosen)
            boxes.append(bool(truth and box))
        if any(options) and not all(options):
            # Some choices were not seen: the lines stay as printed, choices and all.
            if any(i['options'] for i in items):
                return None
            texts, options = whole, [None] * len(items)
        tails = [re.search(r'(?:____\s*){2,}[.۔]?$', t) for t in texts]
        if any(lines) or any(tails):
            for n, text in enumerate(texts):
                tail = re.search(r'(?:____\s*)+[.۔]?$', text)
                if tail and not lines[n]:
                    lines[n], texts[n] = tail.group(0).count('____'), text[:tail.start()].strip()
        pictures = [_PIC.findall(t) for t in texts]
        if any(pictures):
            if not all(len(p) == 1 and t.startswith('[pic') for p, t in zip(pictures, texts)):
                return None
            texts = [_PIC.sub('', t) for t in texts]
        texts = [_tidy(t) for t in texts]
        if not all(texts):
            return None
        ask = {'id': 'q', 'kind': 'blanks' if all('____' in t for t in texts) else 'text'}
        template: List[Dict[str, Any]] = [ask]
        if any(pictures):
            template = [{'id': 'pic', 'kind': 'picture', 'size': 's'}, ask]
        if any(boxes):
            template = [{'id': 'r', 'kind': 'row', 'children': [ask, {'id': 'b', 'kind': 'answer_box', 'size': 's'}]}]
        if self.aboxes and not any(boxes) and not any(options) and not any(lines):
            template = self.with_box(template)
        if all(options):
            template.append({'id': 'o', 'kind': 'options'})
        if any(lines):
            most = min(max(lines), MAX_LINES)
            template.append({'id': 'w', 'kind': 'answer_line', 'length': 'full'} if most == 1
                            else {'id': 'w', 'kind': 'writing', 'style': 'lines', 'lines': most})
        out = []
        for n, text in enumerate(texts):
            item: Dict[str, Any] = {'q': {'text': text}}
            if any(pictures):
                item['pic'] = {'picture': {'pic': int(pictures[n][0])}}
            if all(options):
                item['o'] = {'options': [_one_option(o) for o in options[n]]}
            out.append(item)
        return {'kind': 'list', 'numbering': self.numbering(items[0]['mark']), 'template': template, 'items': out}

    def with_box(self, template: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Each part with the empty box drawn for its answer: beside it, or below when the box is tall."""
        height = max(self.aboxes)
        self.aboxes = []
        if height < 60:
            return [{'id': 'r', 'kind': 'row', 'children': [*template, {'id': 'b', 'kind': 'answer_box', 'size': 'l'}]}]
        return [*template, {'id': 'b', 'kind': 'frame', 'style': 'solid', 'children': [], 'height': _units(height * 0.353)}]

    # ---- everything else

    def table(self, table: Element, word_bank: bool) -> List[Dict[str, Any]]:
        rows = self.rows(table)
        width = len(rows[0]) if rows else 0
        if not width:
            return []
        if not any(any(r) for r in rows):
            if width == 1:
                return [{'kind': 'writing', 'style': 'lines', 'lines': min(len(rows), MAX_LINES)}]
            if width > 6:
                return [{'kind': 'writing', 'style': 'grid', 'rows': min(len(rows), 30), 'cols': min(width, 30)}]
        if width == 1 and len(rows) > 1 and all(_MARKER.match(r[0]) for r in rows):
            if _ESSAY.search(self.title) and not any(_MARKER.sub('', r[0], count=1).strip() for r in rows):
                return [{'kind': 'writing', 'style': 'lines', 'lines': min(len(rows), MAX_LINES)}]
            # A numbered list in a one-column table; a bare number is a line to write on.
            return self.parts([{'text': r[0] if _MARKER.sub('', r[0], count=1).strip() else f'{r[0]} ____'} for r in rows])
        if word_bank and len(rows) == 1 and 2 <= width <= 20 and all(
                c and len(c) < 30 and '____' not in c and ' / ' not in c and not _PIC.search(c) for c in rows[0]):
            return [{'kind': 'word_bank', 'words': [_tidy(c) for c in rows[0]]}]
        if _MATCH.search(self.title):
            part = self.match(rows) or self.match_strip(rows)
            if part:
                return [part]
        if width > MAX_COLS:
            self.unknown = True
            return [p for r in rows for c in r if c for p in _inline(c)]
        # A heading is words over at least one column left empty to fill.
        heading = (len(rows) > 1 and width > 1 and all(rows[0]) and not any(re.search(r'\[pic|\d|\$', c) for c in rows[0])
                   and not _SOLVE.search(self.title) and any(not any(r[c] for r in rows[1:]) for c in range(width)))
        out = []
        for start in range(0, len(rows), MAX_ROWS):
            piece = rows[start:start + MAX_ROWS]
            part = {'kind': 'table', 'rows': len(piece), 'cols': width, 'cells': [
                [{'parts': [dict(p, size='m' if width < 5 else 's') if p['kind'] == 'picture' else p for bit in c.split(' / ') for p in _inline(bit)]}
                 for c in r] for r in piece]}
            if heading and not start:
                part['heading_row'] = True
            out.append(part)
        return out

    def match_strip(self, rows: List[List[str]]) -> Optional[Dict[str, Any]]:
        """Words in one cell, and beside them one tall picture holding a drawing for each: the picture is cut evenly."""
        cells = [(i, c) for r in rows for i, c in enumerate(r) if c]
        pictures = [(i, c) for i, c in cells if _PIC.sub('', c).strip(' /') == '']
        spots = {i for i, c in cells if (i, c) not in pictures}
        words = [w.strip() for i, c in cells if (i, c) not in pictures for w in c.split(' / ') if w.strip()]
        numbers = [int(n) for _, c in pictures for n in _PIC.findall(c)]
        if (len(pictures) != 1 or len(spots) != 1 or pictures[0][0] in spots or len(numbers) > 2 or not 3 <= len(words) <= 8
                or any('____' in w or _PIC.search(w) for w in words)):
            return None
        # With a second picture, that one is the last drawing.
        count = len(words) - len(numbers) + 1
        bands = _bands(self.files.get(numbers[0], b''), count)
        if not bands:
            return None
        self.unknown = True
        drawings: List[Dict[str, Any]] = [{'pic': numbers[0], 'crop': [top, 0, end, 1000]} for top, end in bands]
        drawings += [{'pic': n} for n in numbers[1:]]
        columns: List[List[Dict[str, Any]]] = [[_text(_tidy(w)) for w in words]]
        columns.insert(0 if pictures[0][0] < min(spots) else 1, [{'kind': 'picture', 'size': 'm', 'picture': d} for d in drawings])
        return {'kind': 'columns', 'count': 2, 'dots': True, 'columns': columns}

    @staticmethod
    def match(rows: List[List[str]]) -> Optional[Dict[str, Any]]:
        keep = [i for i in range(len(rows[0])) if any(r[i] for r in rows)]
        if len(keep) != 2:
            return None
        rows = [[r[i] for i in keep] for r in rows if any(r[i] for i in keep)]
        part: Dict[str, Any] = {'kind': 'columns', 'count': 2, 'dots': True}
        if any(_COLUMN.search(c) for c in rows[0]):
            part['headings'] = rows.pop(0)
        columns = []
        for column in range(2):
            cells = [_inline(r[column]) for r in rows if r[column]]
            cells = [[p for p in c if p.get('text') != '/'] for c in cells]
            drawn = [all(p['kind'] == 'picture' for p in c) for c in cells]
            if len(cells) < 2 or any(len(c) != 1 and not d for c, d in zip(cells, drawn)) or any(
                    ' / ' in p.get('text', '') for c in cells for p in c):
                return None
            columns.append([c[0] if not d else dict(c[0], size='m') if len(c) == 1 else
                            {'kind': 'row', 'children': [dict(p, size='m') for p in c]} for c, d in zip(cells, drawn)])
        return {**part, 'columns': columns}

    def loose(self, body: List[Element], word_bank: bool) -> List[Dict[str, Any]]:
        """Elements without part numbers."""
        out: List[Dict[str, Any]] = []
        fill: List[str] = []
        headings: List[str] = []

        def add(part):
            # Several empty spaces in a row are one space to write in.
            last = out[-1] if out else {}
            if part['kind'] == last.get('kind') == 'writing' and part['style'] == last['style'] == 'lines':
                last['lines'] = min(last['lines'] + part['lines'], MAX_LINES)
            else:
                out.append(part)

        def flush():
            if fill:
                out.append({'kind': 'list', 'numbering': 'none', 'template': [{'id': 'q', 'kind': 'blanks'}],
                            'items': [{'q': {'text': t}} for t in fill]})
                fill.clear()

        for index, e in enumerate(body):
            later = body[index + 1:]
            if 'rows' in e:
                flush()
                to_fill = any(not c for x in later if 'rows' in x for r in x['rows'] for c in r)
                parts = self.table(e, word_bank or to_fill or any('____' in x.get('text', '') for x in later))
                if headings and parts and parts[0]['kind'] == 'columns':
                    parts[0].setdefault('headings', headings)
                elif headings:
                    out.append(_text('   '.join(headings)))
                headings = []
                for part in parts:
                    add(part)
                continue
            text = e['text'].strip()
            if self.blank_lines(e):
                flush()
                add({'kind': 'writing', 'style': 'lines', 'lines': min(self.blank_lines(e), MAX_LINES)})
                continue
            if '____' in text and not _PIC.search(text):
                pieces = [p for p in re.split(r'\t|\s{3,}', text) if p.strip()]
                fill += [_tidy(p) for p in pieces] if all('____' in p for p in pieces) else [_tidy(text)]
                continue
            flush()
            words = _WORDS_LINE.match(text)
            columns = [c.strip() for c in re.split(r'\t|\s{3,}', text) if c.strip()]
            if words and len(re.split(r'[،,/]', words.group(1))) > 1:
                out.append({'kind': 'word_bank', 'words': [_tidy(w) for w in re.split(r'[،,/]', words.group(1)) if w.strip()]})
            elif e.get('box') and len(columns) > 2 and not _PIC.search(text):
                out.append({'kind': 'word_bank', 'words': columns})
            elif len(columns) == 2 and all(_COLUMN.search(c) for c in columns) and later and 'rows' in later[0]:
                headings = columns
            elif _READ.search(self.title) and len(text) > 100 and not _PIC.search(text):
                out.append({'kind': 'passage', 'text': _tidy(text)})
            else:
                bits = _inline(text)
                if len(bits) > 1:
                    out.append({'kind': 'row', 'children': bits})
                elif bits and bits[0]['kind'] == 'picture':
                    out.append(dict(bits[0], size='full' if bits[0]['picture']['pic'] in self.large else 'xl'))
                else:
                    out += bits
        flush()
        return out

    def as_printed(self, items: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        self.unknown = True
        out: List[Dict[str, Any]] = []
        for item in items:
            choices = [{'text': '   '.join(item['options'])}] if item['options'] else []
            for e in [{'text': item['raw'].strip()}, *choices, *item['more']]:
                out += self.loose([e], False)
        return out

    def parts(self, body: List[Element]) -> List[Dict[str, Any]]:
        if any(_DRAWN.search(t) for t in _source(body)) or any(e.get('drawn') for e in body):
            self.drawn = True
        before, items = self.items(body)
        if not items:
            return self.loose(before, False)
        # A table or picture after the last part belongs to the question, unless every part has one.
        after: List[Element] = []
        if len(items) > 1 and all(self.blank_lines(e) for i in items[:-1] for e in i['more']):
            more = items[-1]['more']
            end = next((n for n, e in enumerate(more) if not self.blank_lines(e)), len(more))
            # A plain line straight after the part is the rest of its sentence.
            if end < len(more) and not end and 'text' in more[0] and not _PIC.search(more[0]['text']):
                end = next((n for n, e in enumerate(more) if 'rows' in e and not self.blank_lines(e) or _PIC.search(e.get('text', ''))),
                           len(more))
            after, items[-1]['more'] = more[end:], more[:end]
        # Lines under the last part only, at least one for each part, are to share.
        if len(items) > 1 and not any(i['more'] for i in items[:-1]) and all(self.blank_lines(e) for e in items[-1]['more']):
            if sum(self.blank_lines(e) for e in items[-1]['more']) >= len(items):
                after, items[-1]['more'] = items[-1]['more'] + after, []
        # "I. ... 1. ... 2. ... II. ..." is a list inside a list.
        mixed = len({self.numbering(i['mark']) == 'number' for i in items}) > 1
        part = None if mixed else self.item_list(items)
        return (self.loose(before, any('____' in i['text'] for i in items)) + ([part] if part else self.as_printed(items))
                + self.loose(after, False))


# ---------------------------------------------------------------- nothing is lost

def _source(body: List[Element]) -> List[str]:
    out = []
    for e in body:
        out += [e['text']] if 'text' in e else [c for r in e['rows'] for c in r if c]
    return out


def _words(text: Any) -> Counter:
    text = re.sub(r'\$[^$]*\$', ' ', html.unescape(re.sub(r'<[^>]+>', ' ', str(text))))
    return Counter(re.findall(r'[^\W_]+', text.translate(_DIGITS).lower()))


def _strings(value: Any, key: str = ''):
    if isinstance(value, str) and key not in ('id', 'kind', 'url', 'type', 'design', 'style'):
        yield value
    elif isinstance(value, dict):
        for k, v in value.items():
            yield from _strings(v, k)
    elif isinstance(value, list):
        for v in value:
            yield from _strings(v, key)


def lost_text(body: List[Element], block: Dict[str, Any]) -> List[str]:
    """Lines and cells of the paper whose words are not all in the block. The numbers of parts and choices do not count."""
    have = _words(' '.join(_strings(block)))
    lost = []
    for text in _source(body):
        bare = _DRAWN.sub('', _PIC.sub('', text))
        marker = _MARKER.match(bare)
        bare = bare[marker.end():] if marker else bare
        bare = _OPTION.sub(' ', bare)
        need = _words(bare)
        if need - have:
            lost.append(text)
        else:
            have -= need
    return lost


def restore_lost(body: List[Element], block: Dict[str, Any]) -> bool:
    """Adds what did not make it into the block, as plain text at its end. True when something was added."""
    parts = block['data']['parts']
    lost = lost_text(body, block)
    for text in lost:
        parts.append({'id': f'lost{len(parts)}', 'kind': 'text', 'text': html.escape(_tidy(_PIC.sub('', text)), quote=False)})
    return bool(lost)


def _drawn_underlines(value: Any, key: str = '') -> Any:
    """The reader's marks as <u> where the page can draw it, and gone everywhere else."""
    if isinstance(value, str):
        return value.replace(U_OPEN, '<u>').replace(U_CLOSE, '</u>') if key == 'text' else _bare(value)
    if isinstance(value, dict):
        return {k: _drawn_underlines(v, k) for k, v in value.items()}
    return [_drawn_underlines(v, key) for v in value] if isinstance(value, list) else value


# ---------------------------------------------------------------- space to write in

def _units(mm: float) -> int:
    return min(round(mm / MM_PER_UNIT), 800)


def _bands(data: bytes, count: int) -> List[Tuple[int, int]]:
    """(top, end) in thousandths of each drawing in a tall picture of ``count``, cut where it is blank; [] when it is not
    such a picture."""
    from PIL import Image
    try:
        with Image.open(io.BytesIO(data)) as image:
            if image.width * image.height > MAX_PIXELS or image.height / max(image.width, 1) < count * 0.3:
                return []
            page = Image.new('RGBA', image.size, 'white')
            page.alpha_composite(image.convert('RGBA'))
            small = page.convert('L').resize((100, 1000))
    except Exception:
        # A picture that cannot be opened is never cut up.
        return []
    pixels = small.tobytes()
    blank = [min(pixels[y * 100:(y + 1) * 100]) > 200 for y in range(1000)]
    runs, start = [], None
    for y in range(1001):
        if y < 1000 and blank[y]:
            start = y if start is None else start
        elif start is not None:
            if start > 0 and y < 1000:
                runs.append((y - start, (start + y) // 2))
            start = None
    # A cut must leave every drawing about as tall as the rest, or it went through the middle of one.
    cuts = sorted(at for _, at in sorted(runs, reverse=True)[:count - 1])
    edges = [0, *cuts, 1000]
    tall = [b - a for a, b in zip(edges, edges[1:])]
    if len(cuts) < count - 1 or min(tall) < 400 / count:
        edges = [round(n * 1000 / count) for n in range(count + 1)]
    return list(zip(edges, edges[1:]))


def _blank(mm: float) -> Dict[str, Any]:
    return {'id': 'space', 'kind': 'frame', 'style': 'none', 'children': [], 'height': _units(mm)}


def _is_sum(text: str) -> bool:
    return bool(re.search(r'\d|\$', text.translate(_DIGITS))) and '____' not in text


def with_space(title: str, parts: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Every paper of the school gives the same space to write in (docs/PAPER_UPLOAD_NEXT_PLAN.md), where the teacher's
    file gives none."""
    if _ORAL.search(title) or _CHOOSE.search(title) or _TRUE_FALSE.search(title) or _MATCH.search(title):
        return parts
    if _ESSAY.search(title):
        tables = [p for p in parts if p['kind'] == 'table']
        for table in tables:
            inside = [p for r in table['cells'] for c in r for p in c['parts']]
            if all(p['kind'] == 'picture' for p in inside) and table['cols'] < 3:
                # Lines drawn as a table, with a picture in its corner.
                at = parts.index(table)
                parts = parts[:at] + [dict(p, size='xl') for p in inside] + [
                    {'kind': 'writing', 'style': 'lines', 'lines': max(table['rows'], ESSAY_LINES)}] + parts[at + 1:]
        if all(p['kind'] in ('text', 'picture', 'word_bank') for p in parts):
            parts = parts + [{'kind': 'writing', 'style': 'lines', 'lines': ESSAY_LINES}]
        return parts
    if any(p['kind'] not in ('list', 'table', 'text', 'passage', 'picture', 'word_bank') for p in parts):
        return parts
    if not parts and len(title) > 45 and len(re.findall(r'\d+', title.translate(_DIGITS))) > 1:
        return [_blank(45)]  # a word problem that is a question of its own
    working = bool(_SOLVE.search(title))
    for part in parts:
        if part['kind'] == 'list' and [p['kind'] for p in part['template']] == ['text']:
            texts = [i['q']['text'] for i in part['items']]
            if any(len(t) > 45 for t in texts) and all(re.search(r'\d', t.translate(_DIGITS)) for t in texts) and (
                    working or all(re.search(r'\b(?:how|what|find)\b|کتن', t, re.I) for t in texts)):
                part['template'].append(_blank(45))
            elif working and all(_is_sum(t) for t in texts):
                part['template'].append(_blank(25))
            elif _ANSWER.search(title) or all(re.search(r'[?؟]\s*$', t) for t in texts):
                part['template'].append({'id': 'w', 'kind': 'writing', 'style': 'lines', 'lines': 2})
        elif part['kind'] == 'table' and working and sum(not any(c['parts'] for c in r) for r in part['cells']) < 3:
            for cell in (c for r in part['cells'] for c in r):
                words = ' '.join(p.get('text', '') for p in cell['parts'])
                if cell['parts'] and all(p['kind'] == 'text' for p in cell['parts']) and _is_sum(words):
                    cell['parts'].append(_blank(25))
    return parts


# ---------------------------------------------------------------- the whole paper

def _with_ids(parts: List[Dict[str, Any]], count: List[int]) -> List[Dict[str, Any]]:
    """Ids for every part. A list's template keeps its own: its items are keyed by them."""
    for part in parts:
        count[0] += 1
        part['id'] = f'p{count[0]}'
        for group in [part.get('children'), *(part.get('columns') or [])]:
            _with_ids(group or [], count)
        for row in part.get('cells') or []:
            for cell in row:
                _with_ids(cell['parts'], count)
    return parts


def _title(title: str) -> Tuple[str, List[Element]]:
    """The instruction, and any pictures printed beside it. A small picture in brackets is the tick or cross to use."""
    signs = iter('✓✗')
    title = re.sub(r'\(\s*\[pic \d+\]\s*\)', lambda m: f"({next(signs, '✓')})", title)
    return _tidy(_PIC.sub('', title)), [{'text': m[0]} for m in _PIC.finditer(title)]


def _header(heading: List[str]) -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    if heading:
        out['school_name'] = _tidy(heading[0])
    exam = next((line for line in heading[1:4] if re.search(r'\bterm\b|\bexam|امتحان', line, re.I)), None)
    if exam:
        out['exam_title'] = _tidy(exam)
    text = '\n'.join(heading)
    found = _TOTAL.search(text.translate(_DIGITS))
    if found:
        out['total_marks'] = int(found.group(1))
    time = re.search(r'\btime\b[^\d\n]{0,15}(\d+(?:\.\d+)?)\s*(h|m)', text, re.I)
    if time:
        out['duration_minutes'] = float(time.group(1)) * (60 if time.group(2).lower() == 'h' else 1)
    return out


def read_questions(paper) -> Tuple[Dict[str, Any], List[Dict[str, Any]]]:
    """(header, questions as an AI would write them, each with ``_body``, what it was read from, and ``_flag``)."""
    heading, found = _split(_elements(paper))
    asked = _PIC.sub('', ' '.join(t for q in found for t in [q.get('title') or '', *_source(q.get('body') or [])]))
    rtl = len(ARABIC_SCRIPT.findall(asked)) > len(re.findall('[A-Za-z]', asked))
    out = []
    for q in found:
        if 'section' in q:
            if q['section']:
                out.append({'title': q['section'], 'parts': []})
            continue
        title, pictures = _title(q['title'])
        question = _Question(title, rtl)
        body = pictures + q['body']
        question.large, question.files = paper.large, paper.pictures
        question.aboxes = [h for e in [q, *body] for h in e.get('aboxes', [])]
        parts = with_space(title, question.parts(body)) or _unwritten(title)['data']['parts']
        if q['number'] and any(p['kind'] not in ('picture', 'text') for p in parts):
            # Only a picture that is the whole question gets the whole page.
            parts = [dict(p, size='xl') if p['kind'] == 'picture' else p for p in parts]
        if re.match(r'\(?a[.)]\s', title, re.I):
            question.unknown = True  # "Q10. a. ..." : its first part was taken for the instruction
        kinds = {p['kind'] for p in parts}
        if _MATCH.search(title) and ('table' in kinds or {'picture', 'text'} <= kinds):
            question.unknown = True
        question.drawn = question.drawn or bool(q.get('drawn'))
        shown = [n for e in body for n in _PIC.findall(e.get('text', ''))]
        covered = shown and (any(e.get('cover') for e in [q, *body]) or any(
            e.get('box') and (_PIC.search(e['text']) or len(e['text']) < 3) for e in body)
                             or len(shown) > 1 and any(int(n) in paper.floating for n in shown))
        used = set(re.findall(r"'pic': (\d+)", str(parts)))
        unused = [n for t in _source(body) for n in _PIC.findall(t) if n not in used]
        parts = _with_ids(parts + [_picture(n, 'xl') for n in dict.fromkeys(unused)], [0])
        flag = FLAG_PICTURES if q.get('loose') else FLAG_COVER if covered else FLAG_CHECK if question.unknown else FLAG_DRAWN if question.drawn or question.aboxes else (
            FLAG_MATHS if any(e.get('maths') for e in [q, *body]) else '')
        out.append({'number': q['number'], 'title': title, 'marks': q['marks'], 'parts': parts, '_body': q['body'], '_flag': flag})
    return _header(heading), out


def scan_docx_rules(data: bytes, context: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Word file bytes -> the same result as ``scan_docx``, with no AI call. Raises ScanError."""
    try:
        paper = read_docx(data, exact=True)
    except DocxError as exc:
        raise ScanError(str(exc))
    return scan_rules(paper, context, 'docx')


def scan_rules(paper, context: Optional[Dict[str, Any]], source: str) -> Dict[str, Any]:
    """A file as the Word reader's lines -> its questions. Raises ScanError."""
    context = context or {}
    header, questions = read_questions(paper)
    resolver = context.get('picture_resolver') or _WordPictures(paper.pictures, context.get('school_id'))
    result = clean_result({'header': header, 'questions': []}, resolver)
    blocks: List[Dict[str, Any]] = []
    notes: List[str] = []
    flags: Dict[str, str] = {}
    for q in questions:
        # One at a time, so each block is known to be this question's.
        one = clean_result({'questions': [q]}, resolver)
        flag = q.get('_flag')
        if not one['blocks']:
            # Never drop a question: keep its words for the teacher to lay out.
            words = ' '.join(_tidy(_PIC.sub('', t)) for t in _source(q.get('_body') or []))
            one = clean_result({'questions': [{**q, 'parts': [{'id': 't', 'kind': 'text', 'text': words or '____'}]}]}, resolver)
            flag = FLAG_CHECK
        for block in one['blocks']:
            if block['type'] == 'custom' and restore_lost(q['_body'], block):
                flag = FLAG_LOST
            if flag:
                flags[block['id']] = flag
            blocks.append(block)
    if not any(b['type'] == 'custom' for b in blocks):
        raise ScanError(MSG_NO_QUESTIONS)
    lines = [_END_PICS.sub('', _bare(_ABOX.sub('', line).replace(_COVER, '').replace(_SHAPE, '').replace(_MATHS, ''))).strip() for line in paper.lines]
    notes += check_marks(blocks, printed_questions(lines))
    oral_questions(blocks, lines)
    notes += fill_notes(blocks)
    if resolver.missing:
        notes.append('Some pictures could not be used; they show as empty boxes to replace.')
    blocks[:] = [_drawn_underlines(b) for b in blocks]
    # Before the flags go in: they are English, and would count as the paper's own words.
    direction = text_direction(result['header'], [{k: v for k, v in b.items() if k != 'flag'} for b in blocks])
    for block in blocks:
        if flags.get(block['id']):
            block['flag'] = ' '.join(filter(None, [block.get('flag'), flags[block['id']]]))
    result.update(
        blocks=blocks, notes=notes, direction=direction, source=source, provider='rules', model='',
        shape=SHAPE_PARTS, usage=None,
        pictures={'library': resolver.matched, 'cropped': resolver.crops, 'missing': len(resolver.missing)})
    return result

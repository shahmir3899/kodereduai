"""How text blocks look: multiple choice, true/false, fill in the blanks, short/long answers, essays,
matching, and section headings. Each has an HTML form (the printed page) and a Word form.

Question text is teacher HTML from the rich editor. It always goes through ``html_sanitize`` first:
``sanitize_for_html`` for the page, ``sanitize_for_docx`` (plain text) for Word.
"""
import hashlib
import random
import re
from html import escape
from typing import Any, Callable, Dict, List

from ..html_sanitize import (MATH_CLOSE, MATH_MARK_CLOSE, MATH_MARK_OPEN, MATH_OPEN, sanitize_for_docx,
                             UNDERLINE_CLOSE, UNDERLINE_OPEN, sanitize_for_docx_runs, sanitize_for_html)
from .docx_math import add_text_with_math, has_marks
from .urdu import LABELS, URDU_LETTERS, urdu_letter

BLANK = re.compile(r'_{3,}')
ROMAN = ['i', 'ii', 'iii', 'iv', 'v', 'vi', 'vii', 'viii', 'ix', 'x', 'xi', 'xii', 'xiii', 'xiv', 'xv',
         'xvi', 'xvii', 'xviii', 'xix', 'xx']
OPTION_KEYS = 'ABCDEF'


EN = LABELS['en']


def _urdu(labels) -> bool:
    return labels is not None and labels.get('name') == LABELS['ur']['name']


def part_label(index: int, style: str, labels=None) -> str:
    """index counts from 1. Roman numerals run out at 20, after that parts are numbered. Urdu papers
    letter their parts الف، ب، ج for both the roman and the letter style."""
    if _urdu(labels) and style != 'number':
        return urdu_letter(index)
    if style == 'letter':
        return chr(ord('a') + (index - 1) % 26)
    if style == 'number' or index > len(ROMAN):
        return str(index)
    return ROMAN[index - 1]


def items_of(block: Dict[str, Any]) -> List[Dict[str, Any]]:
    return [item for item in ((block.get('data') or {}).get('items') or []) if isinstance(item, dict)]


def option_key(index: int, labels=None) -> str:
    """index counts from 0: A, B, C or الف، ب، ج."""
    return URDU_LETTERS[index] if _urdu(labels) else OPTION_KEYS[index]


_COUNT_WORDS = {
    word: n for words in (
        ('one', 'two', 'three', 'four', 'five', 'six', 'seven', 'eight', 'nine', 'ten'),
        ('ایک', 'دو', 'تین', 'چار', 'پانچ', 'چھ', 'سات', 'آٹھ', 'نو', 'دس'),
    ) for n, word in enumerate(words, start=1)
}
_URDU_DIGITS = str.maketrans('۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩', '01234567890123456789')
# "Attempt any two", "Write any four (4)", "میں سے پانچ (5) کے", "کوئی سے تین"
_TITLE_COUNT = re.compile(r'(?:\b(?:(?:attempt\s+)?any|attempt)\b|کوئی(?:\s+(?:سے|سی|بھی))?|میں\s+سے\s+(?:صرف\s+|کوئی\s+(?:سے\s+)?)?)\s*\(?\s*(\w+)', re.I)


def title_says(title: Any, attempt: int) -> bool:
    """Whether the question's own words already say how many parts to attempt."""
    for found in _TITLE_COUNT.findall(str(title or '').translate(_URDU_DIGITS)):
        word = found.lower()
        if (int(word) if word.isascii() and word.isdigit() else _COUNT_WORDS.get(word)) == attempt:
            return True
    return False


def attempt_note(block: Dict[str, Any], labels=None) -> str:
    attempt = (block.get('data') or {}).get('attempt')
    count = len(items_of(block))
    if block.get('type') == 'custom':
        from .parts import first_list
        holder = first_list(block) or {}
        if holder.get('or_between') is True:
            return ''  # the OR lines between the parts say it already
        attempt, count = holder.get('attempt'), len([i for i in holder.get('items') or [] if isinstance(i, dict)])
    if isinstance(attempt, int) and not isinstance(attempt, bool) and 0 < attempt < count and not title_says(block.get('title'), attempt):
        return (labels or EN)['attempt'].format(n=attempt)
    return ''


# ---------------------------------------------------------------- HTML

TEXT_CSS = """
.parts { list-style: none; margin: 0; padding: 0; }
.part { display: flex; gap: 2.5mm; margin: 0 0 2.6mm; break-inside: avoid; }
.part .pn { min-width: 8mm; font-weight: 700; }
.part .pt { flex: 1; min-width: 0; }
.or-line { text-align: center; font-weight: 700; margin: 0 0 2.6mm; break-after: avoid; }
.part .pt p { margin: 0 0 1mm; }
.part .pt table { border-collapse: collapse; margin: 1mm 0; }
.part .pt td, .part .pt th { border: 1px solid #94a3b8; padding: 1mm 2mm; }
.part img.qpic { float: inline-end; max-width: 45mm; max-height: 35mm; margin-block: 0 1mm; margin-inline: 3mm 0; }
.opts { display: grid; gap: 1mm 4mm; margin-top: 1.2mm; }
.opts.c1 { grid-template-columns: 1fr; } .opts.c2 { grid-template-columns: 1fr 1fr; }
.opts.c4 { grid-template-columns: repeat(4, 1fr); }
.missing { display: inline-flex; align-items: center; justify-content: center; width: 30mm; height: 20mm;
           border: 1.2px dashed #cbd5e1; color: #94a3b8; font-size: 8pt; }
/* The rich editor wraps every option in a paragraph; keep option text on the line of its letter. */
.opt > div, .opt > p, .opt > div > p { display: inline; margin: 0; }
.opt img { display: block; max-width: 30mm; max-height: 22mm; margin-top: .8mm; }
.tf { white-space: nowrap; font-weight: 700; margin-inline-start: 4mm; }
.blank { display: inline-block; min-width: 28mm; border-bottom: 1.2px solid #1f2937; height: 1em; vertical-align: baseline; }
.lines { clear: both; padding-top: 1mm; }
.lines div { height: 8mm; border-bottom: 1px solid #94a3b8; }
.matching { width: 100%; border-collapse: collapse; }
.matching th { text-align: start; border-bottom: 1.5px solid #1f2937; padding: 1.2mm 2mm; }
.matching td { padding: 1.8mm 2mm; border-bottom: 1px solid #e2e8f0; vertical-align: top; width: 50%; }
.matching td b { display: inline-block; min-width: 6mm; }
.note { font-weight: 400; font-style: italic; color: #475569; font-size: 10pt; margin-inline-start: 2mm; }
h2.section { text-align: center; font: 700 13pt Georgia, "Times New Roman", serif; margin: 2mm 0 4mm;
             text-decoration: underline; break-after: avoid; }
"""


def _rich(value: Any) -> str:
    return sanitize_for_html(str(value or ''))


def _picture_img(store, ref, css_class='qpic') -> str:
    if not ref:
        return ''
    from .scene import Scene
    holder = Scene(1, 1)
    holder.picture(ref, 0, 0, 1, 1)
    kind, p = holder.items[0] if holder.items else (None, None)
    if kind != 'picture':
        # A picture drawn by code: inline SVG keeps it sharp.
        from .scene import to_svg
        from .makers import make
        drawn = make(ref) if isinstance(ref, dict) else None
        return f'<span class="{css_class}">{to_svg(drawn, store)}</span>' if drawn else ''
    uri = store.data_uri(p['name'])
    if not uri:
        # Same as a missing picture in an activity block: an empty named box, so the teacher sees it.
        return f'<span class="{css_class} missing">{escape(str(p["name"]))}</span>'
    return f'<img class="{css_class}" src="{escape(uri, quote=True)}" alt="">'


def _lines_html(count: int) -> str:
    return f'<div class="lines">{"<div></div>" * count}</div>' if count > 0 else ''


# ---------------------------------------------------------------- Word

def _plain(value: Any) -> str:
    return sanitize_for_docx(str(value or ''))


def _bottom_rule(paragraph) -> None:
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    p_pr = paragraph._p.get_or_add_pPr()
    borders = OxmlElement('w:pBdr')
    # Word joins paragraphs with the same borders into one box and draws only its outer edge, so a
    # run of answer lines needs the "between" line too, or only the last line shows.
    for side in ('bottom', 'between'):
        edge = OxmlElement(f'w:{side}')
        for key, value in (('w:val', 'single'), ('w:sz', '4'), ('w:space', '1'), ('w:color', '94A3B8')):
            edge.set(qn(key), value)
        borders.append(edge)
    p_pr.append(borders)


def _no_borders(table) -> None:
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    tbl_pr = table._tbl.tblPr
    borders = OxmlElement('w:tblBorders')
    for side in ('top', 'left', 'bottom', 'right', 'insideH', 'insideV'):
        element = OxmlElement(f'w:{side}')
        element.set(qn('w:val'), 'nil')
        borders.append(element)
    tbl_pr.append(borders)


def _part_paragraph(doc, label: str, text: str, right: str = '', width_mm=None):
    from docx.shared import Mm, Pt
    from .docx_renderer import CONTENT_WIDTH_MM, _right_tab
    paragraph = doc.add_paragraph()
    fmt = paragraph.paragraph_format
    # "(الف)" in Nastaliq is wider than "(iv)"; a label past the tab stop would push the text to the next one.
    indent = 13 if label in URDU_LETTERS else 9
    fmt.left_indent, fmt.first_line_indent = Mm(indent), Mm(-indent)
    fmt.space_after = Pt(3)
    fmt.tab_stops.add_tab_stop(Mm(indent))
    if right:
        _right_tab(paragraph, width_mm)
    run = paragraph.add_run(f'({label})\t')
    run.bold = True
    _add_lines(paragraph, text)
    if right:
        paragraph.add_run(f'\t{right}').bold = True
    return paragraph


def _add_lines(paragraph, text: str) -> None:
    """Each line of ``text`` as its own run, with a line break between. A paragraph break in the teacher's
    text is one break here, not a blank line (Nastaliq lines are tall already). Separate runs also let the
    Urdu pass mark each line's English on its own (docx_urdu keeps a run holding a break whole)."""
    lines = [line for line in re.sub(r'\n{2,}', '\n', text).split('\n')]
    underline = False
    for index, line in enumerate(lines):
        if index:
            paragraph.add_run().add_break()
        for piece in re.split(f'([{UNDERLINE_OPEN}{UNDERLINE_CLOSE}])', line):
            if piece in (UNDERLINE_OPEN, UNDERLINE_CLOSE):
                underline = piece == UNDERLINE_OPEN
                continue
            before = len(paragraph.runs)
            if has_marks(piece):
                add_text_with_math(paragraph, piece)
            elif piece:
                paragraph.add_run(piece)
            if underline:
                for run in paragraph.runs[before:]:
                    run.underline = True


_TABLE = re.compile(r'(<table>.*?</table>)', re.S)
_HTML_MATH = re.compile(re.escape(MATH_OPEN) + r'(.*?)' + re.escape(MATH_CLOSE), re.S)


def _rich_pieces(value: Any) -> List[tuple]:
    """Teacher HTML -> ('text', plain text) and ('table', rows of cell texts) in order, so a table in a
    question (a couplet set, a data table) becomes a real Word table instead of one run-on line."""
    pieces = []
    # sanitize_for_html has already turned each equation into <span class="math">LaTeX</span>; mark those for
    # Word here, or the Word pass would print the LaTeX as text.
    marked = _HTML_MATH.sub(lambda m: f'{MATH_MARK_OPEN}{m.group(1)}{MATH_MARK_CLOSE}', sanitize_for_html(str(value or '')))
    for part in _TABLE.split(marked):
        if part.startswith('<table>'):
            rows = [[sanitize_for_docx_runs(cell) for cell in re.findall(r'<t[dh]>(.*?)</t[dh]>', row, re.S)]
                    for row in re.findall(r'<tr>(.*?)</tr>', part, re.S)]
            rows = [row for row in rows if row]
            if rows:
                pieces.append(('table', rows))
        else:
            text = sanitize_for_docx_runs(part)
            if text:
                pieces.append(('text', text))
    return pieces


def _rich_part(doc, label: str, value: Any, right: str = '', width_mm=None) -> None:
    """A numbered part whose text may hold paragraphs and tables."""
    from docx.shared import Mm, Pt
    pieces = _rich_pieces(value)
    first = pieces.pop(0)[1] if pieces and pieces[0][0] == 'text' else ''
    _part_paragraph(doc, label, first, right, width_mm)
    indent = 13 if label in URDU_LETTERS else 9
    for kind, content in pieces:
        if kind == 'text':
            paragraph = doc.add_paragraph()
            paragraph.paragraph_format.left_indent = Mm(indent)
            paragraph.paragraph_format.space_after = Pt(3)
            _add_lines(paragraph, content)
            continue
        table = doc.add_table(rows=len(content), cols=max(len(row) for row in content))
        table.style = 'Table Grid'
        for r, row in enumerate(content):
            for c, cell_text in enumerate(row):
                _add_lines(table.cell(r, c).paragraphs[0], cell_text)


def _picture_png(store, ref):
    """PNG bytes for a picture reference, for Word."""
    import io
    from .scene import Scene, to_png
    if not ref:
        return None
    holder = Scene(100, 100)
    holder.picture(ref, 0, 0, 100, 100)
    if not holder.items:
        return None
    if holder.items[0][0] == 'picture' and store.png_image(holder.items[0][1]['name']) is None:
        return None
    return io.BytesIO(to_png(holder, store, scale=3))


def has_math(document: Dict[str, Any]) -> bool:
    """Whether any question text holds an equation, so the page only loads KaTeX when it needs it."""
    for block in document.get('blocks') or []:
        data = str(block.get('data') or '') if isinstance(block, dict) else ''
        if 'katex' in data or 'inlineMath' in data:
            return True
    return False

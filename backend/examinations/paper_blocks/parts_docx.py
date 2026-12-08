"""Parts questions in the Word file. Text, tables, lines and options stay editable Word text; drawn parts
(shapes, made pictures, copybook lines, grids) go in as pictures from the same scenes as the PDF (user decision 3).
Layout parts become Word tables: a row is a borderless table, a table part a grid, a card or frame a boxed cell.
Built-in activity designs still in their exact shape are one picture, exactly as today.
"""
import io
from typing import Any, Dict, List

from ..html_sanitize import sanitize_for_docx, sanitize_for_docx_runs
from . import parts_scenes
from .parts import list_items, table_cells
from .parts_html import true_size, DRAWING_HEIGHTS_MM, Ctx, column_key, entries_of, option_columns, option_key, printed_columns, printed_words
from .scene import to_png
from .text_blocks import BLANK, _add_lines, _bottom_rule, _no_borders, _part_paragraph, _picture_png, _rich_pieces, part_label

CONTENT_MM = 174
MM_PER_UNIT = CONTENT_MM / parts_scenes.W
PICTURE_HEIGHTS_MM = {'s': 12, 'm': 20, 'l': 28, 'xl': 42}
BLANKS = {'line': '____________', 'dotted': '..................', 'box': '[            ]'}


def _picture_run(container, stream, **size) -> None:
    paragraph = container.add_paragraph()
    paragraph.add_run().add_picture(stream, **size)


def _scene(container, scene, ctx: Ctx) -> None:
    from docx.shared import Mm
    if scene is None:
        return
    if ctx.rtl:
        scene = scene.mirrored()
    width = min(_width(ctx), scene.width * MM_PER_UNIT * _width(ctx) / CONTENT_MM)
    _picture_run(container, io.BytesIO(to_png(scene, ctx.store)), width=Mm(width))


def _width(ctx: Ctx) -> float:
    """The width the question is written in: the page, or half of it beside another question."""
    return ctx.width_mm or CONTENT_MM


def _rich(container, value: Any) -> None:
    for kind, content in _rich_pieces(value):
        if kind == 'text':
            _add_lines(container.add_paragraph(), content)
            continue
        table = container.add_table(rows=len(content), cols=max(len(row) for row in content))
        table.style = 'Table Grid'
        for r, row in enumerate(content):
            for c, text in enumerate(row):
                _add_lines(table.cell(r, c).paragraphs[0], text)


def render_parts_docx(container, parts: List[Any], ctx: Ctx) -> None:
    for part in parts or []:
        if isinstance(part, dict):
            render_part_docx(container, part, ctx)


def render_part_docx(container, part: Dict[str, Any], ctx: Ctx) -> None:
    renderer = RENDERERS.get(part.get('kind'))
    if renderer:
        renderer(container, part, ctx)


def _first_text(parts: List[Dict[str, Any]]):
    for index, part in enumerate(parts):
        if part.get('kind') in ('text', 'blanks'):
            return index
    return None


def _blanked(part: Dict[str, Any]) -> str:
    gap = BLANKS.get(part.get('blank_style') or 'line', BLANKS['line'])
    text, found = BLANK.subn(gap, sanitize_for_docx_runs(str(part.get('text') or '')))
    return text if found else f'{text} {gap}'


# ---------------------------------------------------------------- layout

def _list(container, part, ctx) -> None:
    rows = list_items(part)
    if parts_scenes.is_drawn_list(part):
        _scene(container, parts_scenes.drawn_list_scene([resolved for _item, resolved in rows]), ctx)
        return
    style = part.get('numbering') or 'roman'
    for index, (_item, resolved) in enumerate(rows, start=1):
        right = ''
        if resolved and resolved[-1].get('kind') == 'true_false':
            right = ctx.labels['true_false']
            resolved = resolved[:-1]
        if index > 1 and part.get('or_between') is True:
            _or_line(container, ctx)
        if style == 'none':
            render_parts_docx(container, resolved, ctx)
            continue
        label = part_label(index, style, ctx.labels)
        if resolved and resolved[0].get('kind') == 'row' and not parts_scenes.is_shape_row(resolved[0]):
            _labelled_row(container, label, resolved[0], ctx, right)
            render_parts_docx(container, resolved[1:], ctx)
            continue
        first = _first_text(resolved)
        if first is None:
            _part_paragraph(container, label, '', right, ctx.width_mm)
            render_parts_docx(container, resolved, ctx)
            continue
        lead = resolved[first]
        if lead.get('kind') == 'blanks':
            _part_paragraph(container, label, _blanked(lead), right, ctx.width_mm)
        else:
            from .text_blocks import _rich_part
            _rich_part(container, label, lead.get('text'), right, ctx.width_mm)
        render_parts_docx(container, resolved[:first] + resolved[first + 1:], ctx)


def _or_line(container, ctx: Ctx) -> None:
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    paragraph = container.add_paragraph()
    paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
    paragraph.paragraph_format.keep_with_next = True
    paragraph.add_run(ctx.labels.get('or', 'OR')).bold = True


def _labelled_row(container, label: str, row: Dict[str, Any], ctx: Ctx, right: str) -> None:
    """A numbered part that starts with a row (text with a box beside it): the label goes in a first narrow
    column, so it stays on the line of the text."""
    from docx.shared import Mm
    children = [c for c in row.get('children') or [] if isinstance(c, dict)]
    table = _grid_table(container, 1, len(children) + 1 + (1 if right else 0), borders=False)
    table.autofit = False
    first = table.cell(0, 0)
    first.width = Mm(9)
    first.paragraphs[0].add_run(f'({label})').bold = True
    for index, child in enumerate(children, start=1):
        cell = table.cell(0, index)
        if isinstance(child.get('width'), int):
            cell.width = Mm((_width(ctx) - 9) * child['width'] / 100)
        render_part_docx(cell, child, ctx)
        _drop_empty_first(cell)
    if right:
        table.cell(0, len(children) + 1).paragraphs[0].add_run(right).bold = True


def _grid_table(container, rows: int, cols: int, borders: bool):
    from docx.oxml import OxmlElement
    table = container.add_table(rows=rows, cols=cols)
    if borders:
        table.style = 'Table Grid'
    else:
        _no_borders(table)
    # A row holding a picture is never cut in two by a page break.
    for row in table.rows:
        row._tr.get_or_add_trPr().append(OxmlElement('w:cantSplit'))
    return table


def _row(container, part, ctx) -> None:
    children = [c for c in part.get('children') or [] if isinstance(c, dict)]
    if not children:
        return
    if parts_scenes.is_shape_row(part):
        if part.get('arrange') == 'path':
            _scene(container, parts_scenes.path_row_scene(part), ctx)
            return
        _scene(container, parts_scenes.shape_row_scene(children, part.get('per_row'), bool(part.get('centre_last'))), ctx)
        return
    per_row = part.get('per_row') if isinstance(part.get('per_row'), int) and not isinstance(part.get('per_row'), bool) else len(children)
    per_row = max(1, min(per_row, len(children)))
    lines = (len(children) + per_row - 1) // per_row
    table = _grid_table(container, lines, per_row, borders=False)
    for index, child in enumerate(children):
        cell = table.cell(index // per_row, index % per_row)
        render_part_docx(cell, child, ctx)
        _drop_empty_first(cell)


def _drop_empty_first(cell) -> None:
    """A new Word cell starts with an empty paragraph; once something is in the cell it only adds a blank line."""
    paragraphs = cell.paragraphs
    if len(cell._tc) > 2 and paragraphs and not paragraphs[0].text and not paragraphs[0]._p.xpath('.//w:drawing'):
        paragraphs[0]._p.getparent().remove(paragraphs[0]._p)


def _columns(container, part, ctx) -> None:
    columns = [c if isinstance(c, list) else [] for c in part.get('columns') or []]
    if not columns:
        return
    order = printed_columns(part, ctx.block)
    keyed = part.get('keys') == 'number_letter'
    headings = [h for h in part.get('headings') or [] if isinstance(h, str)]
    if not headings and keyed:
        headings = [ctx.labels['column_a'], ctx.labels['column_b']][:len(columns)]
    box = list(part.get('box') or []) + ['none'] * 3
    rows = max(len(c) for c in columns)
    table = _grid_table(container, rows + (1 if headings else 0), len(columns), borders=keyed or any(b != 'none' for b in box[:len(columns)]))
    offset = 0
    if headings:
        for c, heading in enumerate((headings + [''] * len(columns))[:len(columns)]):
            table.cell(0, c).paragraphs[0].add_run(heading).bold = True
        offset = 1
    for r in range(rows):
        for c, column in enumerate(columns):
            if r >= len(order[c]):
                continue
            cell = table.cell(r + offset, c)
            entry = column[order[c][r]]
            paragraph = cell.paragraphs[0]
            if keyed:
                paragraph.add_run(f'{column_key(c, r, ctx.labels)}. ').bold = True
            if part.get('dots') and c > 0:
                paragraph.add_run('•  ')
            if isinstance(entry, dict) and entry.get('kind') == 'text':
                _add_lines(paragraph, sanitize_for_docx_runs(str(entry.get('text') or '')).strip())
            elif isinstance(entry, dict):
                render_part_docx(cell, entry, ctx)
            if part.get('dots') and c < len(columns) - 1:
                cell.paragraphs[-1].add_run('  •')


def _table(container, part, ctx) -> None:
    from docx.shared import Mm, Pt
    rows = table_cells(part)
    if not rows:
        return
    cols = max(len(r) for r in rows)
    border = part.get('border') or 'all'
    table = _grid_table(container, len(rows), cols, borders=border != 'none')
    widths = [w for w in part.get('widths') or [] if isinstance(w, int)]
    for r, row in enumerate(rows):
        for c, cell_value in enumerate(row):
            cell = table.cell(r, c)
            if widths and c < len(widths):
                cell.width = Mm(_width(ctx) * widths[c] / 100)
            parts = (cell_value or {}).get('parts') if isinstance(cell_value, dict) else None
            if parts:
                render_parts_docx(cell, parts, ctx)
                _drop_empty_first(cell)
            else:
                cell.paragraphs[0].paragraph_format.space_before = Pt(10)
            if r == 0 and part.get('heading_row'):
                for paragraph in cell.paragraphs:
                    for run in paragraph.runs:
                        run.bold = True


def _boxed(container, children_or_sections: List[List[Any]], ctx, borders: bool) -> None:
    table = _grid_table(container, len(children_or_sections), 1, borders=borders)
    for index, parts in enumerate(children_or_sections):
        cell = table.cell(index, 0)
        render_parts_docx(cell, parts, ctx)
        _drop_empty_first(cell)


def _card(container, part, ctx) -> None:
    sections = [s for s in part.get('sections') or [] if isinstance(s, list)]
    if sections:
        _boxed(container, sections, ctx, borders=True)


def _frame(container, part, ctx) -> None:
    from docx.shared import Pt
    children = part.get('children') or []
    if (part.get('style') or 'solid') == 'none':
        render_parts_docx(container, children, ctx)
        if isinstance(part.get('height'), int) and not children:
            # Blank space to work in.
            container.add_paragraph().paragraph_format.space_after = Pt(part['height'] * MM_PER_UNIT * 2.83)
        return
    table = _grid_table(container, 1, 1, borders=True)
    cell = table.cell(0, 0)
    if part.get('label'):
        cell.paragraphs[0].add_run(str(part['label'])).italic = True
    render_parts_docx(cell, children, ctx)
    if isinstance(part.get('height'), int) and not children:
        cell.paragraphs[0].paragraph_format.space_after = Pt(part['height'] * MM_PER_UNIT * 2.83)


# ---------------------------------------------------------------- content and answers

def _text(container, part, ctx) -> None:
    _rich(container, part.get('text'))


def _blanks(container, part, ctx) -> None:
    _add_lines(container.add_paragraph(), _blanked(part))


def _drawn(container, part, ctx) -> None:
    _scene(container, parts_scenes.part_scene(part), ctx)


def _picture(container, part, ctx) -> None:
    from docx.shared import Mm
    if true_size(part.get('picture')):
        from .makers import make
        scene = make(part['picture'])
        _picture_run(container, io.BytesIO(to_png(scene, ctx.store, scale=4)), width=Mm(scene.width * MM_PER_UNIT))
        return
    stream = _picture_png(ctx.store, part.get('picture'))
    if stream is None:
        return
    size = part.get('size') or 'm'
    if part.get('place') == 'beside':
        _picture_run(container, stream, width=Mm(35))
    elif size == 'full':
        _picture_run(container, stream, width=Mm(_width(ctx) - 10))
    else:
        _picture_run(container, stream, height=Mm(PICTURE_HEIGHTS_MM.get(size, 20)))


def _writing(container, part, ctx) -> None:
    from docx.shared import Mm, Pt
    if part.get('style') in ('band', 'grid'):
        _drawn(container, part, ctx)
        return
    lines = part.get('lines') if isinstance(part.get('lines'), int) else 2
    for _ in range(lines):
        line = container.add_paragraph()
        line.paragraph_format.left_indent = Mm(9)
        line.paragraph_format.space_before = Pt(10)
        line.paragraph_format.space_after = Pt(0)
        _bottom_rule(line)


def _answer_box(container, part, ctx) -> None:
    from docx.shared import Mm, Pt
    width = {'s': 10, 'm': 15, 'l': 32}.get(part.get('size') or 'm', 15)
    table = _grid_table(container, 1, 1, borders=True)
    cell = table.cell(0, 0)
    cell.width = Mm(width)
    table.autofit = False
    cell.paragraphs[0].paragraph_format.space_before = Pt(8)


def _answer_line(container, part, ctx) -> None:
    length = {'short': 12, 'medium': 28, 'full': 60}.get(part.get('length') or 'medium', 28)
    container.add_paragraph(('.' if part.get('style') == 'dotted' else '_') * length)


def _options(container, part, ctx) -> None:
    from docx.shared import Mm, Pt
    options = [o if isinstance(o, dict) else {'text': o} for o in part.get('options') or []][:6]
    if not options:
        return
    style = part.get('style') or 'plain'
    if style == 'inline':
        sep = '، ' if ctx.rtl else ' / '
        _add_lines(container.add_paragraph(), sep.join(sanitize_for_docx_runs(str(o.get('text') or '')).strip() for o in options))
        return
    columns = len(options) if style == 'boxed' else option_columns(part, options)
    rows = (len(options) + columns - 1) // columns
    table = _grid_table(container, rows, columns, borders=style == 'boxed')
    for i, option in enumerate(options):
        paragraph = table.cell(i // columns, i % columns).paragraphs[0]
        paragraph.paragraph_format.space_after = Pt(1)
        if style != 'boxed' and i % columns == 0:
            paragraph.paragraph_format.left_indent = Mm(9)  # under the question text, as today's multiple choice
        key = option_key(i, part, ctx.labels)
        if style == 'tick':
            paragraph.add_run('☐ ')
        elif style == 'bubble':
            paragraph.add_run(f'( {key or i + 1} ) ')
        elif key:
            paragraph.add_run(f'{key}. ').bold = True
        _add_lines(paragraph, sanitize_for_docx_runs(str(option.get('text') or '')).strip())
        picture = _picture_png(ctx.store, option.get('picture'))
        if picture:
            paragraph.add_run().add_picture(picture, width=Mm(22))


def _true_false(container, part, ctx) -> None:
    container.add_paragraph().add_run(ctx.labels['true_false']).bold = True


# ---------------------------------------------------------------- Wave 2 (Phase 5, batch 5a)

def _box(container, borders: bool = True):
    """One boxed cell: a passage, a word bank, a drawing box."""
    table = _grid_table(container, 1, 1, borders=borders)
    return table.cell(0, 0)


def _entry_docx(cell, entry: Dict[str, Any], ctx: Ctx, lead: str = '', trail: str = '') -> None:
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.shared import Mm
    picture = _picture_png(ctx.store, entry.get('picture')) if entry.get('picture') else None
    paragraph = cell.paragraphs[0] if not cell.paragraphs[0].text else cell.add_paragraph()
    if picture:
        paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
        paragraph.add_run().add_picture(picture, height=Mm(16))
        paragraph = cell.add_paragraph()
    paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER if not lead else None
    text = str(entry.get('text') or '').strip()
    paragraph.add_run(f'{lead}{text}{trail}')


def _entries_table(container, entries, per_row, ctx: Ctx, lead: str = '', trail: str = '') -> None:
    if not entries:
        return
    per_row = per_row if isinstance(per_row, int) and not isinstance(per_row, bool) else min(len(entries), 6)
    lines = (len(entries) + per_row - 1) // per_row
    table = _grid_table(container, lines, per_row, borders=False)
    for index, entry in enumerate(entries):
        _entry_docx(table.cell(index // per_row, index % per_row), entry, ctx, lead, trail)


def _passage(container, part, ctx) -> None:
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.shared import Mm
    cell = _box(container, borders=(part.get('style') or 'rounded') != 'none')
    first = cell.paragraphs[0]
    if part.get('title'):
        first.alignment = WD_ALIGN_PARAGRAPH.CENTER
        first.add_run(str(part['title'])).bold = True
    number = 0
    for kind, content in _rich_pieces(part.get('text')):
        if kind != 'text':
            continue
        for line in content.split('\n'):
            if not line.strip():
                continue
            number += 1
            paragraph = cell.add_paragraph()
            if part.get('line_numbers'):
                paragraph.add_run(f'{number}\t')
            _add_lines(paragraph, line)
    picture = _picture_png(ctx.store, part.get('picture')) if part.get('picture') else None
    if picture:
        cell.add_paragraph().add_run().add_picture(picture, height=Mm(35))
    _drop_empty_first(cell)


def _word_bank(container, part, ctx) -> None:
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    cell = _box(container, borders=(part.get('style') or 'dashed') != 'none')
    title = str(part.get('title') or '').strip() or ctx.labels['word_bank']
    cell.paragraphs[0].add_run(title).italic = True
    words = cell.add_paragraph()
    words.alignment = WD_ALIGN_PARAGRAPH.CENTER
    words.add_run('      '.join(printed_words(part, ctx.block, 'words'))).bold = True


def _tiles(container, part, ctx) -> None:
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    tiles = printed_words(part, ctx.block, 'tiles')
    if not tiles:
        return
    if part.get('style') == 'join':
        container.add_paragraph(' + '.join(f'[ {t} ]' for t in tiles) + ' = ____________')
        return
    table = _grid_table(container, 1, len(tiles), borders=True)
    for index, tile in enumerate(tiles):
        paragraph = table.cell(0, index).paragraphs[0]
        paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
        paragraph.add_run(tile)


def _mark_items(container, part, ctx) -> None:
    _entries_table(container, entries_of(part), part.get('per_row'), ctx,
                   trail='  ☐' if part.get('action') == 'tick' else '')


def _ordering(container, part, ctx) -> None:
    entries = entries_of(part)
    if part.get('layout') == 'below':
        _entries_table(container, entries, part.get('per_row'), ctx, trail='\n[      ]')
        return
    if any(e.get('picture') for e in entries) or isinstance(part.get('per_row'), int):
        _entries_table(container, entries, part.get('per_row'), ctx, lead='[      ]  ')
        return
    for entry in entries:
        container.add_paragraph(f'[      ]  {str(entry.get("text") or "").strip()}')


def _drawing(container, part, ctx) -> None:
    from docx.shared import Mm, Pt
    cell = _box(container, borders=(part.get('style') or 'solid') != 'none')
    height = DRAWING_HEIGHTS_MM.get(part.get('height') or 'm', 70)
    if part.get('label'):
        cell.paragraphs[0].add_run(str(part['label'])).italic = True
    picture = _picture_png(ctx.store, part.get('picture')) if part.get('picture') else None
    used = 6
    if picture:
        cell.add_paragraph().add_run().add_picture(picture, height=Mm(min(height - 10, 45)))
        used += min(height - 10, 45)
    cell.paragraphs[-1].paragraph_format.space_after = Pt(max(0, height - used) * 2.83)


def _sort_groups(container, part, ctx) -> None:
    groups = [str(g) for g in part.get('groups') or []]
    lines = part.get('lines') if isinstance(part.get('lines'), int) else 4
    _entries_table(container, entries_of(part), None, ctx)
    if not groups:
        return
    table = _grid_table(container, 2, len(groups), borders=True)
    for index, group in enumerate(groups):
        table.cell(0, index).paragraphs[0].add_run(group).bold = True
        cell = table.cell(1, index)
        for line in range(lines):
            paragraph = cell.paragraphs[0] if line == 0 else cell.add_paragraph()
            from docx.shared import Pt
            paragraph.paragraph_format.space_before = Pt(10)
            _bottom_rule(paragraph)


def _legend(container, part, ctx) -> None:
    from docx.shared import Mm
    rows = [r for r in part.get('rows') or [] if isinstance(r, dict)]
    title = str(part.get('title') or '').strip() or ctx.labels['key']
    table = _grid_table(container, len(rows) + 1, 2, borders=(part.get('style') or 'solid') != 'none')
    head = table.cell(0, 0).merge(table.cell(0, 1))
    head.paragraphs[0].add_run(title).bold = True
    for index, row in enumerate(rows, start=1):
        picture = _picture_png(ctx.store, row.get('picture')) if row.get('picture') else None
        if picture:
            table.cell(index, 0).paragraphs[0].add_run().add_picture(picture, height=Mm(9))
        table.cell(index, 1).paragraphs[0].add_run(f'= {str(row.get("text") or "")}')


def _word_search(container, part, ctx) -> None:
    _drawn(container, part, ctx)
    words = [str(w).strip() for w in part.get('words') or [] if str(w).strip()]
    if words:
        container.add_paragraph('     '.join(words))


def _crossword(container, part, ctx) -> None:
    from .parts_puzzles import crossword_clues
    _drawn(container, part, ctx)
    clues = crossword_clues(part)
    for name in ('across', 'down'):
        if not clues[name]:
            continue
        container.add_paragraph().add_run(ctx.labels[name]).bold = True
        for number, text in clues[name]:
            container.add_paragraph(f'{number}. {text}')


def _cut_strip(container, part, ctx) -> None:
    from .parts_html import cut_order
    pieces = [p if isinstance(p, dict) else {'text': str(p)} for p in part.get('pieces') or []]
    if not pieces:
        return
    labels = [str(x) for x in part.get('labels') or []]
    boxes = _grid_table(container, 1, len(pieces), borders=True)
    for index in range(len(pieces)):
        cell = boxes.cell(0, index)
        cell.paragraphs[0].add_run(ctx.labels['paste']).italic = True
        for _blank in range(3):
            cell.add_paragraph('')
        if index < len(labels):
            cell.add_paragraph().add_run(labels[index]).bold = True
    container.add_paragraph('✂ - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - ' + ctx.labels['cut'])
    _entries_table(container, [pieces[i] for i in cut_order(part, ctx.block)], len(pieces), ctx)


RENDERERS = {
    'list': _list, 'row': _row, 'columns': _columns, 'table': _table, 'card': _card, 'frame': _frame,
    'text': _text, 'blanks': _blanks, 'shape_label': _drawn, 'outline': _drawn, 'letter_rows': _drawn,
    'picture': _picture, 'picture_repeat': _drawn, 'compare': _drawn, 'decoration': _drawn,
    'writing': _writing, 'answer_box': _answer_box, 'answer_line': _answer_line, 'options': _options,
    'true_false': _true_false,
    'passage': _passage, 'word_bank': _word_bank, 'tiles': _tiles, 'mark_items': _mark_items, 'ordering': _ordering,
    'drawing': _drawing, 'sort_groups': _sort_groups,
    'trace': _drawn, 'label_picture': _drawn, 'column_sum': _drawn, 'long_division': _drawn,
    'legend': _legend, 'venn': _drawn, 'flow': _drawn, 'timeline': _drawn, 'mind_map': _drawn,
    'number_bond': _drawn, 'bar_model': _drawn, 'graph': _drawn,
    'word_search': _word_search, 'crossword': _crossword, 'cut_strip': _cut_strip,
}


def render_block_docx(doc, block: Dict[str, Any], store, labels: Dict[str, str], rtl: bool, width_mm=None) -> bool:
    """Writes a parts question's body. Returns False for a built-in oral design, which the caller writes the way
    oral questions are written today."""
    from .designs import to_old_block
    from .docx_renderer import CONTENT_WIDTH_MM
    from .layouts import SCENE_WIDTH, build_scene
    from docx.shared import Mm
    old = to_old_block(block)
    if old is not None:
        if old['type'] == 'oral':
            return False
        scene = build_scene(old, rtl)
        if scene is not None:
            # A cell has no add_picture; a run in a new paragraph works on the page and in a cell alike.
            _picture_run(doc, io.BytesIO(to_png(scene, store)), width=Mm((width_mm or CONTENT_WIDTH_MM) * scene.width / SCENE_WIDTH))
            return True
    render_parts_docx(doc, (block.get('data') or {}).get('parts') or [], Ctx(block, store, labels, rtl, width_mm))
    return True

"""The answer key of a parts question: every saved answer, in print order, numbered like the paper.

- Numbered parts: one line per part, holding that part's answers (the correct option, true / false, the blanks
  filled in, a model answer, a box's answer). A box with no saved answer next to pictures to count takes the count.
- Columns to match: one line per saved match, with the letter the matched entry is printed with.
- Tables: one line per cell with an answer. Shapes with answers: one line listing them.
- A big outline letter with circles around it (find and colour): how many circles hold the letter.
- A part that holds answers but has none saved prints "No answer saved"; a question with nothing to answer prints
  "Marked by the teacher".
"""
from html import escape
from typing import Any, Dict, List

from ..html_sanitize import sanitize_for_docx, sanitize_for_docx_math, sanitize_for_html
from .parts import list_items, walk
from .parts_html import column_key, entries_of, option_key, printed_columns
from .text_blocks import part_label

FIND_COLOUR_MAX = 20


def _line(label, html, text, missing=False):
    from .answer_key import KeyLine
    return KeyLine(label, html, text, missing)


def _missing(label, words):
    from .answer_key import _missing as missing
    return missing(label, words)


def _filled(text: str, answers: List[str], wrap) -> str:
    from .answer_key import _filled as filled
    return filled(text, answers, wrap)


def _part_answers(parts: List[Dict[str, Any]], labels, words):
    """(html pieces, text pieces, whether anything here holds an answer) for one numbered part."""
    html, text, answerable = [], [], False
    resolved = list(walk(parts))
    counts = [p.get('count') for p in resolved if p.get('kind') == 'picture_repeat' and isinstance(p.get('count'), int)]
    for part in resolved:
        kind = part.get('kind')
        if kind == 'options':
            answerable = True
            options = [o if isinstance(o, dict) else {'text': o} for o in part.get('options') or []]
            for index in part.get('answer') or []:
                if isinstance(index, int) and 0 <= index < len(options):
                    key = option_key(index, part, labels)
                    rich = sanitize_for_html(str(options[index].get('text') or ''))
                    plain = sanitize_for_docx_math(str(options[index].get('text') or ''))
                    html.append(f'<b>{escape(key)}.</b> {rich}' if key else rich)
                    text.append(f'{key}. {plain}'.strip() if key else plain)
        elif kind == 'true_false':
            answerable = True
            if part.get('answer') in ('TRUE', 'FALSE'):
                word = words['true' if part['answer'] == 'TRUE' else 'false']
                html.append(f'<b>{escape(word)}</b>')
                text.append(word)
        elif kind == 'blanks':
            answerable = True
            answers = [str(a).strip() for a in part.get('answers') or [] if str(a).strip()]
            if answers:
                html.append(_filled(sanitize_for_html(str(part.get('text') or '')), answers,
                                    lambda a: f'<b class="ans">{escape(a)}</b>'))
                text.append(_filled(sanitize_for_docx_math(str(part.get('text') or '')), answers, lambda a: f'[{a}]'))
        elif kind == 'writing':
            if part.get('style') == 'grid' and part.get('answers'):
                answerable = True
                cells = sorted(part['answers'].items(), key=lambda kv: [int(b) for b in kv[0].split(',')])
                joined = ', '.join(str(v) for _k, v in cells)
                html.append(escape(joined))
                text.append(joined)
            elif part.get('style') in ('lines', 'dotted_lines'):
                answerable = True
                if sanitize_for_docx(str(part.get('answer') or '')).strip():
                    html.append(sanitize_for_html(str(part['answer'])))
                    text.append(sanitize_for_docx_math(str(part['answer'])))
        elif kind in ('answer_box', 'answer_line'):
            answerable = True
            value = str(part.get('answer') or '').strip()
            if not value and kind == 'answer_box' and counts:
                value = str(counts.pop(0))
            if value:
                html.append(sanitize_for_html(value) if kind == 'answer_line' else escape(value))
                text.append(sanitize_for_docx_math(value) if kind == 'answer_line' else value)
        elif kind == 'shape_label' and part.get('answer'):
            answerable = True
            html.append(escape(str(part['answer'])))
            text.append(str(part['answer']))
        elif kind == 'tiles':
            answerable = True
            if str(part.get('answer') or '').strip():
                html.append(escape(str(part['answer']).strip()))
                text.append(str(part['answer']).strip())
        elif kind in ('column_sum', 'long_division'):
            answerable = True
            from .parts_scenes import worked_division, worked_sum
            value = str(part.get('answer') or '').strip() or (worked_sum(part) if kind == 'column_sum' else worked_division(part))
            if value:
                html.append(escape(value))
                text.append(value)
        elif kind == 'label_picture':
            answerable = True
            from .parts_scenes import pointer_order
            pointers = [p if isinstance(p, dict) else {} for p in part.get('pointers') or []]
            named = [f'{n}. {str(pointers[i].get("answer")).strip()}' for n, i in enumerate(pointer_order(part), start=1)
                     if str(pointers[i].get('answer') or '').strip()]
            if named:
                html.append(escape(', '.join(named)))
                text.append(', '.join(named))
        elif kind in ('number_bond', 'bar_model'):
            answerable = True
            from .parts_maths import worked_bar, worked_bond
            value = str(part.get('answer') or '').strip() or (worked_bond(part) if kind == 'number_bond' else worked_bar(part))
            if value:
                html.append(escape(value))
                text.append(value)
        elif kind in ('word_search', 'crossword'):
            answerable = True
            from . import parts_puzzles
            value = (parts_puzzles.crossword_answer(part, labels) if kind == 'crossword'
                     else parts_puzzles.word_search_answer(part))
            if value:
                html.append(_puzzle_html(part, labels) + escape(value))
                text.append(value)
        elif kind == 'cut_strip':
            answerable = True
            pieces = [p if isinstance(p, dict) else {'text': str(p)} for p in part.get('pieces') or []]
            if pieces:
                value = ', '.join(f'{n}. {_entry_name(p)}' for n, p in enumerate(pieces, start=1))
                html.append(escape(value))
                text.append(value)
        elif kind == 'graph':
            from .parts_maths import graph_answer
            found = graph_answer(part)
            if found is None:
                continue
            answerable = True
            if found:
                html.append(escape(found))
                text.append(found)
        elif kind in ('venn', 'flow', 'timeline', 'mind_map'):
            found = _diagram_answer(part, labels)
            if found is None:
                continue
            answerable = True
            if found:
                html.append(escape(found))
                text.append(found)
        elif kind in ('mark_items', 'ordering', 'sort_groups'):
            answerable = True
            found = _entries_answer(part)
            if found:
                html.append(escape(found))
                text.append(found)
    return html, text, answerable


def _puzzle_html(part: Dict[str, Any], labels) -> str:
    """The solved grid for the answer key on the page (words ringed, crossword filled in); Word gets the text."""
    from .parts_html import MM_PER_UNIT
    from .parts_puzzles import SCENES
    from .scene import to_svg
    from .urdu import LABELS
    scene = SCENES[part['kind']](part, solution=True)
    if labels.get('key') == LABELS['ur']['key']:
        scene = scene.mirrored()
    width = min(120.0, scene.width * MM_PER_UNIT)
    return f'<span style="display:block;width:{width:.1f}mm;margin:1mm 0 2mm">{to_svg(scene, None)}</span>'


def _diagram_answer(part: Dict[str, Any], labels):
    """The answer of a Wave 3 diagram: '' while it is not saved, None when the diagram asks the child nothing (every
    box filled in, no items to sort)."""
    from . import parts_diagrams as d
    kind = part.get('kind')
    if kind == 'venn':
        entries = d._dicts(part.get('entries'))
        if not any(not e.get('given') for e in entries):
            return None
        return d.venn_answer(part, labels.get('outside', 'Outside'))
    if kind == 'timeline':
        events = d._dicts(part.get('events'))
        blank = lambda e: e.get('blank') in ('date', 'text')
        if not any(blank(e) for e in events):
            return None
        return d.blanks_answer(events, blank, lambda e: str(e.get(e.get('blank')) or '').strip())
    items = d._dicts(part.get('steps' if kind == 'flow' else 'branches'))
    if not any(i.get('blank') for i in items):
        return None
    return d.blanks_answer(items, lambda i: i.get('blank'), lambda i: str(i.get('text') or '').strip())


def _entry_name(entry: Dict[str, Any]) -> str:
    text = str(entry.get('text') or '').strip()
    if text:
        return text
    picture = entry.get('picture')
    return picture if isinstance(picture, str) and picture else '(picture)'


def _entries_answer(part: Dict[str, Any]) -> str:
    """Items to mark: the right ones. Put in order: the items in their right order. Sort into groups: each group with
    its items. '' while the answer is not (fully) saved."""
    entries = entries_of(part)
    answer = [a for a in part.get('answer') or [] if isinstance(a, int) and not isinstance(a, bool)]
    kind = part.get('kind')
    if kind == 'mark_items':
        return ', '.join(_entry_name(entries[i]) for i in sorted(set(answer)) if 0 <= i < len(entries))
    if not entries or len(answer) < len(entries):
        return ''
    if kind == 'ordering':
        placed = sorted(range(len(entries)), key=lambda i: answer[i])
        return ' → '.join(f'{answer[i]}. {_entry_name(entries[i])}' for i in placed)
    groups = [str(g) for g in part.get('groups') or []]
    return '; '.join(f'{g}: ' + ', '.join(_entry_name(entries[i]) for i in range(len(entries)) if answer[i] == index)
                     for index, g in enumerate(groups))


def _entry_text(entry: Any) -> str:
    if not isinstance(entry, dict):
        return ''
    if entry.get('kind') == 'picture':
        return entry['picture'] if isinstance(entry.get('picture'), str) else '(picture)'
    return sanitize_for_docx(str(entry.get('text') or '')).strip()


def _columns_lines(block, part, labels, words) -> List[Any]:
    columns = [c if isinstance(c, list) else [] for c in part.get('columns') or []]
    order = printed_columns(part, block)
    lines = []
    for link in part.get('answer') or []:
        try:
            (c1, r1), (c2, r2) = link
            first, second = columns[c1][r1], columns[c2][r2]
        except (TypeError, ValueError, IndexError):
            continue
        a, b = _entry_text(first), _entry_text(second)
        printed = order[c2].index(r2) if r2 in order[c2] else r2
        letter = column_key(c2, printed, labels)
        label = str(r1 + 1) if c1 == 0 else ''
        lines.append(_line(label, f'{escape(a)} → <b>{escape(letter)}.</b> {escape(b)}', f'{a} → {letter}. {b}'))
    return lines


def parts_key_lines(block: Dict[str, Any], labels, words) -> List[Any]:
    parts = [p for p in (block.get('data') or {}).get('parts') or [] if isinstance(p, dict)]
    lines: List[Any] = []
    for part in parts:
        kind = part.get('kind')
        if kind == 'list':
            style = part.get('numbering') or 'roman'
            for index, (_item, resolved) in enumerate(list_items(part), start=1):
                label = '' if style == 'none' else part_label(index, style, labels)
                if index > 1 and part.get('or_between') is True:
                    # Either part may be the one answered: the key says so beside each later answer.
                    label = f'{labels.get("or", "OR")} {label}'.strip()
                html, text, answerable = _part_answers(resolved, labels, words)
                if not answerable:
                    continue
                if not html:
                    lines.append(_missing(label, words))
                    continue
                if style == 'none':
                    prefix = words['row'].format(n=index)
                    lines.append(_line('', escape(prefix) + ': ' + ' · '.join(html), f'{prefix}: ' + '; '.join(text)))
                else:
                    lines.append(_line(label, ' · '.join(html), '; '.join(text)))
            continue
        everything = list(walk([part]))
        if kind == 'columns':
            lines.extend(_columns_lines(block, part, labels, words))
            continue
        if kind == 'table':
            for r, row in enumerate(part.get('cells') or [], start=1):
                for cell in row if isinstance(row, list) else []:
                    value = str((cell or {}).get('answer') or '').strip() if isinstance(cell, dict) else ''
                    if value:
                        prefix = words['row'].format(n=r)
                        lines.append(_line('', f'{escape(prefix)}: {escape(value)}', f'{prefix}: {value}'))
            continue
        outline = next((p for p in everything if p.get('kind') == 'outline'), None)
        circles = [p for p in everything if p.get('kind') == 'shape_label' and p.get('shape') == 'circle']
        if outline is not None and circles:
            target = str(outline.get('text') or '').strip()
            if not target:
                lines.append(_missing('', words))
                continue
            count = sum(1 for c in circles[:FIND_COLOUR_MAX] if str(c.get('label') or '').strip().lower() == target.lower())
            message = words['colour'].format(n=count, t=target) if count else words['colour_none'].format(t=target)
            lines.append(_line('', escape(message), message))
            continue
        html, text, answerable = _part_answers([part], labels, words)
        if html:
            lines.append(_line('', ' · '.join(html), '; '.join(text)))
        elif answerable and kind not in ('row', 'frame', 'card'):
            lines.append(_missing('', words))
    return lines or [_line('', escape(words['teacher']), words['teacher'])]

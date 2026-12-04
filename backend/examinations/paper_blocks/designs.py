"""Built-in question designs (docs/QUESTION_PARTS_PLAN.md): today's 20 question types written as parts.

- ``from_old_block``: an old-type block as the same question made of parts. The tests use it to check that parts
  print what the old types print; the scan uses it in Phase 4. It is not used to convert saved papers (the user's
  decision 1: those are deleted, not converted).
- ``to_old_block``: the reverse, only for a question still in its design's exact shape (same part ids, nothing
  added). Built-in activity designs in that shape are drawn by ``layouts.py`` exactly as today; once a teacher
  changes the shape, the question is drawn by the general part layout instead.
- ``DESIGNS``: each design with empty content, for the editors' "Add question" (Phase 2).

Part ids are fixed per design ("items", "q", "opts"...), which is what lets ``to_old_block`` recognise the shape.
"""
from copy import deepcopy
from typing import Any, Dict, List, Optional

from .parts import PARTS_BLOCK

SHAPES = {'cloud': 'cloud', 'box': 'box', 'train': 'train_car'}
OLD_SHAPES = {v: k for k, v in SHAPES.items()}
TEXT_TYPES = {'mcq', 'true_false', 'fill_blank', 'short_answer', 'long_answer', 'essay'}
WRITTEN_LINES = {'short_answer': 2, 'long_answer': 8, 'essay': 15}
FRAME_STYLES = {'solid': 'solid', 'dashed': 'dashed', 'none': 'none'}


def _list_of(value) -> List[Any]:
    return value if isinstance(value, list) else []


def _item_keys(item: Dict[str, Any]) -> Dict[str, Any]:
    return {k: item[k] for k in ('bloom_level', 'question_id') if item.get(k) is not None}


# ---------------------------------------------------------------- old type -> parts

def _text_parts(kind: str, data: Dict[str, Any]) -> List[Dict[str, Any]]:
    template: List[Dict[str, Any]] = [{'id': 'pic', 'kind': 'picture', 'optional': True, 'place': 'beside', 'size': 'm'}]
    if kind == 'fill_blank':
        template.append({'id': 'q', 'kind': 'blanks'})
    else:
        template.append({'id': 'q', 'kind': 'text'})
    if kind == 'mcq':
        columns = str(data.get('columns') or 'auto')
        template.append({'id': 'opts', 'kind': 'options', 'style': 'plain', 'keys': 'letter',
                         'per_row': int(columns) if columns in ('1', '2', '4') else 'auto'})
    elif kind == 'true_false':
        template.append({'id': 'tf', 'kind': 'true_false'})
    elif kind in WRITTEN_LINES:
        lines = data.get('lines') if isinstance(data.get('lines'), int) else WRITTEN_LINES[kind]
        template.append({'id': 'lines', 'kind': 'writing', 'style': 'lines', 'lines': lines} if lines else
                        {'id': 'lines', 'kind': 'writing', 'style': 'lines', 'lines': 1, 'optional': True})
    items = []
    for raw in _list_of(data.get('items')):
        item = raw if isinstance(raw, dict) else {'text': raw}
        out: Dict[str, Any] = _item_keys(item)
        if item.get('picture'):
            out['pic'] = {'picture': item['picture']}
        out['q'] = {'text': str(item.get('text') or '')}
        if kind == 'fill_blank' and item.get('answers'):
            out['q']['answers'] = [str(a) for a in item['answers']]
        if kind == 'mcq':
            options = [o if isinstance(o, dict) else {'text': o} for o in _list_of(item.get('options'))]
            opts: Dict[str, Any] = {'options': _two_at_least(options)}
            answer = str(item.get('answer') or '').strip().upper()
            if answer and 'ABCDEF'.find(answer) >= 0:
                opts['answer'] = ['ABCDEF'.find(answer)]
            out['opts'] = opts
        elif kind == 'true_false' and item.get('answer') in ('TRUE', 'FALSE'):
            out['tf'] = {'answer': item['answer']}
        elif kind in WRITTEN_LINES and item.get('answer'):
            out['lines'] = {'answer': item['answer']}
        items.append(out)
    part: Dict[str, Any] = {'id': 'items', 'kind': 'list', 'numbering': data.get('numbering') or 'roman',
                            'template': template, 'items': items}
    if data.get('or_between') is True:
        part['or_between'] = True
    elif isinstance(data.get('attempt'), int):
        part['attempt'] = data['attempt']
    return [part]


def _entry(item: Any, part_id: str) -> Dict[str, Any]:
    item = item if isinstance(item, dict) else {'text': item}
    if item.get('picture'):
        return {'id': part_id, 'kind': 'picture', 'picture': item['picture'], 'size': 'm'}
    return {'id': part_id, 'kind': 'text', 'text': str(item.get('text') or '')}


def _activity_parts(kind: str, data: Dict[str, Any]) -> List[Dict[str, Any]]:
    if kind == 'writing_grid':
        return [{'id': 'grid', 'kind': 'writing', 'style': 'grid', 'rows': data.get('rows'), 'cols': data.get('cols')}]
    if kind == 'handwriting_lines':
        return [{'id': 'band', 'kind': 'writing', 'style': 'band', 'rows': data.get('rows'), 'cols': data.get('cols'),
                 'band': data.get('style') or 'four', 'colour': data.get('colour') or 'colour'}]
    if kind == 'missing_sequence':
        shape = SHAPES.get(data.get('shape') or 'cloud', 'cloud')
        children = []
        for index, label in enumerate(_list_of(data.get('items')), start=1):
            child = {'id': f's{index}', 'kind': 'shape_label', 'shape': shape}
            if str(label or '').strip():
                child['label'] = str(label)
            children.append(child)
        return [{'id': 'seq', 'kind': 'row', 'per_row': data.get('per_row') or 4, 'centre_last': True, 'children': children}]
    if kind == 'count_write':
        return [{'id': 'rows', 'kind': 'list', 'numbering': 'none',
                 'template': [{'id': 'r', 'kind': 'row', 'children': [
                     {'id': 'pics', 'kind': 'picture_repeat', 'size': 's'},
                     {'id': 'box', 'kind': 'answer_box', 'size': 'm', 'align': 'end'}]}],
                 'items': [{'pics': {'picture': row.get('picture'), 'count': row.get('count')}}
                           for row in _list_of(data.get('rows')) if isinstance(row, dict)]}]
    if kind == 'compare_objects':
        part = {'id': 'cmp', 'kind': 'compare', 'mode': data.get('mode') or 'size'}
        if data.get('picture'):
            part['picture'] = data['picture']
        if data.get('scales'):
            part['scales'] = data['scales']
        return [part]
    if kind == 'find_colour':
        return [{'id': 'fc', 'kind': 'frame', 'style': 'rounded', 'children': [
            {'id': 'target', 'kind': 'outline', 'text': str(data.get('target') or ''), 'size': 'xl'},
            {'id': 'circles', 'kind': 'row', 'children': [
                {'id': f'c{i}', 'kind': 'shape_label', 'shape': 'circle', 'label': str(item)}
                for i, item in enumerate(_list_of(data.get('items')), start=1)]}]}]
    if kind == 'match_columns':
        return [{'id': 'mc', 'kind': 'columns', 'count': 2, 'dots': bool(data.get('dots')),
                 'box': [data.get('left_box') or 'none', data.get('right_box') or 'none'],
                 'columns': [[_entry(item, f'l{i}') for i, item in enumerate(_list_of(data.get('left')), start=1)],
                             [_entry(item, f'r{i}') for i, item in enumerate(_list_of(data.get('right')), start=1)]]}]
    if kind == 'letter_grid':
        letters = {'id': 'letters', 'kind': 'letter_rows', 'rows': _list_of(data.get('rows'))}
        if not data.get('picture'):
            return [letters]
        return [{'id': 'lg', 'kind': 'row', 'children': [
            dict(letters, width=62),
            {'id': 'pf', 'kind': 'frame', 'children': [{'id': 'pic', 'kind': 'picture', 'picture': data['picture'], 'size': 'full'}]}]}]
    if kind == 'picture_choice':
        cards = []
        for i, item in enumerate(_list_of(data.get('items')), start=1):
            item = item if isinstance(item, dict) else {}
            cards.append({'id': f'c{i}', 'kind': 'card', 'sections': [
                [{'id': f'c{i}p', 'kind': 'picture', 'picture': item.get('picture'), 'size': 'm'}],
                [{'id': f'c{i}o', 'kind': 'options', 'style': 'boxed', 'keys': 'none',
                  'options': _two_at_least([{'text': str(o)} for o in _list_of(item.get('options'))])}]]})
        return [{'id': 'pc', 'kind': 'row', 'per_row': data.get('per_row') or 3, 'children': cards}]
    if kind == 'colour_picture':
        part = {'id': 'cp', 'kind': 'frame', 'style': FRAME_STYLES.get(data.get('frame') or 'solid', 'solid'),
                'children': [{'id': 'pic', 'kind': 'picture', 'picture': data.get('picture'), 'size': 'full'}]}
        if isinstance(data.get('height'), int):
            part['height'] = data['height']
        return [part]
    if kind == 'picture_answer':
        answer = data.get('answer') or 'line'
        frames = []
        for i, item in enumerate(_list_of(data.get('items')), start=1):
            item = item if isinstance(item, dict) else {'picture': item}
            children = [{'id': f'a{i}p', 'kind': 'picture', 'picture': item.get('picture'), 'size': 'l', 'align': 'center'}]
            if answer == 'line':
                children.append({'id': f'a{i}a', 'kind': 'answer_line', 'length': 'full'})
            elif answer == 'box':
                children.append({'id': f'a{i}a', 'kind': 'answer_box', 'size': 'l', 'align': 'center'})
            frames.append({'id': f'a{i}', 'kind': 'frame', 'style': 'none', 'children': children})
        return [{'id': 'pa', 'kind': 'row', 'per_row': data.get('per_row') or 3, 'centre_last': True, 'children': frames}]
    if kind == 'oral':
        items = []
        for raw in _list_of(data.get('items')):
            item = raw if isinstance(raw, dict) else {'text': raw}
            out = {'q': {'text': str(item.get('text') or '')}}
            if isinstance(item.get('marks'), (int, float)) and not isinstance(item.get('marks'), bool):
                out['marks'] = item['marks']
            items.append(out)
        return [{'id': 'oral', 'kind': 'list', 'numbering': 'number', 'template': [{'id': 'q', 'kind': 'text'}],
                 'items': items}]
    if kind == 'matching':
        items = [i for i in _list_of(data.get('items')) if isinstance(i, dict)]
        return [{'id': 'm', 'kind': 'columns', 'count': 2, 'keys': 'number_letter', 'shuffle': True,
                 'columns': [[{'id': f'l{i}', 'kind': 'text', 'text': str(item.get('left') or '')} for i, item in enumerate(items, start=1)],
                             [{'id': f'r{i}', 'kind': 'text', 'text': str(item.get('right') or '')} for i, item in enumerate(items, start=1)]],
                 'answer': [[[0, i], [1, i]] for i in range(len(items))]}]
    raise ValueError(f'no design for {kind}')


def _two_at_least(options):
    # Old drafts could keep a choice question with no options yet (paper 117 on Supabase); an options part needs two,
    # so empty ones are added and the question shows as still to fill instead of failing the save.
    return options + [{'text': ''} for _ in range(2 - len(options))]


def from_old_block(block: Dict[str, Any]) -> Dict[str, Any]:
    """The same question as a ``custom`` block. Section headings come back unchanged."""
    kind = block.get('type')
    if kind == 'section_heading':
        return deepcopy(block)
    data = block.get('data') if isinstance(block.get('data'), dict) else {}
    parts = _text_parts(kind, data) if kind in TEXT_TYPES else _activity_parts(kind, data)
    out = {k: deepcopy(block[k]) for k in ('id', 'title', 'marks', 'question_id', 'beside') if k in block}
    out.update(type=PARTS_BLOCK, design=kind, data={'parts': deepcopy(parts)})
    return out


def to_parts_blocks(blocks: Any) -> List[Any]:
    """Every old-type question in a block list as a parts question (Phase 4: old types are turned into parts wherever
    they arrive: phones still on the previous app, scan results, old bank questions, papers saved before Phase 4).
    Section headings, parts questions and anything not a block pass through unchanged."""
    from .registry import BLOCK_TYPES
    out = []
    for block in blocks if isinstance(blocks, list) else []:
        if (isinstance(block, dict) and block.get('type') in BLOCK_TYPES and block.get('type') != 'section_heading'):
            try:
                out.append(from_old_block(block))
                continue
            except (ValueError, TypeError, AttributeError):
                pass  # an odd old block is kept as it is: the checks then say what is wrong with it
        out.append(block)
    return out


# ---------------------------------------------------------------- parts -> old type (exact shape only)

def _only(parts: Any, kind: str, part_id: str) -> Optional[Dict[str, Any]]:
    if isinstance(parts, list) and len(parts) == 1 and isinstance(parts[0], dict):
        part = parts[0]
        if part.get('kind') == kind and part.get('id') == part_id:
            return part
    return None


def _ids(parts: Any) -> List[Any]:
    return [p.get('id') for p in parts] if isinstance(parts, list) and all(isinstance(p, dict) for p in parts) else []


def _activity_data(design: str, parts: List[Any]) -> Optional[Dict[str, Any]]:
    if design == 'missing_sequence':
        row = _only(parts, 'row', 'seq')
        children = _list_of(row and row.get('children'))
        if not row or not children or any(c.get('kind') != 'shape_label' for c in children if isinstance(c, dict)):
            return None
        shapes = {c.get('shape') for c in children}
        if len(shapes) != 1 or next(iter(shapes)) not in OLD_SHAPES or not row.get('centre_last'):
            return None
        per_row = row.get('per_row') if isinstance(row.get('per_row'), int) else 4
        return {'items': [str(c.get('label') or '') for c in children], 'shape': OLD_SHAPES[next(iter(shapes))],
                'per_row': per_row}
    if design == 'count_write':
        holder = _only(parts, 'list', 'rows')
        template = _list_of(holder and holder.get('template'))
        row = _only(template, 'row', 'r')
        if not holder or holder.get('numbering') != 'none' or not row or _ids(row.get('children')) != ['pics', 'box']:
            return None
        rows = []
        for item in _list_of(holder.get('items')):
            pics = (item.get('pics') if isinstance(item, dict) else None) or {}
            rows.append({'picture': pics.get('picture'), 'count': pics.get('count')})
        return {'rows': rows}
    if design == 'find_colour':
        frame = _only(parts, 'frame', 'fc')
        children = _list_of(frame and frame.get('children'))
        if not frame or _ids(children) != ['target', 'circles'] or children[1].get('kind') != 'row':
            return None
        circles = _list_of(children[1].get('children'))
        if any(c.get('kind') != 'shape_label' for c in circles):
            return None
        return {'target': str(children[0].get('text') or ''), 'items': [str(c.get('label') or '') for c in circles]}
    if design == 'match_columns':
        columns = _only(parts, 'columns', 'mc')
        lists = _list_of(columns and columns.get('columns'))
        if not columns or columns.get('count') != 2 or len(lists) != 2 or columns.get('keys') not in (None, 'none'):
            return None
        if any(p.get('kind') not in ('text', 'picture') for column in lists for p in column if isinstance(p, dict)):
            return None
        side = [[{'picture': p['picture']} if p.get('kind') == 'picture' else {'text': _plain_text(p.get('text'))}
                 for p in column] for column in lists]
        box = _list_of(columns.get('box')) + ['none', 'none']
        return {'left': side[0], 'right': side[1], 'dots': bool(columns.get('dots')), 'left_box': box[0], 'right_box': box[1]}
    if design == 'letter_grid':
        row = _only(parts, 'row', 'lg')
        if row is None:
            return None
        children = _list_of(row.get('children'))
        if _ids(children) != ['letters', 'pf'] or _ids(children[1].get('children')) != ['pic']:
            return None
        return {'rows': _list_of(children[0].get('rows')), 'picture': children[1]['children'][0].get('picture')}
    if design == 'picture_choice':
        row = _only(parts, 'row', 'pc')
        if row is None:
            return None
        items = []
        for card in _list_of(row.get('children')):
            sections = _list_of(card.get('sections')) if isinstance(card, dict) and card.get('kind') == 'card' else []
            if len(sections) != 2 or len(sections[0]) != 1 or len(sections[1]) != 1:
                return None
            picture, options = sections[0][0], sections[1][0]
            if picture.get('kind') != 'picture' or options.get('kind') != 'options':
                return None
            items.append({'picture': picture.get('picture'),
                          'options': [_plain_text(o.get('text')) for o in _list_of(options.get('options')) if isinstance(o, dict)]})
        per_row = row.get('per_row') if isinstance(row.get('per_row'), int) else 3
        return {'items': items, 'per_row': per_row}
    if design == 'colour_picture':
        frame = _only(parts, 'frame', 'cp')
        if frame is None or _ids(frame.get('children')) != ['pic'] or frame.get('style') not in ('solid', 'dashed', 'none'):
            return None
        data = {'picture': frame['children'][0].get('picture'), 'frame': frame.get('style')}
        if isinstance(frame.get('height'), int):
            data['height'] = frame['height']
        return data
    if design == 'picture_answer':
        row = _only(parts, 'row', 'pa')
        if row is None:
            return None
        answers, items = set(), []
        for frame in _list_of(row.get('children')):
            children = _list_of(frame.get('children')) if isinstance(frame, dict) and frame.get('kind') == 'frame' else []
            if not children or children[0].get('kind') != 'picture' or len(children) > 2:
                return None
            answers.add({'answer_line': 'line', 'answer_box': 'box'}.get(children[1].get('kind')) if len(children) == 2 else 'none')
            items.append({'picture': children[0].get('picture')})
        if len(answers) > 1 or None in answers:
            return None
        per_row = row.get('per_row') if isinstance(row.get('per_row'), int) else 3
        return {'items': items, 'answer': answers.pop() if answers else 'line', 'per_row': per_row}
    if design == 'oral':
        holder = _only(parts, 'list', 'oral')
        if holder is None or _ids(holder.get('template')) != ['q']:
            return None
        items = []
        for item in _list_of(holder.get('items')):
            out = {'text': _plain_text(((item.get('q') if isinstance(item, dict) else None) or {}).get('text'))}
            if isinstance(item, dict) and isinstance(item.get('marks'), (int, float)):
                out['marks'] = item['marks']
            items.append(out)
        return {'items': items}
    return None


def _plain_text(value: Any) -> str:
    """Entry text as the old types kept it (plain words, no paragraph tags)."""
    from ..html_sanitize import sanitize_for_docx
    return sanitize_for_docx(str(value or '')).strip()


PRESET_DESIGNS = {'missing_sequence', 'count_write', 'find_colour', 'match_columns', 'letter_grid', 'picture_choice',
                  'colour_picture', 'picture_answer', 'oral'}


def to_old_block(block: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """The old-type block a built-in activity design is still shaped as, or None once its shape has changed."""
    design = block.get('design')
    if design not in PRESET_DESIGNS:
        return None
    data = block.get('data') if isinstance(block.get('data'), dict) else {}
    try:
        old = _activity_data(design, _list_of(data.get('parts')))
    except (AttributeError, TypeError, KeyError, IndexError):
        return None
    if old is None:
        return None
    return {'id': block.get('id'), 'type': design, 'title': block.get('title'), 'marks': block.get('marks'), 'data': old}


# ---------------------------------------------------------------- empty designs for the editors

_EMPTY_DATA = {
    'mcq': {'items': [{'text': '', 'options': [{'text': ''}, {'text': ''}, {'text': ''}, {'text': ''}]}]},
    'true_false': {'items': [{'text': ''}]}, 'fill_blank': {'items': [{'text': ''}]},
    'short_answer': {'items': [{'text': ''}]}, 'long_answer': {'items': [{'text': ''}]}, 'essay': {'items': [{'text': ''}]},
    'matching': {'items': [{'left': '', 'right': ''}, {'left': '', 'right': ''}]},
    'writing_grid': {'rows': 4, 'cols': 5}, 'handwriting_lines': {'rows': 4, 'cols': 4},
    'missing_sequence': {'items': ['1', '', '3', ''], 'shape': 'cloud', 'per_row': 4},
    'count_write': {'rows': [{'picture': '', 'count': 3}]}, 'compare_objects': {'mode': 'size'},
    'find_colour': {'target': '', 'items': []}, 'match_columns': {'left': [{'text': ''}], 'right': [{'text': ''}]},
    'letter_grid': {'rows': [[]]}, 'picture_choice': {'items': [{'picture': '', 'options': ['', '']}], 'per_row': 3},
    'colour_picture': {'picture': ''}, 'picture_answer': {'items': [{'picture': ''}], 'per_row': 3},
    'oral': {'items': [{'text': ''}]},
}


def _cell(*parts):
    return {'parts': list(parts)}


def _text(part_id, text=''):
    return {'id': part_id, 'kind': 'text', 'text': text}


# Built-in designs made only of parts (Question Parts Phase 5): no old type behind them. The editors list them next to
# the old types' designs ("More designs"); their questions go to the bank as one ACTIVITY question, like any design
# that is not a text type.
PARTS_DESIGNS = [
    {'id': 'word_bank_blanks', 'title': 'Fill in the blanks with words from the word bank.', 'label': 'Fill in from a word bank',
     'hint': 'A box of words, then sentences with blanks to fill from it.',
     'parts': [{'id': 'wb', 'kind': 'word_bank', 'words': []},
               {'id': 'l', 'kind': 'list', 'numbering': 'roman', 'template': [{'id': 'q', 'kind': 'blanks'}], 'items': [{}]}]},
    {'id': 'passage_questions', 'title': 'Read the passage and answer the questions.', 'label': 'Read and answer',
     'hint': 'A passage or poem, then questions about it with lines to write on.',
     'parts': [{'id': 'ps', 'kind': 'passage'},
               {'id': 'l', 'kind': 'list', 'numbering': 'roman',
                'template': [{'id': 'q', 'kind': 'text'}, {'id': 'a', 'kind': 'writing', 'style': 'lines', 'lines': 2}],
                'items': [{}]}]},
    {'id': 'join_letters', 'title': 'Join the letters to make words.', 'label': 'Join the letters',
     'hint': 'Letters with + between them and a line to write the joined word (Urdu).',
     'parts': [{'id': 'l', 'kind': 'list', 'numbering': 'roman',
                'template': [{'id': 't', 'kind': 'tiles', 'style': 'join'}], 'items': [{}]}]},
    {'id': 'jumbled_words', 'title': 'Put the words in the right order to make sentences.', 'label': 'Jumbled words',
     'hint': 'Words in mixed-up boxes and a line to write them in the right order.',
     'parts': [{'id': 'l', 'kind': 'list', 'numbering': 'roman',
                'template': [{'id': 't', 'kind': 'tiles', 'shuffle': True},
                             {'id': 'w', 'kind': 'writing', 'style': 'lines', 'lines': 1}], 'items': [{}]}]},
    {'id': 'mark_items', 'title': 'Circle the right answers.', 'label': 'Circle, tick or colour',
     'hint': 'A row of words, numbers or pictures; the child marks the right ones (even numbers, odd one out...).',
     'parts': [{'id': 'm', 'kind': 'mark_items', 'entries': []}]},
    {'id': 'ordering', 'title': 'Put these in the right order.', 'label': 'Put in order',
     'hint': 'Items with a box each to number them in order (smallest to biggest, story steps).',
     'parts': [{'id': 'o', 'kind': 'ordering', 'entries': []}]},
    {'id': 'sort_groups', 'title': 'Sort these into the right groups.', 'label': 'Sort into groups',
     'hint': 'Items to sort under headings: living / non-living, hard / soft.',
     'parts': [{'id': 's', 'kind': 'sort_groups', 'groups': [], 'entries': []}]},
    {'id': 'drawing', 'title': 'Draw.', 'label': 'Draw',
     'hint': 'An empty box to draw in, with a picture to add to if you like.',
     'parts': [{'id': 'd', 'kind': 'drawing'}]},
    {'id': 'fact_sheet', 'title': 'Fill in the details.', 'label': 'Fact sheet',
     'hint': '"Name: ______" rows to fill in (about me, my school, an animal).',
     'parts': [{'id': 'fs', 'kind': 'table', 'rows': 4, 'cols': 2, 'border': 'none', 'widths': [35, 65],
                'cells': [[_cell(_text(f'f{r}')), _cell({'id': f'f{r}a', 'kind': 'answer_line', 'length': 'full'})]
                          for r in range(1, 5)]}]},
    {'id': 'place_value', 'title': 'Write the numbers in the place value chart.', 'label': 'Place value chart',
     'hint': 'Th H T O columns to write the digits of numbers in.',
     'parts': [{'id': 'pv', 'kind': 'table', 'rows': 4, 'cols': 5, 'heading_row': True, 'widths': [28, 18, 18, 18, 18],
                'cells': [[_cell(_text('pvn', 'Number')), _cell(_text('pv1', 'Th')), _cell(_text('pv2', 'H')),
                           _cell(_text('pv3', 'T')), _cell(_text('pv4', 'O'))]]
                + [[_cell(_text(f'pv{r}n'))] + [{} for _c in range(4)] for r in range(1, 4)]}]},
    {'id': 'yes_no_table', 'title': 'Tick Yes or No.', 'label': 'Yes / No table',
     'hint': 'Sentences with a Yes and a No box to tick (a checklist or a survey).',
     'parts': [{'id': 'yn', 'kind': 'table', 'rows': 4, 'cols': 3, 'heading_row': True, 'widths': [70, 15, 15],
                'cells': [[{}, _cell(_text('yny', 'Yes')), _cell(_text('ynn', 'No'))]]
                + [[_cell(_text(f'yn{r}')), _cell({'id': f'yn{r}y', 'kind': 'answer_box', 'size': 's'}),
                    _cell({'id': f'yn{r}n', 'kind': 'answer_box', 'size': 's'})] for r in range(1, 4)]}]},
    # Batch 5b
    {'id': 'label_picture', 'title': 'Label the picture.', 'label': 'Label the picture',
     'hint': 'A picture with lines to empty boxes: the body, a plant, a map.',
     'parts': [{'id': 'lp', 'kind': 'label_picture', 'pointers': []}]},
    {'id': 'trace', 'title': 'Trace.', 'label': 'Trace',
     'hint': 'Dotted letters, words or numbers to trace, on copybook lines.',
     'parts': [{'id': 'l', 'kind': 'list', 'numbering': 'none', 'template': [{'id': 't', 'kind': 'trace'}], 'items': [{}]}]},
    {'id': 'column_sums', 'title': 'Solve.', 'label': 'Column sums',
     'hint': 'Sums written in columns (add, take away, multiply), three to a line.',
     'parts': [{'id': 'cs', 'kind': 'row', 'per_row': 3, 'children': [
         {'id': f'cs{i}', 'kind': 'column_sum', 'numbers': []} for i in range(1, 4)]}]},
    {'id': 'long_division', 'title': 'Divide.', 'label': 'Long division',
     'hint': 'Division brackets with space to work, two to a line.',
     'parts': [{'id': 'ld', 'kind': 'row', 'per_row': 2, 'children': [
         {'id': f'ld{i}', 'kind': 'long_division'} for i in range(1, 3)]}]},
    {'id': 'number_path', 'title': 'Write the missing numbers.', 'label': 'Numbers along a path',
     'hint': 'Numbers in circles along a winding path, from a picture at the start to one at the end.',
     'parts': [{'id': 'np', 'kind': 'row', 'arrange': 'path', 'per_row': 5, 'children': [
         {'id': f'np{i}', 'kind': 'shape_label', 'shape': 'circle', 'size': 's'} for i in range(1, 11)]}]},
    {'id': 'name_pictures', 'title': 'Write the names.', 'label': 'Name the pictures',
     'hint': 'Pictures in speech bubbles with a dotted line under each.',
     'parts': [{'id': 'nr', 'kind': 'row', 'per_row': 3, 'children': [
         {'id': f'nb{i}', 'kind': 'frame', 'style': 'bubble', 'children': [
             {'id': f'nb{i}p', 'kind': 'picture', 'size': 'l', 'align': 'center'},
             {'id': f'nb{i}a', 'kind': 'answer_line', 'style': 'dotted', 'length': 'full'}]} for i in range(1, 4)]}]},
    # Wave 3, batch 6a (docs/QUESTION_PARTS_PHASE6.md)
    {'id': 'venn_sort', 'title': 'Write each word in the right place in the circles.', 'label': 'Venn diagram',
     'hint': 'Two or three circles; the child writes each item where it belongs.',
     'parts': [{'id': 'v', 'kind': 'venn', 'circles': ['', ''], 'entries': []}]},
    {'id': 'flow_cycle', 'title': 'Fill in the missing steps.', 'label': 'Flow or cycle',
     'hint': 'Boxes joined by arrows (a food chain, the water cycle); some left empty to fill.',
     'parts': [{'id': 'f', 'kind': 'flow', 'steps': []}]},
    {'id': 'timeline', 'title': 'Complete the timeline.', 'label': 'Timeline',
     'hint': 'A line with dates and events; some left empty to fill.',
     'parts': [{'id': 't', 'kind': 'timeline', 'events': []}]},
    {'id': 'mind_map', 'title': 'Complete the mind map.', 'label': 'Mind map',
     'hint': 'A word in the middle with branches around it to fill.',
     'parts': [{'id': 'm', 'kind': 'mind_map', 'branches': []}]},
    # Wave 3, batch 6b
    {'id': 'number_bonds', 'title': 'Complete the number bonds.', 'label': 'Number bonds',
     'hint': 'A whole joined to its parts in circles, three to a line; one circle left empty.',
     'parts': [{'id': 'nb', 'kind': 'row', 'per_row': 3, 'children': [
         {'id': f'nb{i}', 'kind': 'number_bond', 'pieces': ['', '']} for i in range(1, 4)]}]},
    {'id': 'bar_model', 'title': 'Use the bar model to solve.', 'label': 'Bar model',
     'hint': 'A bar split into parts with the total under it; ? marks the number to find.',
     'parts': [{'id': 'bm', 'kind': 'bar_model', 'pieces': [{}, {}]},
               {'id': 'bma', 'kind': 'answer_line', 'length': 'medium'}]},
    {'id': 'read_graph', 'title': 'Look at the graph and answer the questions.', 'label': 'Read the graph',
     'hint': 'A bar graph, then questions about it with lines to answer on.',
     'parts': [{'id': 'g', 'kind': 'graph', 'style': 'bar', 'rows': []},
               {'id': 'l', 'kind': 'list', 'numbering': 'roman',
                'template': [{'id': 'q', 'kind': 'text'}, {'id': 'a', 'kind': 'answer_line', 'length': 'medium'}],
                'items': [{}]}]},
    {'id': 'draw_graph', 'title': 'Draw the bars to show the data.', 'label': 'Draw the graph',
     'hint': 'Axes with names along the bottom; the child draws the bars ("Left for the child to draw").',
     'parts': [{'id': 'g', 'kind': 'graph', 'style': 'bar', 'rows': []}]},
    {'id': 'pictograph', 'title': 'Complete the pictograph.', 'label': 'Pictograph',
     'hint': 'Rows of pictures with a key (one picture = 2); some rows left for the child.',
     'parts': [{'id': 'g', 'kind': 'graph', 'style': 'pictograph', 'per_picture': 2, 'rows': []}]},
    # Wave 3, batch 6c
    {'id': 'word_search', 'title': 'Find and circle the words.', 'label': 'Word search',
     'hint': 'Words hidden in a grid of letters, with the list beside it (English or Urdu).',
     'parts': [{'id': 'ws', 'kind': 'word_search', 'words': []}]},
    {'id': 'crossword', 'title': 'Solve the crossword.', 'label': 'Crossword',
     'hint': 'Words and clues; the app fits them into a numbered grid with Across and Down clues.',
     'parts': [{'id': 'cw', 'kind': 'crossword', 'entries': []}]},
    {'id': 'cut_paste', 'title': 'Cut out the pictures and paste them in the right order.', 'label': 'Cut and paste',
     'hint': 'Pieces to cut along a dashed line and paste into boxes (life cycles, story order).',
     'parts': [{'id': 'cp', 'kind': 'cut_strip', 'pieces': []}]},
]


def designs_for_api() -> List[Dict[str, Any]]:
    from .registry import BLOCK_TYPES
    old = [{'id': kind, 'label': BLOCK_TYPES[kind]['label'],
            'parts': from_old_block({'type': kind, 'data': data})['data']['parts']}
           for kind, data in _EMPTY_DATA.items()]
    return old + [{**deepcopy(design), 'new': True} for design in PARTS_DESIGNS]

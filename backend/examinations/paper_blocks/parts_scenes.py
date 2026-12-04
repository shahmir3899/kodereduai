"""Drawn parts as scenes (paper_blocks/scene.py), for the page (SVG) and Word (PNG). Sizes and spacing follow
``layouts.py`` so a part looks the way the same thing looks in today's question types.

Scene units: ``layouts.SCENE_WIDTH`` (660) across the printable width of the page.
"""
import math
from typing import Any, Dict, List, Optional

from . import layouts
from .layouts import RULE_GREY, SCENE_WIDTH as W, _engine, _int
from .scene import INK, LIGHT, Scene

SHAPE_SCALE = {'s': 0.75, 'm': 1.0, 'l': 1.3}
ROW_H = 86      # one row of shapes, as in today's missing numbers


def _scale(part: Dict[str, Any]) -> float:
    return SHAPE_SCALE.get(part.get('size') or 'm', 1.0)


def draw_shape(scene: Scene, part: Dict[str, Any], cx: float, cy: float, k: float = 1.0) -> None:
    """One shape with its label centred at (cx, cy)."""
    shape = part.get('shape') or 'cloud'
    if shape == 'box':
        scene.rect(cx - 32 * k, cy - 32 * k, 64 * k, 64 * k, stroke=2)
    elif shape == 'circle':
        scene.circle(cx, cy, 30 * k, stroke=2, fill='#ffffff')
    elif shape == 'egg':
        scene.ellipse(cx, cy, 28 * k, 37 * k, stroke=2, fill='#ffffff')
    elif shape == 'star':
        points = []
        for i in range(10):
            r = (38 if i % 2 == 0 else 17) * k
            angle = math.radians(-90 + 36 * i)
            points.append((cx + r * math.cos(angle), cy + 4 * k + r * math.sin(angle)))
        scene.polygon(points, stroke=2, fill='#ffffff')
    elif shape == 'train_car':
        scene.rect(cx - 40 * k, cy - 28 * k, 80 * k, 56 * k, stroke=2)
        for wx in (cx - 18 * k, cx + 18 * k):
            scene.circle(wx, cy + 34 * k, 4.5 * k, fill='#ffffff')
    else:
        scene.picture('cloud', cx - 38 * k, cy - 38 * k, 76 * k, 76 * k)
    label = str(part.get('label') or '')
    if label:
        size = 20 * k if len(label) <= 3 else max(11, 60 * k / len(label))
        scene.text(cx, cy + (2 * k if shape == 'egg' else 0), label, size=size)


def shape_scene(part: Dict[str, Any]) -> Scene:
    k = _scale(part)
    side = ROW_H * k
    scene = Scene(side, side)
    draw_shape(scene, part, side / 2, side / 2, k)
    return scene


def shape_row_scene(children: List[Dict[str, Any]], per_row: Any, centre_last: bool) -> Scene:
    """A row made only of shapes, drawn as one picture the way today's missing numbers are (clouds, boxes,
    eggs, circles, stars; train cars get an engine in front)."""
    per_row = per_row if isinstance(per_row, int) and not isinstance(per_row, bool) else min(8, max(1, len(children)) if len(children) <= 5 else 5)
    shapes = {c.get('shape') for c in children}
    if shapes == {'train_car'}:
        return layouts.missing_sequence({'items': [c.get('label') or '' for c in children], 'shape': 'train', 'per_row': per_row})
    k = max(_scale(c) for c in children) if children else 1.0
    rows = [children[i:i + per_row] for i in range(0, len(children), per_row)] or [[]]
    row_h, cell_w = ROW_H * k, W / per_row
    scene = Scene(W, len(rows) * row_h)
    for r, row in enumerate(rows):
        offset = (per_row - len(row)) * cell_w / 2 if centre_last else 0
        for c, child in enumerate(row):
            draw_shape(scene, child, offset + (c + 0.5) * cell_w, r * row_h + row_h / 2, k)
    return scene


def outline_scene(part: Dict[str, Any]) -> Scene:
    size = {'m': 60, 'l': 100, 'xl': 150}.get(part.get('size') or 'xl', 150)
    scene = Scene(size * 1.3, size * 1.2)
    scene.text(scene.width / 2, scene.height / 2, str(part.get('text') or '')[:2], size=size, outline=True)
    return scene


def letter_rows_scene(part: Dict[str, Any]) -> Scene:
    return layouts.letter_grid({'rows': part.get('rows') or []})


def picture_repeat_scene(part: Dict[str, Any]) -> Scene:
    """The pictures of one count-and-write row: 44 units each, 82 apart (as ``layouts.count_write``)."""
    k = 1.5 if part.get('size') == 'm' else 1.0
    count = _int(part.get('count'), 1, 1, 12)
    scene = Scene(12 + count * 82 * k, 60 * k)
    for i in range(count):
        scene.picture(part.get('picture') or '', 12 + i * 82 * k, 8 * k, 44 * k, 44 * k)
    return scene


BOX_SIZES = {'s': (40, 36), 'm': (56, 46), 'l': (120, 46)}


def answer_box_scene(part: Dict[str, Any]) -> Scene:
    w, h = BOX_SIZES.get(part.get('size') or 'm', BOX_SIZES['m'])
    scene = Scene(w, h + 14)
    scene.rect(0, 7, w, h)
    return scene


def compare_scene(part: Dict[str, Any]) -> Scene:
    data = {'mode': part.get('mode') or 'size', 'picture': part.get('picture')}
    if part.get('scales'):
        data['scales'] = part['scales']
    return layouts.compare_objects(data)


def decoration_scene(part: Dict[str, Any]) -> Scene:
    if part.get('name') == 'train_engine':
        scene = Scene(100, 76)
        _engine(scene, 2, 0)
        return scene
    scene = Scene(170, 60)
    for i in range(3):
        draw_shape(scene, {'shape': 'star'}, 30 + i * 55, 30, 0.7)
    return scene


def writing_scene(part: Dict[str, Any]) -> Optional[Scene]:
    style = part.get('style')
    if style == 'band':
        return layouts.handwriting_lines({'rows': part.get('rows'), 'cols': part.get('cols'),
                                          'style': part.get('band'), 'colour': part.get('colour')})
    if style != 'grid':
        return None
    scene = layouts.writing_grid({'rows': part.get('rows'), 'cols': part.get('cols')})
    filled = part.get('filled') if isinstance(part.get('filled'), dict) else {}
    rows, cols = _int(part.get('rows'), 4), _int(part.get('cols'), 5)
    for key, value in filled.items():
        try:
            r, c = (int(bit) for bit in key.split(','))
        except ValueError:
            continue
        if 1 <= r <= rows and 1 <= c <= cols:
            text = str(value)
            cell_w = (W - 2) / cols
            size = 20 if len(text) <= 3 else max(10, 1.6 * cell_w / len(text))
            scene.text(1 + (c - 0.5) * cell_w, 1 + (r - 0.5) * 50, text, size=size)
    return scene


# ---------------------------------------------------------------- Wave 2, batch 5b

TRACE_SIZES = {'s': 34, 'm': 52, 'l': 76}


def trace_scene(part: Dict[str, Any]) -> Scene:
    """The text repeated along copybook lines: the first copy solid as an example, the rest dotted to trace."""
    from .urdu import has_urdu
    text = str(part.get('text') or '').strip() or ' '
    size = TRACE_SIZES.get(part.get('size') or 'm', 52)
    repeats = _int(part.get('repeats'), 3, 1, 8)
    model = part.get('model_first') is not False
    urdu = has_urdu(text)
    # No font measuring here: a fair guess of the width. Nastaliq runs wide and sits low, so Urdu gets more room.
    est = max(size * 0.7, len(text) * size * (0.62 if urdu else 0.6))
    gap = size * 0.7
    per_line = max(1, int((W + gap) // (est + gap)))
    lines = (repeats + per_line - 1) // per_line
    row_h = size * (2.0 if urdu else 1.6)
    scene = Scene(W, lines * row_h + 4)
    for r in range(lines):
        mid = 2 + r * row_h + row_h / 2
        guide = part.get('guide') or 'four'
        if guide == 'four':
            scene.line(0, mid - size * 0.45, W, mid - size * 0.45, stroke=1, color=LIGHT)
            scene.line(0, mid - size * 0.08, W, mid - size * 0.08, stroke=1, dash=True, color=LIGHT)
            scene.line(0, mid + size * 0.55, W, mid + size * 0.55, stroke=1, color=LIGHT)
        if guide in ('four', 'one'):
            scene.line(0, mid + size * 0.3, W, mid + size * 0.3, stroke=1.4, color=RULE_GREY)
        for i in range(min(per_line, repeats - r * per_line)):
            first = r == 0 and i == 0
            scene.text(est / 2 + i * (est + gap), mid, text, size=size, bold=False,
                       trace=not (first and model), color=INK if first and model else '#64748b')
    return scene


LABEL_PICTURE = {'s': (300, 200), 'm': (330, 280), 'l': (360, 380)}
LABEL_BOX = (138, 34)


def pointer_order(part: Dict[str, Any]) -> List[int]:
    """Pointers in the order their boxes are numbered: the left side top to bottom, then the right side."""
    pointers = [p if isinstance(p, dict) else {} for p in part.get('pointers') or []]
    def key(i):
        p = pointers[i]
        return (0 if p.get('side') != 'right' else 1, _int(p.get('y'), 50, 0, 100), i)
    return sorted(range(len(pointers)), key=key)


def label_picture_scene(part: Dict[str, Any]) -> Scene:
    pw, ph = LABEL_PICTURE.get(part.get('size') or 'm', LABEL_PICTURE['m'])
    bw, bh = LABEL_BOX
    pointers = [p if isinstance(p, dict) else {} for p in part.get('pointers') or []]
    px0, py0 = (W - pw) / 2, 10
    placed, bottom = {}, ph + 20
    for side in ('left', 'right'):
        last = -999.0
        for index in [i for i in pointer_order(part) if (pointers[i].get('side') == 'right') == (side == 'right')]:
            target = py0 + ph * _int(pointers[index].get('y'), 50, 0, 100) / 100 - bh / 2
            top = max(target, last + bh + 8, 2)
            placed[index] = top
            last = top
            bottom = max(bottom, top + bh + 4)
    scene = Scene(W, bottom)
    scene.keep_ltr = True
    if part.get('picture'):
        scene.picture(part['picture'], px0, py0, pw, ph)
    for number, index in enumerate(pointer_order(part), start=1):
        p = pointers[index]
        x = px0 + pw * _int(p.get('x'), 50, 0, 100) / 100
        y = py0 + ph * _int(p.get('y'), 50, 0, 100) / 100
        right = p.get('side') == 'right'
        bx, by = (W - bw if right else 0), placed[index]
        scene.line(bx if right else bx + bw, by + bh / 2, x, y, stroke=1.2)
        scene.circle(x, y, 2.6, stroke=1, fill=INK)
        scene.rect(bx, by, bw, bh, stroke=1.4)
        scene.text(bx + 4, by + 8, str(number), size=9, bold=True, anchor='start', color='#64748b')
    return scene


def _digits(value: Any) -> str:
    return ''.join(ch for ch in str(value or '') if ch.isdigit())


def worked_sum(part: Dict[str, Any]) -> str:
    """The answer of a column sum, worked out ('' when a number is missing)."""
    numbers = [_digits(n) for n in part.get('numbers') or []]
    if len(numbers) < 2 or not all(numbers):
        return ''
    values = [int(n) for n in numbers]
    op = part.get('operation') or '+'
    if op == '-':
        return str(values[0] - sum(values[1:]))
    if op == '×':
        result = 1
        for v in values:
            result *= v
        return str(result)
    return str(sum(values))


def worked_division(part: Dict[str, Any]) -> str:
    dividend, divisor = _digits(part.get('dividend')), _digits(part.get('divisor'))
    if not dividend or not divisor or int(divisor) == 0:
        return ''
    q, r = divmod(int(dividend), int(divisor))
    return f'{q} r {r}' if r else str(q)


CELL = 30


def column_sum_scene(part: Dict[str, Any]) -> Scene:
    numbers = [_digits(n) for n in part.get('numbers') or []][:4] or ['', '']
    cols = max([len(n) for n in numbers] + [2]) + 1
    carry_h = 24 if part.get('carry') else 0
    width = CELL + cols * CELL + 6
    rule_y = carry_h + len(numbers) * CELL + 4
    boxes = part.get('answer_boxes') is not False
    scene = Scene(width, rule_y + (CELL + 6 if boxes else CELL))
    scene.keep_ltr = True
    if part.get('carry'):
        for c in range(cols - 1):
            scene.rect(CELL + c * CELL + 8, 2, 14, 17, stroke=1, color=RULE_GREY)
    for r, number in enumerate(numbers):
        y = carry_h + r * CELL + CELL / 2
        for i, ch in enumerate(reversed(number)):
            scene.text(CELL + (cols - 1 - i) * CELL + CELL / 2, y, ch, size=22, bold=False)
        if r == len(numbers) - 1:
            scene.text(CELL / 2, y, {'-': '−'}.get(part.get('operation') or '+', part.get('operation') or '+'), size=22, bold=True)
    scene.line(4, rule_y, width - 2, rule_y, stroke=2)
    if boxes:
        for c in range(cols):
            scene.rect(CELL + c * CELL + 2, rule_y + 5, CELL - 4, CELL - 4, stroke=1.2)
    return scene


def long_division_scene(part: Dict[str, Any]) -> Scene:
    dividend, divisor = _digits(part.get('dividend')) or '   ', _digits(part.get('divisor')) or ' '
    lines = _int(part.get('lines'), 3, 0, 10)
    left = len(divisor) * 16 + 16
    width = left + len(dividend) * CELL + 12
    top = CELL + 4
    scene = Scene(width, top + CELL + lines * CELL + 6)
    scene.keep_ltr = True
    for i in range(len(dividend)):
        scene.rect(left + i * CELL + 3, 3, CELL - 6, CELL - 6, stroke=1, color=RULE_GREY)
    scene.text(left - 10, top + CELL / 2, divisor.strip(), size=22, bold=False, anchor='end')
    # The bracket: a short curve down the left of the number, joined to the line over it.
    scene.line(left - 2, top, left + 4, top + CELL / 2, stroke=2)
    scene.line(left + 4, top + CELL / 2, left - 2, top + CELL, stroke=2)
    scene.line(left - 2, top, width - 4, top, stroke=2)
    for i, ch in enumerate(dividend):
        scene.text(left + i * CELL + CELL / 2, top + CELL / 2, ch, size=22, bold=False)
    for r in range(lines):
        y = top + CELL + (r + 1) * CELL
        scene.line(left, y, width - 4, y, stroke=1, color=LIGHT)
    return scene


def path_row_scene(part: Dict[str, Any]) -> Scene:
    """Shapes along a winding path (TS07): lines of shapes that turn back at each end, joined by a dashed line, with
    a picture before the first shape and after the last."""
    children = [c for c in part.get('children') or [] if isinstance(c, dict)]
    per_row = part.get('per_row') if isinstance(part.get('per_row'), int) and not isinstance(part.get('per_row'), bool) else 5
    k = max([_scale(c) for c in children] + [1.0])
    margin = 80 if part.get('start_picture') or part.get('end_picture') else 10
    cell_w, row_h = (W - 2 * margin) / per_row, ROW_H * k
    rows = max(1, (len(children) + per_row - 1) // per_row)
    scene = Scene(W, rows * row_h + 10)
    centres = []
    for i in range(len(children)):
        r, c = divmod(i, per_row)
        if r % 2:
            c = per_row - 1 - c
        centres.append((margin + (c + 0.5) * cell_w, 5 + r * row_h + row_h / 2))
    for (x1, y1), (x2, y2) in zip(centres, centres[1:]):
        scene.line(x1, y1, x2, y2, stroke=1.4, dash=True, color=RULE_GREY)
    for child, (cx, cy) in zip(children, centres):
        draw_shape(scene, child, cx, cy, k)
    side = min(70.0, row_h)
    if part.get('start_picture') and centres:
        scene.picture(part['start_picture'], 4, centres[0][1] - side / 2, side, side)
    if part.get('end_picture') and centres:
        x, y = centres[-1]
        at_right = ((len(children) - 1) // per_row) % 2 == 0
        scene.picture(part['end_picture'], (W - side - 4) if at_right else 4, y - side / 2, side, side)
    return scene


SCENES = {
    'trace': trace_scene, 'label_picture': label_picture_scene, 'column_sum': column_sum_scene,
    'long_division': long_division_scene,
    'shape_label': shape_scene, 'outline': outline_scene, 'letter_rows': letter_rows_scene,
    'picture_repeat': picture_repeat_scene, 'compare': compare_scene, 'decoration': decoration_scene,
}


def _wave3_scenes():
    from .parts_diagrams import SCENES as DIAGRAMS
    from .parts_maths import SCENES as MATHS
    from .parts_puzzles import SCENES as PUZZLES
    SCENES.update(DIAGRAMS)
    SCENES.update(MATHS)
    SCENES.update(PUZZLES)


_wave3_scenes()


def part_scene(part: Dict[str, Any]) -> Optional[Scene]:
    """The scene for a drawn part, or None for parts that are text."""
    if part.get('kind') == 'writing':
        return writing_scene(part)
    builder = SCENES.get(part.get('kind'))
    return builder(part) if builder else None


def is_shape_row(part: Dict[str, Any]) -> bool:
    children = part.get('children') or []
    return part.get('kind') == 'row' and bool(children) and all(
        isinstance(c, dict) and c.get('kind') == 'shape_label' for c in children)


# Parts a "drawn list" row may hold: each has a fixed drawing, so a whole list of them is one picture.
_ROW_DRAWN = {'picture_repeat': picture_repeat_scene, 'answer_box': answer_box_scene, 'shape_label': shape_scene,
              'outline': outline_scene, 'decoration': decoration_scene}


def is_drawn_list(part: Dict[str, Any]) -> bool:
    """An unnumbered list whose design is one row of drawn parts (Count and write): drawn as one picture."""
    template = part.get('template') or []
    return (part.get('kind') == 'list' and part.get('numbering') == 'none' and len(template) == 1
            and isinstance(template[0], dict) and template[0].get('kind') == 'row'
            and bool(template[0].get('children'))
            and all(isinstance(c, dict) and c.get('kind') in _ROW_DRAWN for c in template[0]['children']))


def drawn_list_scene(rows: List[List[Dict[str, Any]]]) -> Scene:
    """Rows of drawn parts, one under the other with a light line between: parts in order from the start, parts
    lined up at the end pushed to the right edge (the box of Count and write sits where it does today)."""
    built = []
    for parts in rows:
        row = parts[0] if parts else {}
        built.append([(child, _ROW_DRAWN[child['kind']](child)) for child in row.get('children') or []])
    row_h = max([60.0] + [s.height for row in built for _c, s in row])
    scene = Scene(W, max(1, len(built)) * row_h + 2)
    for r, row in enumerate(built):
        top, x_start, x_end = r * row_h, 0.0, W - 10
        for child, drawn in reversed(row):
            if child.get('align') == 'end':
                x_end -= drawn.width
                _place(scene, drawn, x_end, top)
                x_end -= 10
        for child, drawn in row:
            if child.get('align') != 'end':
                _place(scene, drawn, x_start, top)
                x_start += drawn.width + 10
        scene.line(0, top + row_h, W, top + row_h, stroke=1, color=LIGHT)
    return scene


def _place(scene: Scene, other: Scene, dx: float, dy: float) -> None:
    """Draws ``other`` at (dx, dy) without scaling it."""
    for kind, p in other.items:
        q = dict(p)
        if kind in ('rect', 'picture', 'text'):
            q.update(x=p['x'] + dx, y=p['y'] + dy)
        elif kind in ('circle', 'ellipse'):
            q.update(cx=p['cx'] + dx, cy=p['cy'] + dy)
        elif kind == 'line':
            q.update(x1=p['x1'] + dx, y1=p['y1'] + dy, x2=p['x2'] + dx, y2=p['y2'] + dy)
        elif kind == 'polygon':
            q['points'] = [(x + dx, y + dy) for x, y in p['points']]
        scene.items.append((kind, q))


__all__ = ['part_scene', 'shape_row_scene', 'is_shape_row', 'is_drawn_list', 'drawn_list_scene', 'W', 'INK', 'RULE_GREY']

"""Wave 3 maths layouts as scenes (docs/QUESTION_PARTS_PHASE6.md, batch 6b): number bond, bar model and graph.

All three keep left to right on an Urdu paper (``Scene.keep_ltr``), like column sums: numbers and axes read the same
way in both languages. Answers the app can work out (the missing number of a bond or a bar) are worked out for the
answer key unless the teacher typed one.
"""
import math
from typing import Any, Dict, List, Optional

from .layouts import RULE_GREY, SCENE_WIDTH as W
from .parts_diagrams import _dicts, wrap
from .scene import Scene

GREY = '#64748b'
BAR_FILL = '#bfdbfe'


def _number(value: Any) -> Optional[float]:
    try:
        number = float(str(value).strip())
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _show(number: float) -> str:
    return str(int(number)) if float(number).is_integer() else f'{number:g}'


# ---------------------------------------------------------------- number bond

def bond_values(part: Dict[str, Any]) -> List[str]:
    """[whole, part 1, part 2(, part 3)] as printed, the missing one ''."""
    parts = [str(p).strip() for p in part.get('pieces') or []][:3] if isinstance(part.get('pieces'), list) else []
    parts = parts or ['', '']
    values = [str(part.get('whole') or '').strip()] + parts
    missing = part.get('missing') or 'whole'
    index = 0 if missing == 'whole' else int(missing[-1]) if missing[-1].isdigit() else 0
    if index < len(values):
        values[index] = ''
    return values


def worked_bond(part: Dict[str, Any]) -> str:
    """The missing number of a bond ('' when the others are not all numbers)."""
    parts = [str(p).strip() for p in part.get('pieces') or []] if isinstance(part.get('pieces'), list) else []
    whole = _number(part.get('whole'))
    missing = part.get('missing') or 'whole'
    numbers = [_number(p) for p in parts]
    if missing == 'whole':
        return _show(sum(numbers)) if numbers and None not in numbers else ''
    index = int(missing[-1]) - 1
    others = [n for i, n in enumerate(numbers) if i != index]
    if whole is None or None in others or index >= len(parts):
        return ''
    return _show(whole - sum(others))


def number_bond_scene(part: Dict[str, Any]) -> Scene:
    values = bond_values(part)
    count = len(values) - 1
    r_whole, r_part = 34, 28
    across = part.get('layout') == 'across'
    if across:
        scene = Scene(260, 80 * count + 20)
        whole = (50, scene.height / 2)
        spots = [(200, 10 + 80 * i + 40) for i in range(count)]
    else:
        width = 120 * count + 40
        scene = Scene(width, 190)
        whole = (width / 2, 44)
        spots = [(width / 2 + (i - (count - 1) / 2) * 120, 148) for i in range(count)]
    scene.keep_ltr = True
    for x, y in spots:
        angle = math.atan2(y - whole[1], x - whole[0])
        scene.line(whole[0] + r_whole * math.cos(angle), whole[1] + r_whole * math.sin(angle),
                   x - r_part * math.cos(angle), y - r_part * math.sin(angle), stroke=2)
    scene.circle(*whole, r_whole, stroke=2.4, fill='#ffffff')
    scene.text(*whole, values[0], size=22)
    for (x, y), value in zip(spots, values[1:]):
        scene.circle(x, y, r_part, stroke=2.2, fill='#ffffff')
        scene.text(x, y, value, size=20)
    return scene


# ---------------------------------------------------------------- bar model

def worked_bar(part: Dict[str, Any]) -> str:
    """The value of the one '?' in a bar model ('' when it cannot be worked out)."""
    pieces = _dicts(part.get('pieces'))
    values = [str(p.get('value') or '').strip() for p in pieces]
    total = str(part.get('total') or '').strip()
    if total == '?':
        numbers = [_number(v) for v in values]
        return _show(sum(numbers)) if numbers and None not in numbers else ''
    if values.count('?') != 1 or _number(total) is None:
        return ''
    others = [_number(v) for v in values if v != '?']
    return '' if None in others else _show(_number(total) - sum(others))


def bar_model_scene(part: Dict[str, Any]) -> Scene:
    pieces = _dicts(part.get('pieces')) or [{}, {}]
    left, width, top, height = 40, W - 80, 30, 54
    numbers = [_number(p.get('value')) for p in pieces]
    # Pieces are as long as their numbers when every one is known; a "?" or a name alone gets an even share.
    if all(n and n > 0 for n in numbers):
        total = sum(numbers)
        widths = [width * n / total for n in numbers]
    else:
        widths = [width / len(pieces)] * len(pieces)
    scene = Scene(W, top + height + 56)
    scene.keep_ltr = True
    x = left
    for piece, w in zip(pieces, widths):
        scene.rect(x, top, w, height, stroke=2, fill=BAR_FILL)
        value = str(piece.get('value') or '').strip()
        if value:
            scene.text(x + w / 2, top + height / 2, value, size=20)
        label = str(piece.get('label') or '').strip()
        if label:
            scene.text(x + w / 2, top - 12, wrap(label, 12, w - 4, most=1)[0], size=12, bold=False)
        x += w
    # The total: a bracket under the whole bar.
    y = top + height + 12
    scene.line(left, y, left, y + 8, stroke=1.6)
    scene.line(left + width, y, left + width, y + 8, stroke=1.6)
    scene.line(left, y + 8, left + width, y + 8, stroke=1.6)
    total = str(part.get('total') or '').strip()
    if total:
        scene.rect(W / 2 - 34, y + 14, 68, 26, stroke=1.4, radius=4, fill='#ffffff')
        scene.text(W / 2, y + 27, total, size=18)
    return scene


# ---------------------------------------------------------------- graph

def _nice_step(top: float) -> int:
    for step in (1, 2, 5, 10, 20, 25, 50, 100, 200, 250, 500):
        if top / step <= 10:
            return step
    return 1000


def graph_answer(part: Dict[str, Any]) -> Optional[str]:
    """The values the child draws: 'Mon 5, Tue 3'. None when the graph asks for nothing (every bar drawn)."""
    rows = [r for r in _dicts(part.get('rows')) if str(r.get('label') or '').strip()]
    asked = [r for r in rows if r.get('child')]
    if not asked:
        return None
    return ', '.join(f'{str(r["label"]).strip()} {r["value"]}' for r in asked if isinstance(r.get('value'), int))


def graph_scene(part: Dict[str, Any]) -> Scene:
    style = part.get('style') or 'bar'
    rows = [r for r in _dicts(part.get('rows'))] or [{'label': ''}, {'label': ''}, {'label': ''}]
    if style == 'pictograph':
        return _pictograph(part, rows)
    values = [r.get('value') if isinstance(r.get('value'), int) and not isinstance(r.get('value'), bool) else 0 for r in rows]
    step = part.get('step') if isinstance(part.get('step'), int) and part.get('step') > 0 else None
    if style == 'dot':
        step = 1
    step = step or _nice_step(max(values + [1]))
    ticks = max(4, math.ceil(max(values + [1]) / step))
    title_h = (26 if part.get('title') else 4) + (20 if part.get('y_title') else 8)
    left, bottom = 64, 46
    plot_h = min(260, max(150, ticks * 22))
    scene = Scene(W, title_h + plot_h + bottom + 6)
    scene.keep_ltr = True
    if part.get('title'):
        scene.text(W / 2, 13, str(part['title']), size=15)
    x0, y0 = left, title_h + plot_h
    plot_w = W - left - 16
    col = plot_w / len(rows)
    unit = plot_h / ticks
    # Grid lines and the scale up the side (none for a dot plot, which counts dots).
    if style != 'dot':
        for t in range(ticks + 1):
            y = y0 - t * unit
            scene.line(x0, y, x0 + plot_w, y, stroke=0.8 if t else 2, color=RULE_GREY if t else '#1f2937')
            scene.text(x0 - 8, y, str(t * step), size=11, bold=False, anchor='end')
        if style == 'grid':
            for c in range(len(rows) + 1):
                scene.line(x0 + c * col, y0, x0 + c * col, y0 - plot_h, stroke=0.8, color=RULE_GREY)
    scene.line(x0, y0, x0 + plot_w, y0, stroke=2)
    if style != 'dot':
        scene.line(x0, y0, x0, y0 - plot_h - 4, stroke=2)
    for index, (row, value) in enumerate(zip(rows, values)):
        cx = x0 + col * (index + 0.5)
        scene.text(cx, y0 + 14, wrap(str(row.get('label') or ''), 11, col - 4, most=1)[0] if row.get('label') else '',
                   size=11, bold=False)
        if row.get('child') or style == 'grid':
            continue
        if style == 'bar':
            h = value / (ticks * step) * plot_h
            scene.rect(cx - col * 0.3, y0 - h, col * 0.6, h, stroke=1.6, fill=BAR_FILL)
        elif style == 'dot':
            for d in range(value):
                scene.circle(cx, y0 - unit / 2 - d * unit, min(7, unit * 0.35), stroke=1.2, fill='#1f2937')
    if part.get('x_title'):
        scene.text(x0 + plot_w / 2, y0 + 34, str(part['x_title']), size=12)
    if part.get('y_title'):
        # No turned text in a scene: the side title sits above the scale.
        scene.text(x0, title_h - 14, str(part['y_title']), size=11, anchor='middle')
    return scene


def _pictograph(part: Dict[str, Any], rows: List[Dict[str, Any]]) -> Scene:
    per = part.get('per_picture') if isinstance(part.get('per_picture'), int) and part.get('per_picture') > 0 else 1
    counts = [min(12, (r.get('value') or 0) // per) if isinstance(r.get('value'), int) else 0 for r in rows]
    size, label_w = 30, 120
    title_h = 26 if part.get('title') else 4
    row_h = size + 10
    scene = Scene(W, title_h + row_h * len(rows) + 44)
    scene.keep_ltr = True
    if part.get('title'):
        scene.text(W / 2, 13, str(part['title']), size=15)
    top = title_h
    scene.rect(4, top, W - 8, row_h * len(rows), stroke=1.4)
    scene.line(label_w, top, label_w, top + row_h * len(rows), stroke=1.4)
    for index, (row, count) in enumerate(zip(rows, counts)):
        y = top + index * row_h
        if index:
            scene.line(4, y, W - 4, y, stroke=1)
        scene.text(label_w / 2, y + row_h / 2, wrap(str(row.get('label') or ''), 12, label_w - 10, most=1)[0]
                   if row.get('label') else '', size=12, bold=False)
        if not row.get('child') and part.get('picture'):
            for k in range(count):
                scene.picture(part['picture'], label_w + 10 + k * (size + 6), y + 5, size, size)
    # The key under the table: one picture = N.
    if part.get('picture'):
        y = top + row_h * len(rows) + 10
        scene.rect(W - 170, y, 166, 30, stroke=1.2, radius=4)
        scene.picture(part['picture'], W - 162, y + 3, 24, 24)
        scene.text(W - 130, y + 15, f'= {per}', size=14, anchor='start')
    return scene


SCENES = {'number_bond': number_bond_scene, 'bar_model': bar_model_scene, 'graph': graph_scene}

"""Smart creation: pictures drawn by our own code, so no picture file and no outside service is needed.

A paper refers to one as ``{"make": "<kind>", ...}`` anywhere a picture name is accepted. ``MAKERS`` is
the one list of kinds and their fields; the editor's "Create" tab is built from it.

Like the layouts, a maker never raises on odd values: it draws its nearest sensible picture.
"""
import math
from typing import Any, Callable, Dict, List, Optional, Tuple

from .scene import INK, Scene

SHADE = '#cbd5e1'


def _int(value: Any, default: int, low: int, high: int) -> int:
    try:
        return max(low, min(high, int(value)))
    except (TypeError, ValueError):
        return default


def _num(value: Any, default: float) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return default
    return number if math.isfinite(number) else default


def _label(value: float) -> str:
    return str(int(value)) if float(value).is_integer() else f'{value:g}'


def _ring(cx: float, cy: float, r: float, sides: int, start_deg: float = -90) -> List[Tuple[float, float]]:
    return [
        (cx + r * math.cos(math.radians(start_deg + 360 * i / sides)),
         cy + r * math.sin(math.radians(start_deg + 360 * i / sides)))
        for i in range(sides)
    ]


POLYGON_SIDES = {'triangle': 3, 'pentagon': 5, 'hexagon': 6, 'octagon': 8}
SHAPES = ['circle', 'oval', 'square', 'rectangle', 'triangle', 'diamond', 'pentagon', 'hexagon', 'octagon', 'star']


def shape(spec: Dict[str, Any]) -> Scene:
    """One flat shape, with an optional word or number written inside it."""
    name = spec.get('shape') if spec.get('shape') in SHAPES else 'circle'
    wide = name in ('oval', 'rectangle')
    scene = Scene(150 if wide else 100, 100)
    cx, cy = scene.width / 2, 50
    if name == 'circle':
        scene.circle(cx, cy, 45, stroke=2.5)
    elif name == 'oval':
        scene.ellipse(cx, cy, 70, 44, stroke=2.5)
    elif name == 'square':
        scene.rect(6, 6, 88, 88, stroke=2.5)
    elif name == 'rectangle':
        scene.rect(5, 10, 140, 80, stroke=2.5)
    elif name == 'diamond':
        scene.polygon([(cx, 4), (92, cy), (cx, 96), (8, cy)], stroke=2.5)
    elif name == 'star':
        outer, inner = _ring(cx, 53, 47, 5), _ring(cx, 53, 19, 5, start_deg=-54)
        scene.polygon([point for pair in zip(outer, inner) for point in pair], stroke=2.5)
    else:
        sides = POLYGON_SIDES[name]
        scene.polygon(_ring(cx, 56 if sides == 3 else 50, 50 if sides == 3 else 46, sides), stroke=2.5)
    if spec.get('label'):
        scene.text(cx, 58 if name == 'triangle' else cy, str(spec['label'])[:6], size=30)
    return scene


def repeat(spec: Dict[str, Any]) -> Scene:
    """The same picture several times, in rows: "5 stars", "12 apples in rows of 4"."""
    count = _int(spec.get('count'), 3, 1, 40)
    per_row = _int(spec.get('per_row'), min(count, 10), 1, 10)
    cell, gap = 60, 10
    rows = math.ceil(count / per_row)
    scene = Scene(per_row * (cell + gap) - gap, rows * (cell + gap) - gap)
    inner = spec.get('picture')
    if isinstance(inner, dict) and inner.get('make') == 'repeat':
        # 40 x 40 x 40 ... : a few nested lines of paper data could ask for millions of shapes.
        inner = ''
    for index in range(count):
        scene.picture(inner or '', (index % per_row) * (cell + gap), (index // per_row) * (cell + gap), cell, cell)
    return scene


def clock(spec: Dict[str, Any]) -> Scene:
    """A clock face. ``time`` like "3:30". ``hands`` false leaves it empty for "draw the hands"."""
    scene = Scene(200, 200)
    cx = cy = 100
    scene.circle(cx, cy, 96, stroke=3)
    for hour in range(1, 13):
        angle = math.radians(hour * 30 - 90)
        cos, sin = math.cos(angle), math.sin(angle)
        scene.line(cx + 88 * cos, cy + 88 * sin, cx + 95 * cos, cy + 95 * sin, stroke=2.5)
        if spec.get('numbers', True):
            scene.text(cx + 72 * cos, cy + 72 * sin, hour, size=20)
    if spec.get('hands', True):
        hours, _, minutes = str(spec.get('time') or '12:00').partition(':')
        hour, minute = _int(hours, 12, 0, 23) % 12, _int(minutes, 0, 0, 59)
        for length, width, degrees in ((70, 3, minute * 6), (46, 5.5, hour * 30 + minute / 2)):
            angle = math.radians(degrees - 90)
            scene.line(cx, cy, cx + length * math.cos(angle), cy + length * math.sin(angle), stroke=width)
    scene.circle(cx, cy, 5, fill=INK)
    return scene


def fraction(spec: Dict[str, Any]) -> Scene:
    """A circle or a bar cut into equal parts, some shaded: 3 of 4 is three quarters."""
    parts = _int(spec.get('parts'), 4, 1, 12)
    shaded = _int(spec.get('shaded'), 1, 0, parts)
    if spec.get('shape') == 'bar':
        cell = 240 / parts
        scene = Scene(244, 64)
        for index in range(parts):
            scene.rect(2 + index * cell, 2, cell, 60, stroke=2.5, fill=SHADE if index < shaded else None)
        return scene
    scene = Scene(200, 200)
    cx = cy = 100
    radius = 95
    for index in range(shaded):
        start, end = 360 * index / parts - 90, 360 * (index + 1) / parts - 90
        steps = max(2, int((end - start) / 6))
        arc = [(cx + radius * math.cos(math.radians(start + (end - start) * s / steps)),
                cy + radius * math.sin(math.radians(start + (end - start) * s / steps))) for s in range(steps + 1)]
        scene.polygon([(cx, cy), *arc], stroke=0.8, fill=SHADE, color=SHADE)
    scene.circle(cx, cy, radius, stroke=3)
    if parts > 1:
        for index in range(parts):
            angle = math.radians(360 * index / parts - 90)
            scene.line(cx, cy, cx + radius * math.cos(angle), cy + radius * math.sin(angle), stroke=2.5)
    return scene


def number_line(spec: Dict[str, Any]) -> Scene:
    """A number line with ticks. Numbers listed in ``hide`` print as an empty box to fill in."""
    start, step = _num(spec.get('start'), 0), abs(_num(spec.get('step'), 1)) or 1
    end = _num(spec.get('end'), start + 10 * step)
    ticks = _int(round((end - start) / step), 10, 1, 20)
    hidden = set()
    for value in spec.get('hide') or []:
        hidden.add(round(_num(value, float('nan')), 6))
    scene = Scene(640, 76)
    left, right, y = 30, 610, 22
    scene.line(8, y, 632, y, stroke=2.5)
    scene.polygon([(2, y), (12, y - 6), (12, y + 6)], fill=INK)
    scene.polygon([(638, y), (628, y - 6), (628, y + 6)], fill=INK)
    for index in range(ticks + 1):
        x = left + (right - left) * index / ticks
        value = start + index * step
        scene.line(x, y - 9, x, y + 9, stroke=2.5)
        if round(value, 6) in hidden:
            scene.rect(x - 13, y + 20, 26, 26, stroke=1.6)
        else:
            scene.text(x, y + 33, _label(value), size=17)
    return scene


def ten_frame(spec: Dict[str, Any]) -> Scene:
    """Two rows of five boxes with counters in some of them; over ten starts a second frame."""
    filled = _int(spec.get('filled'), 5, 0, 20)
    frames = 2 if filled > 10 else 1
    cell, gap = 40, 24
    scene = Scene(frames * 5 * cell + (frames - 1) * gap + 4, 2 * cell + 4)
    for frame in range(frames):
        left = 2 + frame * (5 * cell + gap)
        for index in range(10):
            x, y = left + (index % 5) * cell, 2 + (index // 5) * cell
            scene.rect(x, y, cell, cell, stroke=2)
            if frame * 10 + index < filled:
                scene.circle(x + cell / 2, y + cell / 2, 13, fill=INK)
    return scene


_PIPS = {
    1: [(0, 0)],
    2: [(-1, -1), (1, 1)],
    3: [(-1, -1), (0, 0), (1, 1)],
    4: [(-1, -1), (1, -1), (-1, 1), (1, 1)],
    5: [(-1, -1), (1, -1), (0, 0), (-1, 1), (1, 1)],
    6: [(-1, -1), (1, -1), (-1, 0), (1, 0), (-1, 1), (1, 1)],
}


def dice(spec: Dict[str, Any]) -> Scene:
    scene = Scene(100, 100)
    scene.rect(4, 4, 92, 92, stroke=3, radius=14)
    for dx, dy in _PIPS[_int(spec.get('value'), 1, 1, 6)]:
        scene.circle(50 + dx * 25, 50 + dy * 25, 8, fill=INK)
    return scene


def tally(spec: Dict[str, Any]) -> Scene:
    """Tally marks in bundles of five."""
    count = _int(spec.get('count'), 5, 1, 30)
    groups = math.ceil(count / 5)
    scene = Scene(groups * 78 - 14, 70)
    for group in range(groups):
        left = group * 78 + 8
        in_group = min(5, count - group * 5)
        for stick in range(min(4, in_group)):
            scene.line(left + stick * 14, 8, left + stick * 14, 62, stroke=3)
        if in_group == 5:
            scene.line(left - 8, 54, left + 50, 16, stroke=3)
    return scene


def grid(spec: Dict[str, Any]) -> Scene:
    """Squared paper, for drawing shapes, bar charts or graphs."""
    rows, cols = _int(spec.get('rows'), 8, 1, 30), _int(spec.get('cols'), 8, 1, 30)
    cell = 20
    scene = Scene(cols * cell + 2, rows * cell + 2)
    for row in range(rows + 1):
        scene.line(1, 1 + row * cell, 1 + cols * cell, 1 + row * cell, stroke=0.9)
    for col in range(cols + 1):
        scene.line(1 + col * cell, 1, 1 + col * cell, 1 + rows * cell, stroke=0.9)
    return scene


PLACE_NAMES = ['O', 'T', 'H', 'Th', 'TTh']
# Scene units in one printed centimetre (the page's 174 mm are 660 units): rulers print at true size.
CM = 660 / 17.4


def abacus(spec: Dict[str, Any]) -> Scene:
    """Rods on a stand with beads for each digit (Phase 5): "what number does the abacus show", or empty rods
    (``empty``) for the child to draw the beads."""
    number = _int(spec.get('number'), 0, 0, 99999)
    digits = [int(d) for d in str(number)]
    rods = max(len(digits), _int(spec.get('rods'), 3, 2, 5))
    digits = [0] * (rods - len(digits)) + digits
    gap, bead_h = 56, 13
    width = rods * gap + 20
    scene = Scene(width, 196 if spec.get('labels', True) is not False else 172)
    base_y = 160
    scene.rect(4, base_y, width - 8, 12, stroke=2, radius=3, fill=SHADE)
    for index, digit in enumerate(digits):
        x = 10 + gap / 2 + index * gap
        scene.line(x, 12, x, base_y, stroke=3)
        if not spec.get('empty'):
            for bead in range(digit):
                scene.ellipse(x, base_y - 8 - bead * bead_h, 18, 6.2, stroke=1.6, fill='#ffffff')
        if spec.get('labels', True) is not False:
            scene.text(x, 186, PLACE_NAMES[rods - 1 - index], size=19)
    return scene


def ruler(spec: Dict[str, Any]) -> Scene:
    """A ruler marked in centimetres (and millimetres), or a plain line of a given length. Both print at true size
    (``parts_html`` / ``parts_docx`` never scale them), so a child can measure them with a real ruler."""
    cm = _int(spec.get('cm'), 10, 1, 15)
    unit = CM
    if spec.get('style') == 'line':
        scene = Scene(cm * unit + 20, 46)
        scene.line(10, 16, 10 + cm * unit, 16, stroke=2.5)
        scene.line(10, 8, 10, 24, stroke=2)
        scene.line(10 + cm * unit, 8, 10 + cm * unit, 24, stroke=2)
        scene.text(10 + cm * unit / 2, 36, f'{cm} cm', size=14, bold=False)
        return scene
    scene = Scene(cm * unit + 40, 64)
    scene.rect(4, 4, cm * unit + 32, 56, stroke=1.6, radius=4)
    left = 20
    for mm in range(cm * 10 + 1):
        x = left + mm * unit / 10
        tall = 20 if mm % 10 == 0 else 13 if mm % 5 == 0 else 8
        scene.line(x, 4, x, 4 + tall, stroke=1.6 if mm % 10 == 0 else 0.9)
        if mm % 10 == 0 and spec.get('numbers', True) is not False:
            scene.text(x, 36, str(mm // 10), size=13)
    scene.text(cm * unit + 26, 50, 'cm', size=10, bold=False)
    return scene


def thermometer(spec: Dict[str, Any]) -> Scene:
    """A thermometer with a °C scale. The liquid shows ``temperature``; with ``blank`` the tube is empty for the
    child to colour in the reading."""
    low, high = _num(spec.get('low'), 0), _num(spec.get('high'), 50)
    if high <= low:
        high = low + 50
    step = abs(_num(spec.get('step'), 10)) or 10
    ticks = min(20, max(1, round((high - low) / step)))
    temperature = min(high, max(low, _num(spec.get('temperature'), low)))
    top, bottom, x = 14, 170, 34
    scene = Scene(120, 220)
    scene.rect(x - 9, top - 8, 18, bottom - top + 14, stroke=2, radius=9, fill='#ffffff')
    scene.circle(x, bottom + 24, 19, stroke=2, fill='#ffffff' if spec.get('blank') else '#dc2626')
    if not spec.get('blank'):
        level = bottom - (bottom - top) * (temperature - low) / (high - low)
        scene.rect(x - 4.5, level, 9, bottom - level + 12, stroke=0.01, fill='#dc2626', color='#dc2626')
    for index in range(ticks + 1):
        y = bottom - (bottom - top) * index / ticks
        scene.line(x + 9, y, x + 22, y, stroke=1.6)
        scene.text(x + 26, y, _label(low + index * step), size=17, bold=False, anchor='start')
        if index < ticks:
            mid = y - (bottom - top) / ticks / 2
            scene.line(x + 9, mid, x + 15, mid, stroke=1)
    scene.text(x + 26, bottom + 26, '°C', size=17, anchor='start')
    return scene


# ``fields`` describes what the editor asks for: name -> {type, and limits or choices}.
def angle(spec: Dict[str, Any]) -> Scene:
    """Two arms meeting at a point (Phase 6), with the arc between them and, if asked, the size written in it and a
    protractor under it to measure with."""
    degrees = _int(spec.get('degrees'), 60, 0, 360)
    protractor = bool(spec.get('protractor'))
    arm = 150
    scene = Scene(380, 230 if protractor or degrees > 180 else 200)
    cx, cy = 190, (180 if degrees <= 180 else 115)
    if protractor:
        cy = 190
        scene.polygon([(cx - 170, cy)] + [(cx + 170 * math.cos(math.radians(180 + a)), cy + 170 * math.sin(math.radians(180 + a)))
                                           for a in range(0, 181, 6)], stroke=1.2, fill='#f8fafc')
        for a in range(0, 181, 10):
            rad = math.radians(180 + a)
            inner = 156 if a % 30 else 148
            scene.line(cx + inner * math.cos(rad), cy + inner * math.sin(rad), cx + 170 * math.cos(rad), cy + 170 * math.sin(rad),
                       stroke=1)
            if a % 30 == 0:
                # Counted from the right, where the angle's first arm lies, so the arm points at its own size.
                scene.text(cx + 136 * math.cos(rad), cy + 136 * math.sin(rad), str(180 - a), size=10, bold=False)
    end = math.radians(-degrees)
    scene.line(cx, cy, cx + arm, cy, stroke=2.6)
    scene.line(cx, cy, cx + arm * math.cos(end), cy + arm * math.sin(end), stroke=2.6)
    if spec.get('arc', True) is not False and degrees:
        r = 34
        steps = max(2, degrees // 6)
        points = [(cx + r * math.cos(math.radians(-degrees * i / steps)), cy + r * math.sin(math.radians(-degrees * i / steps)))
                  for i in range(steps + 1)]
        for (x1, y1), (x2, y2) in zip(points, points[1:]):
            scene.line(x1, y1, x2, y2, stroke=1.6)
    if spec.get('show_degrees') and degrees:
        mid = math.radians(-degrees / 2)
        scene.text(cx + 58 * math.cos(mid), cy + 58 * math.sin(mid), f'{degrees}°', size=15)
    scene.circle(cx, cy, 3, stroke=1, fill=INK)
    return scene


COIN_VALUES = (1, 2, 5, 10)
NOTE_COLOURS = {10: '#bbf7d0', 20: '#fed7aa', 50: '#e9d5ff', 100: '#fecaca', 500: '#86efac', 1000: '#bfdbfe', 5000: '#e7d3b5'}


def coins_notes(spec: Dict[str, Any]) -> Scene:
    """Pakistani rupee coins and notes drawn plainly by the app, the value written on each (Phase 6). Not copies of
    real money: a coin is a ringed circle, a note a coloured card. Rs 10 is a note unless ``ten_as`` is "coin"."""
    values = []
    for value in spec.get('values') or []:
        number = _int(value, 0, 0, 5000)
        if number in COIN_VALUES or number in NOTE_COLOURS:
            values.append(number)
    values = values[:12] or [10, 5, 1]
    ten_coin = spec.get('ten_as') == 'coin'
    is_coin = [v in (1, 2, 5) or (v == 10 and ten_coin) for v in values]
    widths = [62 if coin else 128 for coin in is_coin]
    per_row_w, x, y, rows = 600, 0.0, 0.0, [[]]
    for i, w in enumerate(widths):
        if x + w > per_row_w and rows[-1]:
            rows.append([])
            x = 0
        rows[-1].append(i)
        x += w + 12
    row_h = 74
    scene = Scene(per_row_w + 12, len(rows) * row_h + 8)
    for r, row in enumerate(rows):
        x = 6.0
        for i in row:
            value, top = values[i], 6 + r * row_h
            if is_coin[i]:
                scene.circle(x + 31, top + 31, 29, stroke=2, fill='#e5e7eb' if value in (1, 2) else '#fde68a')
                scene.circle(x + 31, top + 31, 23, stroke=1, color='#94a3b8')
                scene.text(x + 31, top + 25, str(value), size=18)
                scene.text(x + 31, top + 42, 'Rs', size=10, bold=False)
            else:
                scene.rect(x, top + 2, 128, 60, stroke=1.8, radius=5, fill=NOTE_COLOURS[value])
                scene.rect(x + 6, top + 8, 116, 48, stroke=1, radius=3, color='#64748b')
                scene.circle(x + 96, top + 32, 16, stroke=1, color='#64748b')
                scene.text(x + 42, top + 32, f'Rs {value}', size=17)
            x += widths[i] + 12
    return scene


def maze(spec: Dict[str, Any]) -> Scene:
    """A square maze with one way through (Phase 6), from the gap at the top left to the gap at the bottom right. The
    same ``seed`` always gives the same maze; ``solution`` draws the way through, for the answer key."""
    import random
    n = _int(spec.get('size'), 8, 5, 15)
    rng = random.Random(f"maze|{n}|{_int(spec.get('seed'), 0, 0, 100000)}")
    cell = 300 / n
    # Walls: right[r][c] is the wall east of the cell, down[r][c] the wall south of it. A depth-first walk opens them.
    right = [[True] * n for _ in range(n)]
    down = [[True] * n for _ in range(n)]
    seen, stack, parent = {(0, 0)}, [(0, 0)], {}
    while stack:
        r, c = stack[-1]
        steps = [(r + dr, c + dc) for dr, dc in ((0, 1), (1, 0), (0, -1), (-1, 0))
                 if 0 <= r + dr < n and 0 <= c + dc < n and (r + dr, c + dc) not in seen]
        if not steps:
            stack.pop()
            continue
        nr, nc = rng.choice(steps)
        if nr == r:
            right[r][min(c, nc)] = False
        else:
            down[min(r, nr)][c] = False
        parent[(nr, nc)] = (r, c)
        seen.add((nr, nc))
        stack.append((nr, nc))
    pad = 24
    scene = Scene(300 + 2 * pad, 300 + 2 * pad)
    x0 = y0 = pad
    if spec.get('solution'):
        path, at = [(n - 1, n - 1)], (n - 1, n - 1)
        while at in parent:
            at = parent[at]
            path.append(at)
        for (r1, c1), (r2, c2) in zip(path, path[1:]):
            scene.line(x0 + (c1 + 0.5) * cell, y0 + (r1 + 0.5) * cell, x0 + (c2 + 0.5) * cell, y0 + (r2 + 0.5) * cell,
                       stroke=3, color='#dc2626')
    scene.line(x0 + cell, y0, x0 + n * cell, y0, stroke=2.4)
    scene.line(x0, y0, x0, y0 + n * cell, stroke=2.4)
    scene.line(x0, y0 + n * cell, x0 + (n - 1) * cell, y0 + n * cell, stroke=2.4)
    scene.line(x0 + n * cell, y0, x0 + n * cell, y0 + n * cell, stroke=2.4)
    for r in range(n):
        for c in range(n):
            if right[r][c] and c < n - 1:
                scene.line(x0 + (c + 1) * cell, y0 + r * cell, x0 + (c + 1) * cell, y0 + (r + 1) * cell, stroke=2)
            if down[r][c] and r < n - 1:
                scene.line(x0 + c * cell, y0 + (r + 1) * cell, x0 + (c + 1) * cell, y0 + (r + 1) * cell, stroke=2)
    start, end = str(spec.get('start') or ''), str(spec.get('end') or '')
    if start:
        scene.text(x0 + cell / 2, y0 - 11, start, size=12)
    if end:
        scene.text(x0 + (n - 0.5) * cell, y0 + n * cell + 12, end, size=12)
    return scene


# Outlines for dot-to-dot, drawn for the app (decision 6), in a 100 x 100 box, clockwise from the top.
DOT_SHAPES: Dict[str, List[Tuple[float, float]]] = {
    'star': [(50, 4), (61, 37), (96, 37), (68, 58), (79, 92), (50, 71), (21, 92), (32, 58), (4, 37), (39, 37)],
    'house': [(50, 6), (90, 44), (90, 94), (60, 94), (60, 66), (40, 66), (40, 94), (10, 94), (10, 44)],
    'fish': [(30, 30), (52, 22), (72, 30), (84, 44), (96, 30), (92, 50), (96, 70), (84, 56), (72, 70), (52, 78), (30, 70),
             (14, 58), (8, 50), (14, 42)],
    'boat': [(46, 6), (84, 54), (94, 60), (78, 86), (22, 86), (6, 60), (46, 60)],
    'cat': [(24, 14), (38, 30), (62, 30), (76, 14), (80, 40), (86, 58), (78, 80), (60, 92), (40, 92), (22, 80), (14, 58),
            (20, 40)],
    'tree': [(50, 4), (78, 40), (64, 40), (88, 76), (56, 76), (56, 96), (44, 96), (44, 76), (12, 76), (36, 40), (22, 40)],
    'kite': [(50, 4), (84, 38), (50, 86), (16, 38)],
    'car': [(30, 30), (66, 30), (80, 52), (94, 56), (94, 78), (6, 78), (6, 56), (18, 52)],
    'umbrella': [(50, 8), (78, 14), (94, 40), (76, 36), (56, 40), (56, 86), (48, 94), (38, 88), (46, 84), (46, 40), (26, 36), (6, 40), (22, 14)],
    'butterfly': [(50, 30), (66, 10), (90, 12), (92, 38), (70, 50), (88, 64), (82, 88), (60, 82), (50, 64), (40, 82),
                  (18, 88), (12, 64), (30, 50), (8, 38), (10, 12), (34, 10)],
}


def _curve(points: int, fx, fy) -> List[Tuple[float, float]]:
    return [(fx(2 * math.pi * i / points), fy(2 * math.pi * i / points)) for i in range(points)]


DOT_SHAPES['heart'] = _curve(14, lambda a: 50 + 44 * math.sin(a) ** 3,
                             lambda a: 46 - 3 * (13 * math.cos(a) - 5 * math.cos(2 * a) - 2 * math.cos(3 * a) - math.cos(4 * a)))
DOT_SHAPES['apple'] = [(50, 24), (64, 16), (82, 22), (92, 42), (88, 66), (76, 86), (60, 94), (50, 88), (40, 94), (24, 86),
                       (12, 66), (8, 42), (18, 22), (36, 16)]


def dot_to_dot(spec: Dict[str, Any]) -> Scene:
    """Numbered dots round one of the app's outlines (Phase 6); the child joins them in order. ``step`` counts in 1s,
    2s, 5s or 10s from ``start``; ``lines`` draws the joined outline (for the answer key or an example)."""
    shape = spec.get('shape') if spec.get('shape') in DOT_SHAPES else 'star'
    step = _int(spec.get('step'), 1, 1, 10)
    start = _int(spec.get('start'), 1, 0, 1000)
    points = [(14 + x * 2.6, 14 + y * 2.6) for x, y in DOT_SHAPES[shape]]
    scene = Scene(290, 290)
    if spec.get('lines'):
        scene.polygon(points, stroke=1.6, color='#94a3b8')
    cx = sum(x for x, _y in points) / len(points)
    cy = sum(y for _x, y in points) / len(points)
    for index, (x, y) in enumerate(points):
        scene.circle(x, y, 3.4, stroke=1, fill=INK)
        dx, dy = x - cx, y - cy
        length = math.hypot(dx, dy) or 1
        scene.text(x + dx / length * 13, y + dy / length * 13, str(start + index * step), size=11, bold=index == 0)
    return scene


MAKERS: Dict[str, Dict[str, Any]] = {
    'shape': {'label': 'Shape', 'draw': shape, 'fields': {
        'shape': {'type': 'choice', 'choices': SHAPES},
        'label': {'type': 'text', 'optional': True},
    }},
    'repeat': {'label': 'Repeat a picture', 'draw': repeat, 'fields': {
        'picture': {'type': 'picture'},
        'count': {'type': 'int', 'min': 1, 'max': 40},
        'per_row': {'type': 'int', 'min': 1, 'max': 10, 'optional': True},
    }},
    'clock': {'label': 'Clock', 'draw': clock, 'fields': {
        'time': {'type': 'text', 'example': '3:30'},
        'hands': {'type': 'bool', 'optional': True},
        'numbers': {'type': 'bool', 'optional': True},
    }},
    'fraction': {'label': 'Fraction', 'draw': fraction, 'fields': {
        'shape': {'type': 'choice', 'choices': ['circle', 'bar']},
        'parts': {'type': 'int', 'min': 1, 'max': 12},
        'shaded': {'type': 'int', 'min': 0, 'max': 12},
    }},
    'number_line': {'label': 'Number line', 'draw': number_line, 'fields': {
        'start': {'type': 'number'},
        'end': {'type': 'number'},
        'step': {'type': 'number', 'optional': True},
        'hide': {'type': 'numbers', 'optional': True},
    }},
    'ten_frame': {'label': 'Ten frame', 'draw': ten_frame, 'fields': {
        'filled': {'type': 'int', 'min': 0, 'max': 20},
    }},
    'dice': {'label': 'Dice', 'draw': dice, 'fields': {
        'value': {'type': 'int', 'min': 1, 'max': 6},
    }},
    'tally': {'label': 'Tally marks', 'draw': tally, 'fields': {
        'count': {'type': 'int', 'min': 1, 'max': 30},
    }},
    'grid': {'label': 'Squared paper', 'draw': grid, 'fields': {
        'rows': {'type': 'int', 'min': 1, 'max': 30},
        'cols': {'type': 'int', 'min': 1, 'max': 30},
    }},
    # Question Parts Phase 5, batch 5c
    'abacus': {'label': 'Abacus', 'draw': abacus, 'fields': {
        'number': {'type': 'int', 'min': 0, 'max': 99999},
        'rods': {'type': 'int', 'min': 2, 'max': 5, 'optional': True},
        'labels': {'type': 'bool', 'optional': True},
        'empty': {'type': 'bool', 'optional': True},
    }},
    'ruler': {'label': 'Ruler or line', 'draw': ruler, 'fields': {
        'cm': {'type': 'int', 'min': 1, 'max': 15},
        'style': {'type': 'choice', 'choices': ['ruler', 'line']},
        'numbers': {'type': 'bool', 'optional': True},
    }},
    'thermometer': {'label': 'Thermometer', 'draw': thermometer, 'fields': {
        'temperature': {'type': 'number'},
        'low': {'type': 'number', 'optional': True},
        'high': {'type': 'number', 'optional': True},
        'step': {'type': 'number', 'optional': True},
        'blank': {'type': 'bool', 'optional': True},
    }},
    # Question Parts Phase 6, batch 6b
    'angle': {'label': 'Angle', 'draw': angle, 'fields': {
        'degrees': {'type': 'int', 'min': 0, 'max': 360},
        'arc': {'type': 'bool', 'optional': True},
        'show_degrees': {'type': 'bool', 'optional': True},
        'protractor': {'type': 'bool', 'optional': True},
    }},
    'coins_notes': {'label': 'Coins and notes', 'draw': coins_notes, 'fields': {
        'values': {'type': 'numbers', 'example': '100, 50, 10, 5, 2'},
        'ten_as': {'type': 'choice', 'choices': ['note', 'coin'], 'optional': True},
    }},
    # Question Parts Phase 6, batch 6c
    'maze': {'label': 'Maze', 'draw': maze, 'fields': {
        'size': {'type': 'int', 'min': 5, 'max': 15},
        'seed': {'type': 'int', 'min': 0, 'max': 100000, 'optional': True},
        'start': {'type': 'text', 'optional': True},
        'end': {'type': 'text', 'optional': True},
        'solution': {'type': 'bool', 'optional': True},
    }},
    'dot_to_dot': {'label': 'Dot to dot', 'draw': dot_to_dot, 'fields': {
        'shape': {'type': 'choice', 'choices': sorted(DOT_SHAPES)},
        'step': {'type': 'choice', 'choices': [1, 2, 5, 10], 'optional': True},
        'start': {'type': 'int', 'min': 0, 'max': 1000, 'optional': True},
        'lines': {'type': 'bool', 'optional': True},
    }},
}


def make(spec: Dict[str, Any]) -> Optional[Scene]:
    """The drawing for ``{"make": kind, ...}``, or None when the kind is not known."""
    maker = MAKERS.get(spec.get('make')) if isinstance(spec, dict) else None
    if maker is None:
        return None
    draw: Callable[..., Scene] = maker['draw']
    return draw(spec)


def makers_for_api() -> List[Dict[str, Any]]:
    return [{'kind': kind, 'label': maker['label'], 'fields': maker['fields']} for kind, maker in MAKERS.items()]

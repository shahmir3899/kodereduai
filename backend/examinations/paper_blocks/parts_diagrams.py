"""Wave 3 diagrams as scenes (docs/QUESTION_PARTS_PHASE6.md, batch 6a): Venn diagram, flow / cycle, timeline and
mind map. Each is drawn once as a ``Scene``, so the page (SVG) and Word (PNG) show the same thing; an Urdu paper gets
the mirrored scene (a flow then runs from the right).

A box a teacher leaves for the child is drawn empty with a small grey number, and the answer key lists the missing
text by that number.
"""
import math
from typing import Any, Dict, List, Tuple

from .layouts import RULE_GREY, SCENE_WIDTH as W
from .scene import Scene

GREY = '#64748b'
TEXT_SIZE = 13
LINE_STEP = 16


def wrap(text: str, size: float, width: float, most: int = 4) -> List[str]:
    """Text split into lines that fit ``width`` scene units (a rough letter width; the drawing never measures fonts).
    Past ``most`` lines the rest is cut with '…'."""
    per_line = max(4, int(width / (size * 0.55)))
    lines: List[str] = []
    for word in str(text or '').split():
        while len(word) > per_line:
            lines.append(word[:per_line])
            word = word[per_line:]
        if lines and len(lines[-1]) + 1 + len(word) <= per_line:
            lines[-1] += ' ' + word
        else:
            lines.append(word)
    if len(lines) > most:
        lines = lines[:most]
        lines[-1] = lines[-1][:per_line - 1] + '…'
    return lines


def _lines(scene: Scene, cx: float, cy: float, lines: List[str], size: float = TEXT_SIZE, bold=False, color=None) -> None:
    """Lines of text centred on (cx, cy)."""
    step = size * 1.25
    top = cy - step * (len(lines) - 1) / 2
    for i, line in enumerate(lines):
        kwargs = {'color': color} if color else {}
        scene.text(cx, top + i * step, line, size=size, bold=bold, **kwargs)


def _arrow(scene: Scene, x1, y1, x2, y2, head=9.0, stroke=1.6) -> None:
    scene.line(x1, y1, x2, y2, stroke=stroke)
    angle = math.atan2(y2 - y1, x2 - x1)
    left = (x2 - head * math.cos(angle - 0.42), y2 - head * math.sin(angle - 0.42))
    right = (x2 - head * math.cos(angle + 0.42), y2 - head * math.sin(angle + 0.42))
    scene.polygon([(x2, y2), left, right], stroke=1, fill='#1f2937')


def _edge(cx, cy, w, h, tx, ty) -> Tuple[float, float]:
    """Where the line from a box's centre towards (tx, ty) leaves the box."""
    dx, dy = tx - cx, ty - cy
    if not dx and not dy:
        return cx, cy
    k = min((w / 2) / abs(dx) if dx else math.inf, (h / 2) / abs(dy) if dy else math.inf)
    return cx + dx * k, cy + dy * k


def _number(scene: Scene, x: float, y: float, n: int) -> None:
    scene.text(x, y, str(n), size=9, bold=True, anchor='start', color=GREY)


def blank_numbers(items: List[Dict[str, Any]], is_blank) -> Dict[int, int]:
    """Item index -> the number printed on its empty box (1, 2, 3 in print order)."""
    out, n = {}, 0
    for index, item in enumerate(items):
        if is_blank(item):
            n += 1
            out[index] = n
    return out


def _dicts(value: Any) -> List[Dict[str, Any]]:
    return [v if isinstance(v, dict) else {} for v in value or []] if isinstance(value, list) else []


# ---------------------------------------------------------------- Venn diagram

def _venn_geometry(count: int):
    """(circle centres, radius, region points) in a scene 660 wide."""
    if count == 3:
        r = 105
        cx, cy = W / 2, 175
        centres = [(cx - 62, cy - 38), (cx + 62, cy - 38), (cx, cy + 62)]
        points = {'1': (cx - 112, cy - 70), '2': (cx + 112, cy - 70), '3': (cx, cy + 122), '12': (cx, cy - 92),
                  '13': (cx - 66, cy + 40), '23': (cx + 66, cy + 40), '123': (cx, cy + 4)}
        return centres, r, points, 390
    r = 118
    cx, cy = W / 2, 150
    centres = [(cx - 72, cy), (cx + 72, cy)]
    points = {'1': (cx - 125, cy), '2': (cx + 125, cy), '12': (cx, cy)}
    return centres, r, points, 300


def venn_scene(part: Dict[str, Any]) -> Scene:
    circles = [str(c) for c in part.get('circles') or []][:3] if isinstance(part.get('circles'), list) else []
    count = 3 if len(circles) == 3 else 2
    entries = _dicts(part.get('entries'))
    to_sort = [e for e in entries if not e.get('given') and str(e.get('text') or '').strip()]
    given = [e for e in entries if e.get('given') and str(e.get('text') or '').strip()]
    outside = [e for e in given if e.get('region') == 'out']
    # The items to sort sit in a dashed box above the circles, like a word bank: each word in its own slot, so they
    # never run together.
    words = [str(e['text']).strip() for e in to_sort]
    per_line = max(1, min(len(words), int((W - 40) // max(70, max([len(w) for w in words] + [1]) * TEXT_SIZE * 0.6 + 24)))) if words else 1
    sort_rows = [words[i:i + per_line] for i in range(0, len(words), per_line)]
    top = (len(sort_rows) * (LINE_STEP + 6) + 22) if sort_rows else 0
    centres, r, points, height = _venn_geometry(count)
    scene = Scene(W, top + height)
    if sort_rows:
        scene.rect(14, 4, W - 28, top - 12, stroke=1.2, dash=True, radius=6, color='#94a3b8')
        slot = (W - 40) / per_line
        for line_no, row in enumerate(sort_rows):
            y = 4 + 11 + LINE_STEP / 2 + line_no * (LINE_STEP + 6)
            for c, word in enumerate(row):
                scene.text(20 + slot * (c + 0.5) + (per_line - len(row)) * slot / 2, y, word, size=TEXT_SIZE, bold=True)
    scene.rect(4, top + 4, W - 8, height - 8, stroke=1.2, radius=8)
    for (x, y), name in zip(centres, circles + [''] * 3):
        scene.circle(x, top + y, r, stroke=2)
    for index, (x, y) in enumerate(centres[:count]):
        name = circles[index] if index < len(circles) else ''
        if not name:
            continue
        below = count == 3 and index == 2
        ly = top + y + (r + 14 if below else -r - 12)
        scene.text(x, ly, name, size=15, bold=True)
    placed: Dict[str, List[str]] = {}
    for entry in given:
        region = entry.get('region')
        if region in points and (count == 3 or '3' not in region):
            placed.setdefault(region, []).append(str(entry['text']).strip())
    for region, words in placed.items():
        x, y = points[region]
        _lines(scene, x, top + y, words[:5], size=12)
    # Items outside every circle stack in the box's bottom corner, clear of the circles and their names.
    for k, entry in enumerate(outside[:5]):
        scene.text(18, top + height - 20 - (len(outside[:5]) - 1 - k) * LINE_STEP, str(entry['text']).strip(), size=12,
                   bold=False, anchor='start')
    return scene


def venn_answer(part: Dict[str, Any], outside_word: str) -> str:
    """Each region with the items that go there, for the answer key ('' when no item has its place set)."""
    circles = [str(c) for c in part.get('circles') or []] if isinstance(part.get('circles'), list) else []
    groups: Dict[str, List[str]] = {}
    for entry in _dicts(part.get('entries')):
        if entry.get('given') or not str(entry.get('text') or '').strip() or entry.get('region') is None:
            continue
        groups.setdefault(entry['region'], []).append(str(entry['text']).strip())
    out = []
    for region in ['1', '2', '3', '12', '13', '23', '123', 'out']:
        if region not in groups:
            continue
        if region == 'out':
            name = outside_word
        else:
            name = ' + '.join(circles[int(c) - 1] if int(c) - 1 < len(circles) and circles[int(c) - 1] else c
                              for c in region)
        out.append(f'{name}: {", ".join(groups[region])}')
    return '; '.join(out)


# ---------------------------------------------------------------- flow / cycle

BOX_W, BOX_H = 132, 58
# Urdu letters stand taller than English ones, so the smaller words under a branch get room for both.
MORE_STEP = 21


def _box(scene: Scene, cx, cy, step: Dict[str, Any], number) -> None:
    scene.rect(cx - BOX_W / 2, cy - BOX_H / 2, BOX_W, BOX_H, stroke=1.8, radius=8, fill='#ffffff')
    if number is not None:
        _number(scene, cx - BOX_W / 2 + 5, cy - BOX_H / 2 + 8, number)
        return
    _lines(scene, cx, cy, wrap(step.get('text') or '', TEXT_SIZE, BOX_W - 12, most=3))


def flow_scene(part: Dict[str, Any]) -> Scene:
    steps = _dicts(part.get('steps')) or [{}, {}]
    numbers = blank_numbers(steps, lambda s: s.get('blank'))
    n = len(steps)
    layout = part.get('layout') or 'line'
    if layout == 'down':
        gap = 34
        scene = Scene(W, n * BOX_H + (n - 1) * gap + 8)
        centres = [(W / 2, 4 + BOX_H / 2 + i * (BOX_H + gap)) for i in range(n)]
    elif layout == 'cycle':
        radius = max(110, n * 34)
        scene = Scene(W, 2 * radius + BOX_H + 16)
        cx, cy = W / 2, radius + BOX_H / 2 + 8
        rx = min(radius * 1.35, W / 2 - BOX_W / 2 - 6)
        centres = [(cx + rx * math.sin(2 * math.pi * i / n), cy - radius * math.cos(2 * math.pi * i / n)) for i in range(n)]
    else:
        # Across the page, at most 4 to a line; the next line runs back the other way (a snake), so each arrow is short.
        per = min(4, n)
        gap = (W - per * BOX_W) / max(1, per)
        rows = (n + per - 1) // per
        row_h = BOX_H + 40
        scene = Scene(W, rows * row_h - 32)
        centres = []
        for i in range(n):
            r, c = divmod(i, per)
            if r % 2:
                c = per - 1 - c
            centres.append((gap / 2 + BOX_W / 2 + c * (BOX_W + gap), 4 + BOX_H / 2 + r * row_h))
    pairs = list(zip(range(n), range(1, n)))
    if layout == 'cycle' and n > 2:
        pairs.append((n - 1, 0))
    for a, b in pairs:
        (x1, y1), (x2, y2) = centres[a], centres[b]
        sx, sy = _edge(x1, y1, BOX_W + 8, BOX_H + 8, x2, y2)
        ex, ey = _edge(x2, y2, BOX_W + 8, BOX_H + 8, x1, y1)
        _arrow(scene, sx, sy, ex, ey)
    for index, (step, (x, y)) in enumerate(zip(steps, centres)):
        _box(scene, x, y, step, numbers.get(index))
    return scene


# ---------------------------------------------------------------- timeline

def timeline_scene(part: Dict[str, Any]) -> Scene:
    events = _dicts(part.get('events')) or [{}, {}]
    numbers = blank_numbers(events, lambda e: e.get('blank') in ('date', 'text'))
    n = len(events)
    step = (W - 40) / n
    axis = 46
    scene = Scene(W, axis + 22 + 4 * 15 + 6)
    _arrow(scene, 6, axis, W - 4, axis, head=10, stroke=2.4)
    for index, event in enumerate(events):
        x = 20 + step * (index + 0.5)
        scene.line(x, axis - 8, x, axis + 8, stroke=2)
        blank = event.get('blank')
        if blank == 'date':
            scene.line(x - min(36, step / 2 - 4), axis - 16, x + min(36, step / 2 - 4), axis - 16, stroke=1, color=RULE_GREY)
            _number(scene, x - min(36, step / 2 - 4), axis - 28, numbers[index])
        else:
            scene.text(x, axis - 24, wrap(event.get('date') or '', 14, step - 6, most=1)[0] if event.get('date') else '',
                       size=14, bold=True)
        if blank == 'text':
            for k in range(2):
                y = axis + 30 + k * 18
                scene.line(x - step / 2 + 6, y, x + step / 2 - 6, y, stroke=1, color=RULE_GREY)
            _number(scene, x - step / 2 + 6, axis + 18, numbers[index])
        else:
            lines = wrap(event.get('text') or '', 12, step - 8, most=4)
            for k, line in enumerate(lines):
                scene.text(x, axis + 26 + k * 15, line, size=12, bold=False)
    return scene


# ---------------------------------------------------------------- mind map

def mind_map_scene(part: Dict[str, Any]) -> Scene:
    branches = _dicts(part.get('branches')) or [{}, {}, {}, {}]
    numbers = blank_numbers(branches, lambda b: b.get('blank'))
    n = len(branches)
    rx, ry = 225, 125
    heights = [BOX_H + MORE_STEP * len([m for m in b.get('more') or [] if str(m).strip()]) for b in branches]
    tallest = max(heights)
    cx, cy = W / 2, ry + tallest / 2 + 6
    scene = Scene(W, 2 * ry + tallest + 12)
    centres = [(cx + rx * math.sin(2 * math.pi * i / n), cy - ry * math.cos(2 * math.pi * i / n)) for i in range(n)]
    for (x, y), h in zip(centres, heights):
        sx, sy = _edge(cx, cy, 150, 64, x, y)
        ex, ey = _edge(x, y, BOX_W, h, cx, cy)
        scene.line(sx, sy, ex, ey, stroke=2)
    scene.ellipse(cx, cy, 78, 34, stroke=2.4, fill='#ffffff')
    _lines(scene, cx, cy, wrap(part.get('centre') or '', 15, 140, most=2), size=15, bold=True)
    for index, (branch, (x, y), h) in enumerate(zip(branches, centres, heights)):
        scene.rect(x - BOX_W / 2, y - h / 2, BOX_W, h, stroke=1.6, radius=10, fill='#ffffff')
        top = y - h / 2
        if index in numbers:
            _number(scene, x - BOX_W / 2 + 5, top + 8, numbers[index])
        else:
            _lines(scene, x, top + (BOX_H / 2 if not branch.get('more') else BOX_H / 2 - 6),
                   wrap(branch.get('text') or '', TEXT_SIZE, BOX_W - 12, most=2), bold=True)
        more = [str(m).strip() for m in branch.get('more') or [] if str(m).strip()]
        for k, word in enumerate(more):
            scene.text(x, top + BOX_H - 4 + k * MORE_STEP, wrap(word, 11, BOX_W - 10, most=1)[0], size=11, bold=False)
    return scene


def blanks_answer(items: List[Dict[str, Any]], is_blank, value) -> str:
    """'1. text, 2. text' for the boxes left empty, by the numbers printed on them."""
    numbers = blank_numbers(items, is_blank)
    return ', '.join(f'{numbers[i]}. {value(items[i])}' for i in sorted(numbers) if str(value(items[i]) or '').strip())


SCENES = {'venn': venn_scene, 'flow': flow_scene, 'timeline': timeline_scene, 'mind_map': mind_map_scene}

"""Wave 3 puzzles (docs/QUESTION_PARTS_PHASE6.md, batch 6c): word search and crossword.

The app places the words (user decision 2): the same words and ``seed`` always give the same puzzle, so a paper prints
the same every time, and the editor's "Shuffle" button only changes the seed. Words that cannot be placed are listed
back to the teacher as still to fill; a broken grid is never printed.

Urdu puzzles are allowed (decision 3): each cell holds one letter on its own, and on an Urdu paper the drawing is
mirrored, so words placed left to right read right to left there.
"""
import random
import re
from typing import Any, Dict, List, Optional, Tuple

from .scene import Scene
from .urdu import URDU_LETTERS

CELL = 30
LATIN = 'ABCDEFGHIJKLMNOPQRSTUVWXYZ'
URDU_FILL = [letter for letter in URDU_LETTERS if len(letter) == 1] + ['پ', 'چ', 'ڈ', 'ڑ', 'گ', 'ے']
MAX_CROSSWORD = 15
HIGHLIGHT = '#fde68a'


def letters(word: Any) -> List[str]:
    """A word as grid letters: spaces and hyphens dropped, English in capitals, Urdu marks (zer, zabar...) dropped."""
    text = re.sub(r'[\s\-ً-ْٰ]', '', str(word or ''))
    return list(text.upper())


def is_urdu(words: List[List[str]]) -> bool:
    return any('؀' <= ch <= 'ۿ' for word in words for ch in word)


def _seed(part: Dict[str, Any], words: List[List[str]]) -> random.Random:
    seed = part.get('seed') if isinstance(part.get('seed'), int) and not isinstance(part.get('seed'), bool) else 0
    return random.Random(f'{seed}|' + '|'.join(''.join(w) for w in words))


# ---------------------------------------------------------------- word search

LEVELS = {
    'easy': [(0, 1), (1, 0)],
    'medium': [(0, 1), (1, 0), (1, 1), (-1, 1)],
    'hard': [(0, 1), (1, 0), (1, 1), (-1, 1), (0, -1), (-1, 0), (-1, -1), (1, -1)],
}


def layout_word_search(part: Dict[str, Any]) -> Dict[str, Any]:
    """{'grid': rows of letters, 'placed': [(word index, row, col, dr, dc)], 'unplaced': [word texts]}."""
    raw = [str(w) for w in part.get('words') or [] if str(w).strip()]
    words = [letters(w) for w in raw]
    size = part.get('size') if isinstance(part.get('size'), int) and 6 <= part.get('size') <= 15 else 10
    directions = LEVELS.get(part.get('level') or 'easy', LEVELS['easy'])
    rng = _seed(part, words)
    grid: List[List[Optional[str]]] = [[None] * size for _ in range(size)]
    placed, unplaced = [], []
    for index in sorted(range(len(words)), key=lambda i: -len(words[i])):
        word = words[index]
        spot = None
        if 0 < len(word) <= size:
            for _try in range(300):
                dr, dc = rng.choice(directions)
                r, c = rng.randrange(size), rng.randrange(size)
                end_r, end_c = r + dr * (len(word) - 1), c + dc * (len(word) - 1)
                if not (0 <= end_r < size and 0 <= end_c < size):
                    continue
                if all(grid[r + dr * k][c + dc * k] in (None, ch) for k, ch in enumerate(word)):
                    spot = (r, c, dr, dc)
                    break
        if spot is None:
            unplaced.append(raw[index])
            continue
        r, c, dr, dc = spot
        for k, ch in enumerate(word):
            grid[r + dr * k][c + dc * k] = ch
        placed.append((index, r, c, dr, dc))
    fill = URDU_FILL if is_urdu(words) else list(LATIN)
    out = [[ch if ch is not None else rng.choice(fill) for ch in row] for row in grid]
    return {'grid': out, 'placed': sorted(placed), 'unplaced': unplaced, 'words': words, 'urdu': is_urdu(words)}


def word_search_scene(part: Dict[str, Any], solution: bool = False) -> Scene:
    layout = layout_word_search(part)
    grid = layout['grid']
    size = len(grid)
    # A margin inside the frame: wide Urdu letters (ش، س، ض) would otherwise touch it.
    o = 8
    scene = Scene(size * CELL + 2 * o, size * CELL + 2 * o)
    scene.keep_ltr = not layout['urdu']
    scene.rect(2, 2, size * CELL + 2 * o - 4, size * CELL + 2 * o - 4, stroke=2, radius=4)
    if solution:
        for index, r, c, dr, dc in layout['placed']:
            n = len(layout['words'][index]) - 1
            scene.line(o + (c + 0.5) * CELL, o + (r + 0.5) * CELL, o + (c + dc * n + 0.5) * CELL, o + (r + dr * n + 0.5) * CELL,
                       stroke=CELL * 0.72, color=HIGHLIGHT)
    for r, row in enumerate(grid):
        for c, ch in enumerate(row):
            scene.text(o + (c + 0.5) * CELL, o + (r + 0.5) * CELL, ch, size=17, bold=False)
    return scene


# ---------------------------------------------------------------- crossword

def _fits(cells: Dict[Tuple[int, int], str], word: List[str], r: int, c: int, across: bool) -> int:
    """How many letters this placement shares with the grid, or -1 when it clashes or touches another word."""
    dr, dc = (0, 1) if across else (1, 0)
    if cells.get((r - dr, c - dc)) or cells.get((r + dr * len(word), c + dc * len(word))):
        return -1
    shared = 0
    for k, ch in enumerate(word):
        at = (r + dr * k, c + dc * k)
        here = cells.get(at)
        if here is not None:
            if here != ch:
                return -1
            shared += 1
            continue
        # A new letter may not sit right beside another word's letter (that would spell a word nobody asked for).
        side_a = (at[0] + dc, at[1] + dr)
        side_b = (at[0] - dc, at[1] - dr)
        if cells.get(side_a) or cells.get(side_b):
            return -1
    return shared if shared < len(word) else -1


def layout_crossword(part: Dict[str, Any]) -> Dict[str, Any]:
    """{'cells': {(row, col): letter}, 'placed': [(entry index, row, col, across, number)], 'unplaced': [words],
    'rows', 'cols'}; rows and columns counted from the top left of the filled area."""
    entries = [e if isinstance(e, dict) else {} for e in part.get('entries') or []]
    words = [letters(e.get('word')) for e in entries]
    rng = _seed(part, words)
    order = [i for i in range(len(words)) if len(words[i]) >= 2]
    rng.shuffle(order)
    order.sort(key=lambda i: -len(words[i]))
    # Start from the word that shares letters with the most others, so a word that shares none is the one left out.
    shares = {i: sum(1 for j in order if j != i and set(words[i]) & set(words[j])) for i in order}
    if order:
        first = max(order, key=lambda i: (shares[i], len(words[i])))
        order.remove(first)
        order.insert(0, first)
    cells: Dict[Tuple[int, int], str] = {}
    placed: List[Tuple[int, int, int, bool]] = []
    unplaced: List[int] = [i for i in range(len(words)) if len(words[i]) < 2 and str(entries[i].get('word') or '').strip()]
    for position, index in enumerate(order):
        word = words[index]
        if not placed:
            for k, ch in enumerate(word):
                cells[(0, k)] = ch
            placed.append((index, 0, 0, True))
            continue
        options = []
        for (r0, c0), ch0 in list(cells.items()):
            for k, ch in enumerate(word):
                if ch != ch0:
                    continue
                for across in (True, False):
                    r, c = (r0, c0 - k) if across else (r0 - k, c0)
                    shared = _fits(cells, word, r, c, across)
                    if shared <= 0:
                        continue
                    rows = [p[0] for p in cells] + [r, r + (0 if across else len(word) - 1)]
                    cols = [p[1] for p in cells] + [c, c + (len(word) - 1 if across else 0)]
                    height, width = max(rows) - min(rows) + 1, max(cols) - min(cols) + 1
                    if height > MAX_CROSSWORD or width > MAX_CROSSWORD:
                        continue
                    options.append((shared * 100 - height * width - abs(height - width) * 3, rng.random(), r, c, across))
        if not options:
            unplaced.append(index)
            continue
        _score, _tie, r, c, across = max(options)
        for k, ch in enumerate(word):
            cells[(r + (0 if across else k), c + (k if across else 0))] = ch
        placed.append((index, r, c, across))
    if cells:
        top, left = min(p[0] for p in cells), min(p[1] for p in cells)
        cells = {(r - top, c - left): ch for (r, c), ch in cells.items()}
        placed = [(i, r - top, c - left, a) for i, r, c, a in placed]
    starts = sorted({(r, c) for _i, r, c, _a in placed})
    number_of = {start: n for n, start in enumerate(starts, start=1)}
    numbered = sorted(((i, r, c, a, number_of[(r, c)]) for i, r, c, a in placed), key=lambda p: (p[4], not p[3]))
    return {'cells': cells, 'placed': numbered, 'words': words,
            'unplaced': [str(entries[i].get('word') or '').strip() for i in unplaced],
            'rows': max([r for r, _c in cells] + [-1]) + 1, 'cols': max([c for _r, c in cells] + [-1]) + 1,
            'urdu': is_urdu(words)}


def crossword_scene(part: Dict[str, Any], solution: bool = False) -> Scene:
    layout = layout_crossword(part)
    rows, cols = max(layout['rows'], 1), max(layout['cols'], 1)
    scene = Scene(cols * CELL + 4, rows * CELL + 4)
    scene.keep_ltr = not layout['urdu']
    numbers = {(r, c): n for _i, r, c, _a, n in layout['placed']}
    for (r, c), ch in layout['cells'].items():
        x, y = 2 + c * CELL, 2 + r * CELL
        scene.rect(x, y, CELL, CELL, stroke=1.6, fill='#ffffff')
        if (r, c) in numbers:
            scene.text(x + 2.5, y + 6, str(numbers[(r, c)]), size=8, bold=True, anchor='start', color='#475569')
        if solution:
            scene.text(x + CELL / 2, y + CELL / 2 + 2, ch, size=16, bold=False)
    return scene


def crossword_clues(part: Dict[str, Any]) -> Dict[str, List[Tuple[int, str]]]:
    """{'across': [(number, clue)], 'down': [...]} for the placed words, in number order."""
    layout = layout_crossword(part)
    entries = [e if isinstance(e, dict) else {} for e in part.get('entries') or []]
    out: Dict[str, List[Tuple[int, str]]] = {'across': [], 'down': []}
    for index, _r, _c, across, number in layout['placed']:
        out['across' if across else 'down'].append((number, str(entries[index].get('clue') or '').strip()))
    return out


def crossword_answer(part: Dict[str, Any], labels: Dict[str, str]) -> str:
    layout = layout_crossword(part)
    entries = [e if isinstance(e, dict) else {} for e in part.get('entries') or []]
    groups = {'across': [], 'down': []}
    for index, _r, _c, across, number in layout['placed']:
        groups['across' if across else 'down'].append(f'{number}. {str(entries[index].get("word") or "").strip()}')
    return '; '.join(f'{labels.get(name, name.title())}: {", ".join(items)}' for name, items in groups.items() if items)


def word_search_answer(part: Dict[str, Any]) -> str:
    return ', '.join(str(w).strip() for w in part.get('words') or [] if str(w).strip())


def unplaced(part: Dict[str, Any]) -> List[str]:
    if part.get('kind') == 'crossword':
        return layout_crossword(part)['unplaced']
    return layout_word_search(part)['unplaced']


SCENES = {'word_search': word_search_scene, 'crossword': crossword_scene}

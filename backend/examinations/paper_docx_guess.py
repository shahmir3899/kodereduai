"""Which class and subject an uploaded paper is for, from its heading or file name. Only a suggestion: the person
uploading confirms every row (frontend BulkWordPapers)."""
import re
from typing import Any, Iterable, List, Optional, Tuple

_DIGITS = str.maketrans('۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩', '01234567890123456789')
_NUMBERS = {w: str(n) for n, w in enumerate(
    ('one', 'two', 'three', 'four', 'five', 'six', 'seven', 'eight', 'nine', 'ten'), start=1)}
_ORDINALS = {w: str(n) for n, w in enumerate(
    ('first', 'second', 'third', 'fourth', 'fifth', 'sixth', 'seventh', 'eighth', 'ninth', 'tenth'), start=1)}
_URDU_ORDINALS = {w: str(n) for n, w in enumerate(
    ('اول', 'دوم', 'سوم', 'چہارم', 'پنجم', 'ششم', 'ہفتم', 'ہشتم', 'نہم', 'دہم'), start=1)}
_ROMAN = {w: str(n) for n, w in enumerate(('i', 'ii', 'iii', 'iv', 'v', 'vi', 'vii', 'viii', 'ix', 'x'), start=1)}
_NAMED = r'(class|junior|nursery|kg|prep)'

# The same subject written different ways; both the heading and the school's own name go through this.
_SAME = [
    (r'mathematics|maths|ریاضی', 'math'), (r'islamiyat|islamiyaat|islamic studies|اسلامیات', 'islamiat'),
    (r'g k|gk|g knowledge|معلومات عامہ', 'general knowledge'), (r's st|sst|s studies|social study|معاشرتی علوم', 'social studies'),
    (r'اردو|أردو', 'urdu'), (r'سائنس', 'science'), (r'گرامر|قواعد', 'grammar'), (r'eng', 'english'), (r'comp|computer science', 'computer'),
]


def plain(text: Any) -> str:
    """Lower case words and numbers with one space between: "Class: IV" and "4th Class" both become "class 4"."""
    text = re.sub(r'[\W_]+', ' ', str(text or '').lower().translate(_DIGITS))
    text = re.sub(r'([a-z])(\d)', r'\1 \2', text)
    words = [_NUMBERS.get(w) or _ORDINALS.get(w) or w for w in text.split()]
    text = ' '.join(words)
    text = re.sub(r'\b(\d+) ?(?:st|nd|rd|th)\b', r'\1', text)
    text = re.sub(r'\bplaygroup\b|\bp g\b|\bpg\b', 'play group', text)
    text = re.sub(r'\bjr\b|\bj(?= \d)', 'junior', text)
    text = re.sub(r'\b(?:grade|standard|std|جماعت)\b', 'class', text)
    text = re.sub(rf'\b{_NAMED} ([ivx]+)\b', lambda m: f'{m[1]} {_ROMAN.get(m[2], m[2])}', text)
    text = re.sub(r'\bclass (\w+)\b', lambda m: f'class {_URDU_ORDINALS.get(m[1], m[1])}', text)
    text = re.sub(r'\b(\d+) class\b', r'class \1', text)
    # "Class: Junior 1" holds the class's own name already.
    return re.sub(r'\bclass (?=junior|nursery|kg|prep|play)', '', text).strip()


def _subject(text: Any) -> str:
    text = plain(text)
    for pattern, word in _SAME:
        text = re.sub(rf'\b(?:{pattern})\b', word, text)
    return text


def heading_of(lines: Iterable[str]) -> str:
    """The lines before the first question."""
    out: List[str] = []
    for line in list(lines)[:25]:
        if re.match(r'\s*(?:q(?:uestion)?\s*\.?\s*(?:no\W*)?\d|سوال)', line, re.I):
            break
        out.append(re.sub(r'</?\w+>', ' ', line))
    return ' '.join(out)[:1500]


def _longest(texts: Iterable[str], names: Iterable[Tuple[int, str]], clean) -> Optional[int]:
    found = []
    for name_id, name in names:
        words = clean(name)
        if words and any(f' {words} ' in f' {text} ' for text in texts):
            found.append((len(words), name_id))
    best = max((size for size, _ in found), default=0)
    ids = {name_id for size, name_id in found if size == best}
    return ids.pop() if len(ids) == 1 else None  # two that fit equally well: ask


def guess_class(texts: List[str], names: Iterable[Tuple[int, str]]) -> Optional[int]:
    names = list(names)
    for text in texts:
        guess = _longest([plain(text)], names, plain)
        if guess:
            return guess
    return None


def guess_subject(texts: List[str], names: Iterable[Tuple[int, str]]) -> Optional[int]:
    return _longest([_subject(text) for text in texts], list(names), _subject)

"""Marks per question (docs/WORD_PAPER_QUESTION_MARKS_PLAN.md, batch 2).

A *marking scheme* is a list of ``{key, label, title, max}`` on an exam subject, copied from a paper so that editing the
paper later cannot disturb marks already given. A student's ``question_marks`` is ``{key: marks}``. The total everything
else reads (results, report cards, ranks) stays ``StudentMark.marks_obtained``.
"""
import re
import uuid
from decimal import Decimal, InvalidOperation
from typing import Any, Dict, List, Optional

MAX_ROWS = 60
CENT = Decimal('0.01')


class MarkingError(ValueError):
    """A message for the teacher."""


def to_mark(value: Any) -> Optional[Decimal]:
    """A typed mark; None when blank. Raises MarkingError when it is not a number."""
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    if isinstance(value, bool):
        raise MarkingError('Marks must be a number.')
    try:
        number = Decimal(str(value).strip())
        if not number.is_finite() or abs(number) > 9999:
            raise MarkingError('Marks must be a number.')
        return number.quantize(CENT)
    except InvalidOperation:
        raise MarkingError('Marks must be a number.')


def typed_mark(value: Any) -> Optional[Decimal]:
    """to_mark() for a mark a person gave: a third decimal is refused, because rounding it silently changed the mark."""
    number = to_mark(value)
    if number is not None and number != Decimal(str(value).strip()):
        raise MarkingError('Use at most 2 decimals.')
    return number


def as_json(number: Decimal):
    return int(number) if number == number.to_integral_value() else float(number)


def scheme_total(rows) -> Decimal:
    return sum((to_mark(row['max']) for row in rows or []), Decimal('0'))


def is_ready(exam_subject) -> bool:
    """Marks by question open only when the questions add up to the exam's total: nothing is ever scaled."""
    return bool(exam_subject.marking_scheme) and scheme_total(exam_subject.marking_scheme) == exam_subject.total_marks


def rows_from_paper(paper) -> List[Dict[str, Any]]:
    """One row per question of a paper, with the number printed on the child's sheet when it is known (Word papers)."""
    from .paper_blocks.registry import block_marks, question_blocks
    from .paper_document import document_for_editor
    document, _converted = document_for_editor(paper)
    rows = []
    for number, block in enumerate(question_blocks(document), start=1):
        title = re.sub(r'<[^>]+>', ' ', str(block.get('title') or ''))
        rows.append({
            'key': str(block.get('id') or f'q{number}')[:24],
            'label': str(block.get('label') or number)[:12],
            'title': ' '.join(title.split())[:120],
            'max': as_json(to_mark(block_marks(block) or 0)),
        })
    return rows


def clean_rows(raw: Any) -> List[Dict[str, Any]]:
    if not isinstance(raw, list) or not raw:
        raise MarkingError('Add at least one question.')
    if len(raw) > MAX_ROWS:
        raise MarkingError(f'A paper can have at most {MAX_ROWS} questions.')
    rows, keys = [], set()
    for number, item in enumerate(raw, start=1):
        if not isinstance(item, dict):
            raise MarkingError('A question could not be read.')
        label = str(item.get('label') or '').strip()[:12] or str(number)
        try:
            most = typed_mark(item.get('max'))
        except MarkingError as exc:
            raise MarkingError(f'Question {label}: {exc}')
        if most is None or most <= 0:
            raise MarkingError(f'Question {label} needs marks above 0.')
        key = str(item.get('key') or '').strip()[:24] or uuid.uuid4().hex[:12]
        if key in keys:
            raise MarkingError(f'Question {label} is listed twice.')
        keys.add(key)
        rows.append({'key': key, 'label': label, 'title': str(item.get('title') or '').strip()[:120], 'max': as_json(most)})
    return rows


def highest_marks(exam_subject) -> Dict[str, Decimal]:
    """The highest mark given so far for each question."""
    highest: Dict[str, Decimal] = {}
    for marks in exam_subject.student_marks.filter(question_marks__isnull=False).values_list('question_marks', flat=True):
        for key, value in (marks or {}).items():
            highest[key] = max(highest.get(key, Decimal('0')), to_mark(value) or Decimal('0'))
    return highest


def save_scheme(exam_subject, rows, paper=None) -> None:
    """``rows`` from ``clean_rows``, or [] to remove. Marks already given are never lost or pushed over a maximum."""
    by_key = {row['key']: row for row in rows}
    old_labels = {row['key']: row['label'] for row in exam_subject.marking_scheme or []}
    for key, value in highest_marks(exam_subject).items():
        name = f"Question {old_labels.get(key, '')}".strip()
        if key not in by_key:
            raise MarkingError(f'{name} already has marks in {exam_subject.exam.name}, so it cannot be removed.')
        if to_mark(by_key[key]['max']) < value:
            raise MarkingError(f'{name} already has a mark of {as_json(value)} in {exam_subject.exam.name}, so its maximum cannot be lower.')
    exam_subject.marking_scheme = rows or None
    exam_subject.marking_paper = paper if rows else None
    exam_subject.save(update_fields=['marking_scheme', 'marking_paper', 'updated_at'])


def clean_question_marks(raw: Any, scheme) -> Dict[str, Any]:
    """``{key: marks}`` with blanks left out. Raises MarkingError."""
    if not isinstance(raw, dict):
        raise MarkingError('The question marks could not be read.')
    rows = {row['key']: row for row in scheme}
    marks = {}
    for key, value in raw.items():
        row = rows.get(key)
        if row is None:
            raise MarkingError('The questions of this paper have changed. Reload the page.')
        try:
            number = typed_mark(value)
        except MarkingError as exc:
            raise MarkingError(f"Question {row['label']}: {exc}")
        if number is None:
            continue
        if number < 0 or number > to_mark(row['max']):
            raise MarkingError(f"Question {row['label']}: marks must be between 0 and {row['max']}.")
        marks[key] = as_json(number)
    return marks


def marks_sum(question_marks) -> Decimal:
    return sum((to_mark(v) for v in (question_marks or {}).values()), Decimal('0'))


def total_after(question_marks: Dict[str, Any], scheme, old) -> Optional[Decimal]:
    """The student's total after question marks are saved. ``old`` is their saved StudentMark or None.

    A half-filled row keeps the total it had, so a half-entered student cannot get a low result by mistake. Clearing a
    row that was filled by question clears the total that came from it.
    """
    if len(question_marks) == len(scheme):
        return marks_sum(question_marks)
    if old is None:
        return None
    if not question_marks and old.question_marks and marks_sum(old.question_marks) == old.marks_obtained:
        return None
    return old.marks_obtained


def kept_question_marks(old, total: Optional[Decimal], is_absent: bool):
    """When only a total is saved (old app, Excel, Aura): the question marks stay only if the total did not change."""
    if old is None or is_absent or not old.question_marks:
        return None
    return old.question_marks if total == old.marks_obtained else None

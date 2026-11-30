"""For tests written before Question Parts Phase 4: a parts question read back in the old types' terms (items with
text, options, answer; count-and-write rows; matching pairs), so those tests keep checking the same behaviour now
that every question is saved as parts. Not used by the application."""
from typing import Any, Dict, List

KEYS = 'ABCDEF'


def items(block: Dict[str, Any]) -> List[Dict[str, Any]]:
    """The numbered parts of a parts question (the real dicts, to change them in a test)."""
    return block['data']['parts'][0]['items']


def _item_view(design: str, item: Dict[str, Any]) -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    if 'question_id' in item:
        out['question_id'] = item['question_id']
    out['text'] = (item.get('q') or {}).get('text', '')
    if (item.get('pic') or {}).get('picture'):
        out['picture'] = item['pic']['picture']
    if design == 'mcq':
        opts = item.get('opts') or {}
        out['options'] = opts.get('options') or []
        answer = opts.get('answer') or []
        out['answer'] = KEYS[answer[0]] if answer else ''
    elif design == 'true_false':
        out['answer'] = (item.get('tf') or {}).get('answer', '')
    elif design == 'fill_blank':
        out['answers'] = (item.get('q') or {}).get('answers') or []
    elif design in ('short_answer', 'long_answer', 'essay'):
        out['answer'] = (item.get('lines') or {}).get('answer', '')
    return out


def view(block: Dict[str, Any]) -> Dict[str, Any]:
    """``{'type': <design>, 'items' | 'rows': ...}`` for a question made from one of the 20 built-in designs."""
    design = block.get('design')
    first = block['data']['parts'][0]
    out: Dict[str, Any] = {'type': design}
    if design == 'count_write':
        out['rows'] = [{'picture': (i.get('pics') or {}).get('picture'), 'count': (i.get('pics') or {}).get('count')}
                       for i in first['items']]
    elif design == 'matching':
        from .html_sanitize import sanitize_for_docx
        left, right = first['columns']
        out['items'] = [{'left': sanitize_for_docx(a.get('text') or ''), 'right': sanitize_for_docx(b.get('text') or '')}
                        for a, b in zip(left, right)]
    elif first.get('kind') == 'list':
        out['items'] = [_item_view(design, i) for i in first['items']]
        if 'attempt' in first:
            out['attempt'] = first['attempt']
    return out

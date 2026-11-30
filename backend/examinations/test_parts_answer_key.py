"""Question Parts Phase 1: the answer key of parts questions (paper_blocks/parts_key.py)."""
import json
from pathlib import Path

import pytest

from examinations.paper_blocks import layouts
from examinations.paper_blocks.answer_key import key_questions, render_key_docx, render_key_html
from examinations.paper_blocks.designs import from_old_block

SAMPLES = Path(layouts.__file__).parent / 'samples'
FIXTURES = Path(__file__).resolve().parents[2] / 'docs' / 'paper-contract' / 'parts-fixtures.json'

TEXT_DOCUMENT = {'blocks': [
    {'id': 'm1', 'type': 'mcq', 'title': 't', 'data': {'items': [
        {'text': '<p>2+2</p>', 'options': ['3', '4'], 'answer': 'B'}, {'text': 'x', 'options': ['a', 'b']}]}},
    {'id': 't1', 'type': 'true_false', 'data': {'items': [{'text': 's', 'answer': 'TRUE'}, {'text': 'u'}]}},
    {'id': 'f1', 'type': 'fill_blank', 'data': {'items': [{'text': 'The ___ is blue', 'answers': ['sky']}, {'text': 'z'}]}},
    {'id': 's1', 'type': 'short_answer', 'data': {'items': [{'text': 'why', 'answer': '<p>because</p>'}, {'text': 'how'}]}},
    {'id': 'mt', 'type': 'matching', 'data': {'items': [{'left': 'a', 'right': '1'}, {'left': 'b', 'right': '2'},
                                                        {'left': 'c', 'right': '3'}]}},
]}


def _documents():
    docs = [TEXT_DOCUMENT, dict(TEXT_DOCUMENT, direction='rtl')]
    docs += [json.loads(p.read_text(encoding='utf-8')) for p in sorted(SAMPLES.glob('*.json'))]
    return docs


def _lines(document):
    return [[(l.label, l.html, l.text, l.missing) for l in q.lines] if not isinstance(q, str) else q
            for q in key_questions(document)]


def _fixture(name):
    questions = json.loads(FIXTURES.read_text(encoding='utf-8'))['questions']
    question = next(q for q in questions if q['id'] == name)
    return {'direction': question['direction'], 'blocks': [question['block']]}


@pytest.mark.parametrize('document', _documents(), ids=lambda d: d.get('header', {}).get('exam_title') or d.get('direction', 'text'))
def test_the_key_of_a_question_made_of_parts_is_the_key_it_had_before(document):
    parts = dict(document, blocks=[from_old_block(b) for b in document['blocks']])
    assert _lines(parts) == _lines(document)


def test_photo_questions_give_their_answers():
    assert [l.text for l in key_questions(_fixture('TS01'))[0].lines] == ['Arabic', 'bow down', '5 times', 'all places of worship']
    matching = [l.text for l in key_questions(_fixture('TS02'))[0].lines]
    assert matching[0] == 'Muslims worship → c. in a masjid'
    assert [l.text for l in key_questions(_fixture('TS03'))[0].lines][0] == 'Row 1: five hundred one'


def test_boxes_shapes_and_counting():
    assert [l.text for l in key_questions(_fixture('TS04'))[0].lines][0] == 'Row 1: 8'
    assert [l.text for l in key_questions(_fixture('TS06'))[0].lines] == ['2; 3; 5; 6; 8; 9']
    assert [(l.label, l.text) for l in key_questions(_fixture('TS20'))[0].lines] == [('a', 'T'), ('b', 'F'), ('c', 'T')]


def test_a_part_without_its_answer_is_counted_as_missing():
    block = _fixture('TS01')['blocks'][0]
    del block['data']['parts'][0]['items'][1]['p3']['answer']
    lines = key_questions({'blocks': [block]})[0].lines
    assert lines[1].missing and not lines[0].missing


def test_nothing_to_answer_is_marked_by_the_teacher():
    assert [l.text for l in key_questions(_fixture('TS12'))[0].lines] == ['Marked by the teacher']


def test_the_key_page_and_word_file_include_parts_questions():
    from docx import Document
    import io
    document = {'header': {'school_name': 'S'}, 'blocks': _fixture('TS01')['blocks'] + _fixture('TS03')['blocks']}
    html = render_key_html(document)
    assert 'all places of worship' in html and 'five hundred thirty' in html
    word = Document(io.BytesIO(render_key_docx(document)))
    assert 'Arabic' in '\n'.join(p.text for p in word.paragraphs)

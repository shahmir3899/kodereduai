"""Paper Builder gaps, Gap 3 (docs/PAPER_BUILDER_GAPS_PLAN.md): "a ... OR b ..." questions, as the Focus Class 5 Maths
paper writes them, instead of "Attempt any 1"."""
import io
from pathlib import Path

import pytest

from examinations.paper_blocks import layouts
from examinations.paper_blocks.answer_key import key_questions
from examinations.paper_blocks.docx_renderer import render_docx
from examinations.paper_blocks.html_renderer import render_html
from examinations.paper_blocks.parts import counted_items
from examinations.paper_blocks.pictures import PictureStore
from examinations.paper_blocks.registry import validate_block


@pytest.fixture(scope='module')
def store():
    return PictureStore([Path(layouts.__file__).parent / 'samples' / 'pictures'])


def or_question(**extra):
    items = [{'q': {'text': '<p>18, 20</p>'}, 'a': {'answer': '2'}},
             {'q': {'text': '<p>22, 33</p>'}, 'a': {'answer': '11'}}]
    return {'id': 'hcf', 'type': 'custom', 'title': 'Find HCF.', 'marks': 1, 'data': {'parts': [
        {'id': 'l', 'kind': 'list', 'numbering': 'letter', 'or_between': True, **extra,
         'template': [{'id': 'q', 'kind': 'text'}, {'id': 'a', 'kind': 'answer_line'}], 'items': items}]}}


def page(block, direction='ltr'):
    return {'direction': direction, 'header': {'school_name': 'Focus'}, 'blocks': [block]}


def test_an_or_question_is_valid_and_counts_one_part():
    block = or_question()
    assert validate_block(block, []) == []
    assert counted_items(block) == 1


def test_or_and_attempt_any_cannot_both_be_set():
    errors = validate_block(or_question(attempt=1), [])
    assert any('not both' in e for e in errors)


def test_or_needs_two_parts():
    block = or_question()
    block['data']['parts'][0]['items'] = block['data']['parts'][0]['items'][:1]
    assert any('at least 2 parts' in e for e in validate_block(block, []))


@pytest.mark.parametrize('direction,word', [('ltr', 'OR'), ('rtl', 'یا')])
def test_the_page_prints_or_between_the_parts_and_no_attempt_note(direction, word, store):
    html = render_html(page(or_question(), direction), store)
    assert html.count(f'<li class="or-line">{word}</li>') == 1
    assert 'Attempt any' not in html and 'کوئی سے' not in html


@pytest.mark.parametrize('direction,word', [('ltr', 'OR'), ('rtl', 'یا')])
def test_word_prints_or_between_the_parts(direction, word, store):
    from docx import Document
    doc = Document(io.BytesIO(render_docx(page(or_question(), direction), store)))
    texts = [p.text.strip() for p in doc.paragraphs]
    assert texts.count(word) == 1
    first, second = texts.index(next(t for t in texts if '18, 20' in t)), texts.index(word)
    assert first < second < texts.index(next(t for t in texts if '22, 33' in t))


def test_the_answer_key_marks_the_second_answer_as_or():
    lines = key_questions(page(or_question()))[0].lines
    assert [line.label for line in lines] == ['a', 'OR b']


def test_an_old_type_question_keeps_or_when_turned_into_parts(store):
    old = {'id': 's', 'type': 'short_answer', 'title': 'Answer.', 'marks': 2,
           'data': {'or_between': True, 'items': [{'text': 'Why?'}, {'text': 'How?'}]}}
    assert validate_block(old, []) == []
    html = render_html(page(old), store)
    assert html.count('<li class="or-line">OR</li>') == 1


def test_a_scanned_or_question_drops_a_clashing_attempt():
    from examinations import paper_scan_blocks as scan
    block = scan.clean_block({'type': 'short_answer', 'title': 'Answer.', 'marks': 2,
                          'data': {'or_between': True, 'attempt': 1, 'items': [{'text': 'Why?'}, {'text': 'How?'}]}}, scan._PictureResolver('https://photo.example.test/p.jpg', 7, None))
    assert block['data'].get('or_between') is True and 'attempt' not in block['data']

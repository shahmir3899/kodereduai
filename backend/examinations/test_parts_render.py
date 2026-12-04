"""Question Parts Phase 1: parts questions on the page (HTML) and in Word, checked against today's question types.

- Activity types built from parts give the same drawing (the same SVG) as today.
- Text types built from parts give the same words, options, blanks and answer lines as today.
- The test-set fixtures print in English and Urdu, on the page and in Word.
"""
import io
import json
import re
from copy import deepcopy
from pathlib import Path

import pytest

from examinations.html_sanitize import sanitize_for_docx
from examinations.paper_blocks import layouts, parts_scenes
from examinations.paper_blocks.designs import from_old_block
from examinations.paper_blocks.docx_renderer import render_docx
from examinations.paper_blocks.html_renderer import render_html
from examinations.paper_blocks.parts import PART_KINDS
from examinations.paper_blocks.pictures import PictureStore

SAMPLES = Path(layouts.__file__).parent / 'samples'
FIXTURES = Path(__file__).resolve().parents[2] / 'docs' / 'paper-contract' / 'parts-fixtures.json'
ACTIVITY = {'writing_grid', 'handwriting_lines', 'missing_sequence', 'count_write', 'compare_objects', 'find_colour',
            'match_columns', 'letter_grid', 'picture_choice', 'colour_picture', 'picture_answer'}

TEXT_BLOCKS = [
    {'id': 'm1', 'type': 'mcq', 'title': 'Choose.', 'marks': 2, 'data': {'numbering': 'letter', 'items': [
        {'text': '<p>2 + 2 = ?</p>', 'options': [{'text': '3'}, {'text': '4'}], 'answer': 'B'},
        {'text': '<p>Pick the colour.</p>', 'picture': 'star', 'options': ['red', 'cat', 'sun', 'pen']}]}},
    {'id': 't1', 'type': 'true_false', 'title': 'True or false.', 'marks': 2,
     'data': {'items': [{'text': 'The sun is hot.', 'answer': 'TRUE'}, {'text': 'Fish fly.'}]}},
    {'id': 'f1', 'type': 'fill_blank', 'title': 'Fill.', 'marks': 2,
     'data': {'items': [{'text': 'The ___ is blue and the ___ is green.'}, {'text': 'No blank here'}]}},
    {'id': 's1', 'type': 'short_answer', 'title': 'Answer any one.', 'marks': 2,
     'data': {'attempt': 1, 'lines': 3, 'items': [{'text': 'Why?'}, {'text': 'How?'}]}},
    {'id': 'l1', 'type': 'long_answer', 'title': 'Explain.', 'marks': 5, 'data': {'items': [{'text': 'Explain rain.'}]}},
    {'id': 'e1', 'type': 'essay', 'title': 'Essay.', 'marks': 10, 'data': {'numbering': 'number', 'items': [{'text': 'My school'}]}},
    {'id': 'mt', 'type': 'matching', 'title': 'Match.', 'marks': 3,
     'data': {'items': [{'left': 'Cat', 'right': 'Kitten'}, {'left': 'Dog', 'right': 'Puppy'}, {'left': 'Cow', 'right': 'Calf'}]}},
]


@pytest.fixture(scope='module')
def store():
    return PictureStore([SAMPLES / 'pictures'])


def _sample_blocks():
    blocks = []
    for path in sorted(SAMPLES.glob('*.json')):
        for block in json.loads(path.read_text(encoding='utf-8'))['blocks']:
            if block['type'] != 'section_heading':
                blocks.append(block)
    return blocks


def _page(*blocks, direction='ltr'):
    return {'direction': direction, 'header': {'school_name': 'Test School'}, 'blocks': list(blocks)}


def _body(html):
    """The questions only (no CSS, no header)."""
    return html[html.index('<section'):html.rindex('</section>')]


def _words(html):
    return sanitize_for_docx(re.sub(r'<svg.*?</svg>', ' ', html, flags=re.S)).split()


class TestSameAsToday:
    @pytest.mark.parametrize('block', [b for b in _sample_blocks() if b['type'] in ACTIVITY],
                             ids=lambda b: f'{b["type"]}-{b.get("id")}')
    @pytest.mark.parametrize('direction', ['ltr', 'rtl'])
    def test_activity_types_draw_the_same_picture(self, block, direction, store):
        old = render_html(_page(block, direction=direction), store)
        new = render_html(_page(from_old_block(block), direction=direction), store)
        assert re.findall(r'<svg.*?</svg>', _body(new), flags=re.S) == re.findall(r'<svg.*?</svg>', _body(old), flags=re.S)

    @pytest.mark.parametrize('block', TEXT_BLOCKS + [b for b in _sample_blocks() if b['type'] not in ACTIVITY],
                             ids=lambda b: f'{b["type"]}-{b.get("id")}')
    def test_text_types_print_the_same_words_options_and_spaces(self, block, store):
        old = _body(render_html(_page(block), store))
        new = _body(render_html(_page(from_old_block(block)), store))
        assert _words(new) == _words(old)
        for marker in ('class="opt"', 'class="blank"', '<div class="lines">', 'class="tf"', 'class="pn"', 'Attempt any'):
            assert new.count(marker) == old.count(marker), marker

    def test_count_and_write_as_a_general_list_draws_today_s_rows(self, store):
        from examinations.paper_blocks.parts import list_items
        from examinations.paper_blocks.scene import to_svg
        block = next(b for b in _sample_blocks() if b['type'] == 'count_write')
        holder = from_old_block(block)['data']['parts'][0]
        assert parts_scenes.is_drawn_list(holder)
        general = parts_scenes.drawn_list_scene([resolved for _i, resolved in list_items(holder)])
        today = layouts.count_write(block['data'])
        assert (general.width, general.height) == (today.width, today.height)

        def shapes(scene):
            return sorted(re.sub(r'<svg[^>]*>', '', to_svg(scene, store)).split('/>'))
        assert shapes(general) == shapes(today)

    def test_a_changed_design_falls_back_to_the_general_layout(self, store):
        block = from_old_block(next(b for b in _sample_blocks() if b['type'] == 'missing_sequence'))
        block['data']['parts'].append({'id': 'note', 'kind': 'text', 'text': '<p>Use a pencil.</p>'})
        html = _body(render_html(_page(block), store))
        assert 'Use a pencil.' in html and html.count('<svg') >= 1


class TestEveryPart:
    def _one_of_each(self):
        text = {'id': 't', 'kind': 'text', 'text': '<p>Hello</p>'}
        parts = [
            {'id': 'l', 'kind': 'list', 'template': [{'id': 'lt', 'kind': 'text'}, {'id': 'tf', 'kind': 'true_false'}],
             'items': [{'lt': {'text': '<p>Sky is blue.</p>'}}]},
            {'id': 'r', 'kind': 'row', 'per_row': 2, 'children': [deepcopy(text) | {'id': 'r1'}, {'id': 'r2', 'kind': 'answer_box'}]},
            {'id': 'c', 'kind': 'columns', 'count': 3, 'headings': ['A', 'B', 'C'], 'dots': True,
             'columns': [[{'id': 'c1', 'kind': 'text', 'text': 'one'}], [{'id': 'c2', 'kind': 'text', 'text': 'two'}],
                         [{'id': 'c3', 'kind': 'picture', 'picture': 'star'}]]},
            {'id': 'tb', 'kind': 'table', 'rows': 1, 'cols': 2, 'heading_row': True,
             'cells': [[{'parts': [{'id': 'tb1', 'kind': 'text', 'text': 'cell'}]}, {'parts': []}]]},
            {'id': 'cd', 'kind': 'card', 'sections': [[{'id': 'cd1', 'kind': 'picture', 'picture': 'apple'}],
                                                       [{'id': 'cd2', 'kind': 'options', 'style': 'boxed', 'options': [{'text': 'x'}, {'text': 'y'}]}]]},
            {'id': 'fr', 'kind': 'frame', 'style': 'dashed', 'label': 'Draw here', 'height': 200},
            {'id': 'bl', 'kind': 'blanks', 'text': 'A ___ and a ___.', 'blank_style': 'dotted'},
            {'id': 'sl', 'kind': 'shape_label', 'shape': 'star', 'label': '5'},
            {'id': 'ou', 'kind': 'outline', 'text': 'A'},
            {'id': 'lr', 'kind': 'letter_rows', 'rows': [['a', 'b'], ['c', 'd']]},
            {'id': 'pi', 'kind': 'picture', 'picture': {'make': 'clock', 'time': '3:00'}, 'size': 's'},
            {'id': 'pr', 'kind': 'picture_repeat', 'picture': 'apple', 'count': 12},
            {'id': 'cm', 'kind': 'compare', 'mode': 'length'},
            {'id': 'de', 'kind': 'decoration', 'name': 'train_engine'},
            {'id': 'w1', 'kind': 'writing', 'style': 'dotted_lines', 'lines': 2},
            {'id': 'w2', 'kind': 'writing', 'style': 'band', 'rows': 1, 'cols': 3},
            {'id': 'w3', 'kind': 'writing', 'style': 'grid', 'rows': 2, 'cols': 3, 'filled': {'1,1': '7'}},
            {'id': 'ab', 'kind': 'answer_box', 'size': 'l'},
            {'id': 'al', 'kind': 'answer_line', 'length': 'full', 'style': 'dotted'},
            {'id': 'op', 'kind': 'options', 'style': 'bubble', 'options': [{'text': 'yes'}, {'text': 'no'}]},
            {'id': 'ot', 'kind': 'options', 'style': 'tick', 'keys': 'number', 'options': [{'text': 'yes'}, {'text': 'no'}]},
            {'id': 'tfx', 'kind': 'true_false'},
            # Wave 2 (Phase 5); fuller checks in test_parts_wave2.py
            {'id': 'ps', 'kind': 'passage', 'text': '<p>Once upon a time.</p>'},
            {'id': 'wb', 'kind': 'word_bank', 'words': ['one', 'two']},
            {'id': 'ti', 'kind': 'tiles', 'tiles': ['a', 'b'], 'style': 'join'},
            {'id': 'mi', 'kind': 'mark_items', 'entries': [{'text': '2'}, {'picture': 'apple'}], 'action': 'tick'},
            {'id': 'or', 'kind': 'ordering', 'entries': [{'text': 'b'}, {'text': 'a'}], 'answer': [2, 1]},
            {'id': 'dr', 'kind': 'drawing', 'label': 'Draw a sun.'},
            {'id': 'sg', 'kind': 'sort_groups', 'groups': ['Hot', 'Cold'], 'entries': [{'text': 'ice'}], 'answer': [1]},
            # batch 5b; fuller checks in test_parts_wave2b.py
            {'id': 'tr', 'kind': 'trace', 'text': 'ab'},
            {'id': 'lp', 'kind': 'label_picture', 'picture': 'apple', 'pointers': [{'x': 50, 'y': 50, 'side': 'left', 'answer': 'skin'}]},
            {'id': 'cs', 'kind': 'column_sum', 'numbers': ['12', '30']},
            {'id': 'ld', 'kind': 'long_division', 'dividend': '84', 'divisor': '4'},
            # Wave 3 (Phase 6); fuller checks in test_parts_wave3.py
            {'id': 'lg', 'kind': 'legend', 'rows': [{'picture': 'apple', 'text': '2 apples'}]},
            {'id': 'vn', 'kind': 'venn', 'circles': ['A', 'B'], 'entries': [{'text': 'x', 'region': '12'}]},
            {'id': 'fl', 'kind': 'flow', 'steps': [{'text': 'egg'}, {'text': 'chick', 'blank': True}]},
            {'id': 'tl', 'kind': 'timeline', 'events': [{'date': '1947', 'text': 'Pakistan'}]},
            {'id': 'mm', 'kind': 'mind_map', 'centre': 'Food', 'branches': [{'text': 'rice'}]},
            {'id': 'nb', 'kind': 'number_bond', 'whole': '5', 'pieces': ['2', '3']},
            {'id': 'bm', 'kind': 'bar_model', 'pieces': [{'value': '2'}, {'value': '?'}], 'total': '5'},
            {'id': 'gr', 'kind': 'graph', 'rows': [{'label': 'a', 'value': 2}]},
            {'id': 'wsr', 'kind': 'word_search', 'words': ['CAT', 'DOG']},
            {'id': 'cwr', 'kind': 'crossword', 'entries': [{'word': 'CAT', 'clue': 'pet'}, {'word': 'TOP', 'clue': 'up'}]},
            {'id': 'cut', 'kind': 'cut_strip', 'pieces': [{'text': 'a'}, {'text': 'b'}]},
        ]
        from examinations.paper_blocks.parts import walk_raw
        assert {p['kind'] for p in walk_raw(parts)} == set(PART_KINDS)
        return {'id': 'all', 'type': 'custom', 'title': 'Everything', 'marks': 1, 'data': {'parts': parts}}

    @pytest.mark.parametrize('direction', ['ltr', 'rtl'])
    def test_every_kind_prints_on_the_page_and_in_word(self, direction, store):
        from docx import Document
        block = self._one_of_each()
        html = render_html(_page(block, direction=direction), store)
        for expected in ('Sky is blue.', 'pcols', 'ptable', 'pcard', 'pframe dashed', 'blank dotted', 'abox l',
                         'aline full dotted', 'class="bub"', 'class="tick"', 'lines dotted', 'Draw here'):
            assert expected in html, expected
        word = Document(io.BytesIO(render_docx(_page(block, direction=direction), store)))
        text = '\n'.join(p.text for p in word.paragraphs)
        cells = '\n'.join(c.text for t in word.tables for row in t.rows for c in row.cells)
        true_false = 'درست / غلط' if direction == 'rtl' else 'True / False'
        bubble = '( الف ) yes' if direction == 'rtl' else '( A ) yes'
        assert 'Sky is blue.' in text and true_false in text + cells
        assert 'cell' in cells and 'Draw here' in cells and bubble in cells and '☐ yes' in cells

    def test_the_preview_marks_parts_questions_for_tapping(self, store):
        block = self._one_of_each()
        html = render_html(_page(block), store, interactive=True)
        assert 'data-block="all"' in html


def _fixtures():
    return json.loads(FIXTURES.read_text(encoding='utf-8'))['questions']


class TestFixtures:
    @pytest.mark.parametrize('question', _fixtures(), ids=lambda q: q['id'])
    def test_each_test_set_question_prints_on_the_page_and_in_word(self, question, store):
        from docx import Document
        page = _page(question['block'], direction=question['direction'])
        html = render_html(page, store)
        assert 'Q1:' in html or 'سوال 1:' in html
        Document(io.BytesIO(render_docx(page, store)))

    def test_photo_questions_look_as_on_paper(self, store):
        html = _body(render_html(_page(*[q['block'] for q in _fixtures()[:3]]), store))
        assert html.count('class="opts boxed"') == 4 and 'all places of worship' in html
        assert html.count('class="pdot"') == 8 and 'Column A' in html
        assert html.count('<tr>') >= 6 + 5 and '501' in html

    def test_eggs_are_one_drawing(self, store):
        block = next(q['block'] for q in _fixtures() if q['id'] == 'TS06')
        html = _body(render_html(_page(block), store))
        assert html.count('<ellipse') == 10

    def test_urdu_options_after_the_sentence(self, store):
        block = next(q['block'] for q in _fixtures() if q['id'] == 'TS22')
        html = render_html(_page(block, direction='rtl'), store)
        assert 'opts-inline' in html and 'آنکھیں، روشنی' in html

    def test_word_keeps_the_label_on_the_line_of_a_row(self, store):
        from docx import Document
        block = next(q['block'] for q in _fixtures() if q['id'] == 'TS20')
        word = Document(io.BytesIO(render_docx(_page(block), store)))
        first_cells = [t.rows[0].cells for t in word.tables if t.rows[0].cells[0].text == '(a)']
        assert first_cells and 'Wash your hands' in first_cells[0][1].text

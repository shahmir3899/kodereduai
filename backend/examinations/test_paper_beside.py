"""Paper Builder gaps, Gap 2 (docs/PAPER_BUILDER_GAPS_PLAN.md): two questions side by side, as Focus Junior 2 Maths
prints "Q11 Add" next to "Q12 Subtract"."""
import io
from pathlib import Path

import pytest

from examinations.paper_blocks import layouts
from examinations.paper_blocks.docx_renderer import render_docx
from examinations.paper_blocks.html_renderer import render_html
from examinations.paper_blocks.pictures import PictureStore
from examinations.paper_blocks.registry import page_rows, structure_row, validate_block
from examinations.paper_document import normalize_document


@pytest.fixture(scope='module')
def store():
    return PictureStore([Path(layouts.__file__).parent / 'samples' / 'pictures'])


def sums(block_id, title, sign, beside=False):
    block = {'id': block_id, 'type': 'fill_blank', 'title': title, 'marks': 3,
             'data': {'items': [{'text': f'7 {sign} 2 = ___'}, {'text': f'5 {sign} 3 = ___'}]}}
    if beside:
        block['beside'] = True
    return block


def heading(title='Part B'):
    return {'id': 'h', 'type': 'section_heading', 'title': title}


def paper(*blocks, direction='ltr'):
    return {'direction': direction, 'header': {'school_name': 'Focus'}, 'blocks': list(blocks)}


def ids(rows):
    return [[b['id'] for b in row] for row in rows]


class TestRows:
    def test_a_beside_question_joins_the_one_before(self):
        rows = page_rows([sums('a', 'Add.', '+'), sums('b', 'Subtract.', '-', beside=True), sums('c', 'More.', '+')])
        assert ids(rows) == [['a', 'b'], ['c']]

    def test_at_most_two_to_a_row(self):
        rows = page_rows([sums('a', 'A', '+'), sums('b', 'B', '+', True), sums('c', 'C', '+', True)])
        assert ids(rows) == [['a', 'b'], ['c']]

    def test_a_heading_ends_a_row_and_the_first_question_stands_alone(self):
        rows = page_rows([sums('a', 'A', '+', True), heading(), sums('b', 'B', '+', True)])
        assert ids(rows) == [['a'], ['h'], ['b']]

    def test_a_beside_that_cannot_print_is_dropped_when_saved(self):
        saved = normalize_document(paper(sums('a', 'A', '+', True), sums('b', 'B', '+', True), sums('c', 'C', '+', True)))
        assert [b.get('beside') for b in saved['blocks']] == [None, True, None]

    def test_beside_must_be_true_or_false(self):
        block = dict(sums('a', 'A', '+'), beside='yes')
        assert validate_block(block, []) == ['"next to the question before" must be true or false.']

    def test_a_copied_structure_keeps_it(self):
        assert structure_row(sums('b', 'B', '+', True))['beside'] is True


class TestPrinted:
    @pytest.mark.parametrize('direction', ['ltr', 'rtl'])
    def test_the_page_puts_the_pair_in_one_row_with_their_own_numbers(self, direction, store):
        html = render_html(paper(sums('a', 'Add.', '+'), sums('b', 'Subtract.', '-', beside=True),
                                 sums('c', 'More.', '+'), direction=direction), store)
        body = html[html.index('<body'):]
        assert body.count('<div class="q-pair">') == 1
        pair = body[body.index('<div class="q-pair">'):]
        assert pair.index('Add.') < pair.index('Subtract.') < pair.index('More.')
        assert body.count('class="q-title"') == 3
        if direction == 'ltr':
            assert all(f'Q{n}:' in body for n in (1, 2, 3))

    def test_the_marks_table_still_counts_every_question(self, store):
        html = render_html(paper(sums('a', 'Add.', '+'), sums('b', 'Subtract.', '-', beside=True)), store)
        assert '<th>1</th><th>2</th>' in html

    @pytest.mark.parametrize('direction', ['ltr', 'rtl'])
    def test_word_puts_the_pair_in_a_two_column_table(self, direction, store):
        from docx import Document
        doc = Document(io.BytesIO(render_docx(paper(sums('a', 'Add.', '+'), sums('b', 'Subtract.', '-', beside=True),
                                                    direction=direction), store)))
        pairs = [t for t in doc.tables if len(t.columns) == 2 and 'Add.' in t.cell(0, 0).text]
        assert len(pairs) == 1
        left, right = pairs[0].cell(0, 0).text, pairs[0].cell(0, 1).text
        assert 'Add.' in left and '7 + 2' in left and 'Subtract.' in right and '7 - 2' in right
        assert not left.startswith('\n')

    def test_a_drawing_beside_another_question_is_drawn_half_width(self, store):
        from docx import Document
        from docx.shared import Mm
        count = {'id': 'k', 'type': 'count_write', 'title': 'Count.', 'marks': 2, 'beside': True,
                 'data': {'rows': [{'picture': 'apple', 'count': 3}]}}
        doc = Document(io.BytesIO(render_docx(paper(sums('a', 'Add.', '+'), count), store)))
        shapes = doc.inline_shapes
        assert shapes and all(shape.width <= Mm(87) for shape in shapes)

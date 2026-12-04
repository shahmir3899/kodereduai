"""Question Parts Phase 5, batch 5a (docs/QUESTION_PARTS_PHASE5.md): passage, word bank, tiles, items to mark, put in
order, drawing box and sort into groups, plus the built-in designs made only of parts. No database: parts are JSON.
"""
import io
import json
from copy import deepcopy
from pathlib import Path

import pytest
from docx import Document

from examinations.paper_blocks import layouts
from examinations.paper_blocks.answer_key import key_questions
from examinations.paper_blocks.designs import PARTS_DESIGNS, designs_for_api
from examinations.paper_blocks.docx_renderer import render_docx
from examinations.paper_blocks.html_renderer import render_html
from examinations.paper_blocks.parts import PART_KINDS, parts_for_api, strip_content, validate_parts_block
from examinations.paper_blocks.pictures import PictureStore

FIXTURES = Path(__file__).resolve().parents[2] / 'docs' / 'paper-contract' / 'parts-fixtures.json'
NEW_KINDS = ['passage', 'word_bank', 'tiles', 'mark_items', 'ordering', 'drawing', 'sort_groups']
WAVE2 = ['TS15', 'TS17', 'TS27', 'TS32']


@pytest.fixture(scope='module')
def store():
    return PictureStore([Path(layouts.__file__).parent / 'samples' / 'pictures'])


def _fixture(name):
    question = next(q for q in json.loads(FIXTURES.read_text(encoding='utf-8'))['questions'] if q['id'] == name)
    return deepcopy(question['block']), question['direction']


def _block(*parts, title='Question'):
    return {'id': 'b1', 'type': 'custom', 'title': title, 'marks': 4, 'data': {'parts': list(parts)}}


def _page(*blocks, direction='ltr'):
    return {'direction': direction, 'header': {'school_name': 'Test School'}, 'blocks': list(blocks)}


def _body(html):
    return html[html.index('<section'):html.rindex('</section>')]


def _word_text(data):
    doc = Document(io.BytesIO(data))
    texts = [p.text for p in doc.paragraphs]
    for table in doc.tables:
        for row in table.rows:
            for cell in row.cells:
                texts.append(cell.text)
                for inner in cell.tables:
                    texts.extend(c.text for r in inner.rows for c in r.cells)
    return '\n'.join(texts)


def _key(block, direction='ltr'):
    return [line.text for line in key_questions({'direction': direction, 'blocks': [block]})[0].lines]


def _check(block):
    to_fill = []
    return validate_parts_block(block, to_fill), to_fill


SORT = {'id': 's', 'kind': 'sort_groups', 'groups': ['Living', 'Non-living'],
        'entries': [{'text': 'cat'}, {'text': 'stone'}, {'picture': 'fish'}, {'text': 'chair'}], 'answer': [0, 1, 0, 1]}
ORDER = {'id': 'o', 'kind': 'ordering', 'entries': [{'text': 'Eat'}, {'text': 'Wake up'}, {'text': 'Wash'}], 'answer': [3, 1, 2]}


class TestRegistry:
    def test_every_new_part_is_served_with_its_fields(self):
        served = {k['kind']: k for k in parts_for_api()}
        for kind in NEW_KINDS:
            assert kind in served and served[kind]['fields'] and served[kind]['group'] in ('content', 'answers')

    @pytest.mark.parametrize('name', WAVE2)
    def test_the_wave_2_test_set_questions_are_complete(self, name):
        block, _direction = _fixture(name)
        assert _check(block) == ([], [])

    def test_every_built_in_parts_design_is_a_valid_empty_question(self):
        ids = [d['id'] for d in designs_for_api() if d.get('new')]
        assert ids == [d['id'] for d in PARTS_DESIGNS] and len(ids) >= 17
        for design in PARTS_DESIGNS:
            errors, _to_fill = _check(_block(*deepcopy(design['parts'])))
            assert errors == [], design['id']

    def test_an_empty_list_is_still_to_fill_not_a_mistake(self):
        # The old draft on Supabase (paper 117) had a choice question with no options yet.
        errors, to_fill = _check(_block({'id': 'o', 'kind': 'options', 'options': []}, {'id': 'm', 'kind': 'mark_items', 'entries': []}))
        assert errors == [] and len(to_fill) == 2

    def test_answers_must_point_at_items_and_groups_that_are_there(self):
        bad_mark = {'id': 'm', 'kind': 'mark_items', 'entries': [{'text': '1'}], 'answer': [3]}
        bad_sort = dict(SORT, answer=[0, 1, 2, 0])
        bad_order = dict(ORDER, answer=[1, 2, 5])
        errors = validate_parts_block(_block(bad_mark, bad_sort, bad_order))
        assert any('right item' in e for e in errors)
        assert any('group that is not there' in e for e in errors)
        assert any('past the number of items' in e for e in errors)

    def test_a_saved_design_keeps_the_settings_and_drops_the_content(self):
        [design] = strip_content([dict(SORT, layout='boxes')])
        assert design == {'id': 's', 'kind': 'sort_groups', 'layout': 'boxes'}


class TestPrinting:
    def test_word_bank_and_blanks_print_on_the_page_and_in_word(self, store):
        block, _ = _fixture('TS17')
        html = _body(render_html(_page(block), store))
        assert 'Word bank' in html and html.count('class="blank"') == 4 and 'class="ppic"' in html
        word = _word_text(render_docx(_page(block), store))
        assert 'Word bank' in word and 'kite' in word and 'says meow' in word

    def test_a_mixed_word_bank_prints_the_same_way_every_time_and_not_as_typed(self, store):
        block, _ = _fixture('TS27')
        first = _body(render_html(_page(block), store))
        assert first == _body(render_html(_page(deepcopy(block)), store))
        words = block['data']['parts'][0]['words']
        printed = [w for w in first.split('<div class="wbs">')[1].split('</div>')[0].replace('<span>', '').split('</span>') if w]
        assert sorted(printed) == sorted(words) and printed != words

    def test_urdu_letters_to_join_print_right_to_left(self, store):
        block, direction = _fixture('TS32')
        html = render_html(_page(block, direction=direction), store)
        assert 'dir="rtl"' in html and _body(html).count('class="tplus">=') == 3
        word = _word_text(render_docx(_page(block, direction=direction), store))
        assert '[ ب ] + [ ا ] + [ غ ] = ____________' in word

    def test_items_to_mark_with_tick_boxes(self, store):
        block, _ = _fixture('TS15')
        html = _body(render_html(_page(block), store))
        assert html.count('class="tick"') == 8 and 'repeat(4,' in html
        assert '14  ☐' in _word_text(render_docx(_page(block), store))

    @pytest.mark.parametrize('direction', ['ltr', 'rtl'])
    def test_every_new_part_prints_in_english_and_urdu(self, store, direction):
        block = _block(
            {'id': 'ps', 'kind': 'passage', 'title': 'The Crow', 'text': '<p>A crow was thirsty.</p><p>It found a pot.</p>',
             'line_numbers': True, 'picture': 'cat'},
            {'id': 'wb', 'kind': 'word_bank', 'words': ['pot', 'stone'], 'style': 'none'},
            {'id': 't', 'kind': 'tiles', 'tiles': ['crow', 'the', 'drank'], 'answer': 'the crow drank'},
            {'id': 'm', 'kind': 'mark_items', 'entries': [{'picture': 'fish'}, {'text': 'stone'}], 'answer': [0]},
            dict(ORDER), dict(ORDER, id='o2', layout='below'),
            {'id': 'd', 'kind': 'drawing', 'label': 'Draw the pot.', 'picture': 'apple', 'height': 's'},
            dict(SORT), dict(SORT, id='s2', layout='boxes'))
        html = _body(render_html(_page(block, direction=direction), store))
        for marker in ('ppassage numbered', 'pwbank', 'class="tile"', 'pitem', 'pitems down', 'pdrawbox solid', 'psort',
                       'class="boxes"', 'Draw the pot.', 'Non-living'):
            assert marker in html, marker
        word = _word_text(render_docx(_page(block, direction=direction), store))
        for text in ('The Crow', '1\tA crow was thirsty.', 'pot      stone', 'drank', '[      ]  Wake up', 'Draw the pot.', 'Living'):
            assert text in word, text


class TestAnswerKey:
    def test_the_key_lists_each_new_parts_answer(self):
        assert _key(_fixture('TS15')[0]) == ['8, 14, 6, 20']
        assert _key(*_fixture('TS32')) == ['باغ', 'قلم', 'کتاب']
        assert _key(_fixture('TS17')[0]) == ['The [cat] says meow.', 'A [fish] lives in water.', 'The [sun] gives us light.',
                                             'I fly a [kite] in spring.']
        assert _key(_block(ORDER)) == ['1. Wake up → 2. Wash → 3. Eat']
        assert _key(_block(SORT)) == ['Living: cat, fish; Non-living: stone, chair']

    def test_an_order_not_fully_saved_says_so_and_a_drawing_is_marked_by_the_teacher(self):
        assert _key(_block(dict(ORDER, answer=[1]))) == ['No answer saved']
        assert _key(_block({'id': 'd', 'kind': 'drawing'})) == ['Marked by the teacher']


def test_all_kinds_have_a_renderer_for_the_page_word_and_key():
    from examinations.paper_blocks import parts_docx, parts_html
    assert set(PART_KINDS) <= set(parts_html.RENDERERS) and set(PART_KINDS) <= set(parts_docx.RENDERERS)

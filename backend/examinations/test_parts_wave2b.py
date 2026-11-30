"""Question Parts Phase 5, batch 5b (docs/QUESTION_PARTS_PHASE5.md): trace, label the picture, column sum, long division,
shapes along a path, wavy and speech-bubble frames. No database: parts are JSON."""
import io
import json
from copy import deepcopy
from pathlib import Path

import pytest
from docx import Document

from examinations.paper_blocks import layouts, parts_scenes
from examinations.paper_blocks.answer_key import key_questions
from examinations.paper_blocks.docx_renderer import render_docx
from examinations.paper_blocks.html_renderer import render_html
from examinations.paper_blocks.parts import validate_parts_block
from examinations.paper_blocks.pictures import PictureStore
from examinations.paper_blocks.registry import picture_refs
from examinations.paper_blocks.scene import to_png, to_svg

FIXTURES = Path(__file__).resolve().parents[2] / 'docs' / 'paper-contract' / 'parts-fixtures.json'
WAVE2B = ['TS07', 'TS09', 'TS11', 'TS14', 'TS35']


@pytest.fixture(scope='module')
def store():
    return PictureStore([Path(layouts.__file__).parent / 'samples' / 'pictures'])


def _fixture(name):
    question = next(q for q in json.loads(FIXTURES.read_text(encoding='utf-8'))['questions'] if q['id'] == name)
    return deepcopy(question['block'])


def _block(*parts):
    return {'id': 'b1', 'type': 'custom', 'title': 'Question', 'marks': 4, 'data': {'parts': list(parts)}}


def _page(*blocks, direction='ltr'):
    return {'direction': direction, 'header': {'school_name': 'Test School'}, 'blocks': list(blocks)}


def _body(html):
    return html[html.index('<section'):html.rindex('</section>')]


def _key(block, direction='ltr'):
    return [line.text for line in key_questions({'direction': direction, 'blocks': [block]})[0].lines]


@pytest.mark.parametrize('name', WAVE2B)
def test_the_batch_5b_test_set_questions_are_complete_and_print(store, name):
    block = _fixture(name)
    to_fill = []
    assert validate_parts_block(block, to_fill) == [] and to_fill == []
    for direction in ('ltr', 'rtl'):
        body = _body(render_html(_page(block, direction=direction), store))
        assert '<svg' in body or '<img' in body
        Document(io.BytesIO(render_docx(_page(block, direction=direction), store)))


class TestChecks:
    def test_sums_take_digits_only_and_never_divide_by_zero(self):
        errors = validate_parts_block(_block({'id': 'c', 'kind': 'column_sum', 'numbers': ['12a', '3']},
                                             {'id': 'd', 'kind': 'long_division', 'dividend': '12', 'divisor': '0'}))
        assert any('digits only' in e for e in errors) and any('divide by 0' in e for e in errors)

    def test_empty_parts_are_still_to_fill(self):
        to_fill = []
        assert validate_parts_block(_block({'id': 'l', 'kind': 'label_picture', 'pointers': []},
                                           {'id': 't', 'kind': 'trace'}, {'id': 'd', 'kind': 'long_division'}), to_fill) == []
        assert len(to_fill) == 5

    def test_path_pictures_are_fetched_with_the_others(self):
        assert {'girl', 'house'} <= {r for r in picture_refs(_fixture('TS07')) if isinstance(r, str)}


class TestDrawing:
    def test_trace_prints_the_first_copy_solid_and_the_rest_dotted(self, store):
        scene = parts_scenes.trace_scene({'text': 'cat', 'repeats': 3})
        texts = [p for kind, p in scene.items if kind == 'text']
        assert [p['trace'] for p in texts] == [False, True, True]
        assert to_svg(scene, store).count('stroke-dasharray') >= 2
        assert to_png(scene, store)[:4] == b'\x89PNG'
        assert all(p['trace'] for kind, p in parts_scenes.trace_scene({'text': 'باغ', 'model_first': False}).items
                   if kind == 'text')

    def test_maths_and_pointers_are_not_flipped_on_an_urdu_paper(self):
        for scene in (parts_scenes.column_sum_scene({'numbers': ['12', '3']}),
                      parts_scenes.long_division_scene({'dividend': '84', 'divisor': '4'}),
                      parts_scenes.label_picture_scene(_fixture('TS11')['data']['parts'][0])):
            assert scene.mirrored() is scene

    def test_column_sum_lines_up_digits_by_place_value(self):
        scene = parts_scenes.column_sum_scene({'numbers': ['352', '8'], 'operation': '-', 'carry': True})
        digits = {p['text']: p['x'] for kind, p in scene.items if kind == 'text'}
        assert digits['2'] == digits['8']  # units under units
        assert sum(1 for kind, p in scene.items if kind == 'rect') == 3 + 4  # carry boxes + answer boxes

    def test_label_boxes_never_overlap_and_are_numbered_left_then_right(self):
        part = _fixture('TS09')['data']['parts'][0]
        scene = parts_scenes.label_picture_scene(part)
        boxes = sorted((p['x'], p['y']) for kind, p in scene.items if kind == 'rect')
        for side in {x for x, _y in boxes}:
            tops = [y for x, y in boxes if x == side]
            assert all(b - a >= parts_scenes.LABEL_BOX[1] for a, b in zip(tops, tops[1:]))
        order = parts_scenes.pointer_order(part)
        assert [part['pointers'][i]['side'] for i in order] == ['left'] * 5 + ['right'] * 5

    def test_a_path_turns_back_at_each_end(self):
        scene = parts_scenes.path_row_scene(_fixture('TS07')['data']['parts'][0])
        circles = [p for kind, p in scene.items if kind == 'circle']
        assert circles[4]['cx'] == pytest.approx(circles[5]['cx'])  # the 6th sits under the 5th, going back
        assert sum(1 for kind, _p in scene.items if kind == 'picture') == 2

    def test_frames_wavy_and_speech_bubble(self, store):
        html = _body(render_html(_page(_fixture('TS35'), _block({'id': 'f', 'kind': 'frame', 'style': 'wavy'})), store))
        assert html.count('pframe bubble tail-') == 3 and 'tail-end' in html and 'pframe wavy' in html


class TestAnswerKey:
    def test_sums_are_worked_out_when_no_answer_is_typed(self):
        assert _key(_fixture('TS14')) == ['37 · 76 · 78 · 83 · 92 · 92'.replace(' · ', '; ')]
        assert _key(_block({'id': 'd', 'kind': 'long_division', 'dividend': '157', 'divisor': '4'})) == ['39 r 1']
        assert _key(_block({'id': 'c', 'kind': 'column_sum', 'numbers': ['12', '3'], 'operation': '×', 'answer': '36'})) == ['36']

    def test_labels_follow_the_numbers_in_the_boxes(self):
        assert _key(_fixture('TS11')) == ['1. leaf, 2. root, 3. flower, 4. stem']

    def test_missing_numbers_on_a_path(self):
        assert _key(_fixture('TS07')) == ['51; 54; 57; 60; 63; 66; 69']

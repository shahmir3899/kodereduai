"""Question Parts Phase 6 (docs/QUESTION_PARTS_PHASE6.md), Wave 3 parts. Batch 6a: key, Venn diagram, flow / cycle,
timeline and mind map. No database: parts are JSON."""
import io
import json
from copy import deepcopy
from pathlib import Path

import pytest
from docx import Document

from examinations.paper_blocks import layouts, parts_diagrams
from examinations.paper_blocks.answer_key import key_questions
from examinations.paper_blocks.designs import designs_for_api
from examinations.paper_blocks.docx_renderer import render_docx
from examinations.paper_blocks.html_renderer import render_html
from examinations.paper_blocks.parts import parts_for_api, validate_parts_block
from examinations.paper_blocks.pictures import PictureStore
from examinations.paper_blocks.scene import to_png, to_svg

FIXTURES = Path(__file__).resolve().parents[2] / 'docs' / 'paper-contract' / 'parts-fixtures.json'
BATCH_6A = ['TW01', 'TW02', 'TW03', 'TW04', 'TW05', 'TW06']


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


def _texts(scene):
    return [p['text'] for kind, p in scene.items if kind == 'text']


@pytest.mark.parametrize('name', BATCH_6A)
def test_the_samples_are_complete_and_print_in_english_and_urdu(store, name):
    block = _fixture(name)
    to_fill = []
    assert validate_parts_block(block, to_fill) == [] and to_fill == []
    for direction in ('ltr', 'rtl'):
        body = _body(render_html(_page(block, direction=direction), store))
        assert '<svg' in body or '<img' in body
        Document(io.BytesIO(render_docx(_page(block, direction=direction), store)))


def test_the_new_kinds_and_designs_are_served():
    kinds = {k['kind']: k for k in parts_for_api()}
    assert {'legend', 'venn', 'flow', 'timeline', 'mind_map'} <= set(kinds)
    assert kinds['legend']['group'] == 'content' and kinds['venn']['group'] == 'diagrams'
    new = {d['id'] for d in designs_for_api() if d.get('new')}
    assert {'venn_sort', 'flow_cycle', 'timeline', 'mind_map'} <= new


class TestChecks:
    def test_venn_needs_two_or_three_circles_and_a_real_region(self):
        one = validate_parts_block(_block({'id': 'v', 'kind': 'venn', 'circles': ['A'], 'entries': [{'text': 'x'}]}))
        assert any('2 or 3 circles' in e for e in one)
        three = validate_parts_block(_block({'id': 'v', 'kind': 'venn', 'circles': ['A', 'B'],
                                             'entries': [{'text': 'x', 'region': '13'}]}))
        assert any('only 2 circles' in e for e in three)

    def test_empty_diagrams_are_still_to_fill(self):
        to_fill = []
        assert validate_parts_block(_block({'id': 'v', 'kind': 'venn'}, {'id': 'f', 'kind': 'flow'},
                                           {'id': 't', 'kind': 'timeline'}, {'id': 'm', 'kind': 'mind_map'},
                                           {'id': 'k', 'kind': 'legend'}), to_fill) == []
        assert len(to_fill) == 7  # circles, items, boxes, events, centre, branches, rows


class TestDrawing:
    def test_items_to_sort_are_listed_and_given_ones_sit_in_their_region(self):
        sort = parts_diagrams.venn_scene(_fixture('TW02')['data']['parts'][0])
        assert {'sparrow', 'cow', 'hen'} <= set(_texts(sort))
        given = parts_diagrams.venn_scene(_fixture('TW03')['data']['parts'][0])
        circles = [p for kind, p in given.items if kind == 'circle']
        assert len(circles) == 3 and {'6', '11', 'Even'} <= set(_texts(given))

    def test_flow_leaves_blank_boxes_numbered_and_a_cycle_closes(self):
        part = _fixture('TW04')['data']['parts'][0]
        scene = parts_diagrams.flow_scene(part)
        texts = _texts(scene)
        assert 'Evaporation' in texts and 'Condensation' not in texts and {'1', '2'} <= set(texts)
        heads = [p for kind, p in scene.items if kind == 'polygon']
        assert len(heads) == 4  # 4 boxes in a cycle: 4 arrows
        assert len([p for k, p in parts_diagrams.flow_scene(dict(part, layout='line')).items if k == 'polygon']) == 3

    @pytest.mark.parametrize('layout', ['line', 'down', 'cycle'])
    def test_eight_boxes_fit_the_page(self, layout):
        scene = parts_diagrams.flow_scene({'layout': layout, 'steps': [{'text': f'Step {i}'} for i in range(8)]})
        for kind, p in scene.items:
            if kind == 'rect':
                assert -1 <= p['x'] and p['x'] + p['w'] <= scene.width + 1 and -1 <= p['y'] <= scene.height

    def test_timeline_hides_the_blank_date_or_event(self):
        texts = _texts(parts_diagrams.timeline_scene(_fixture('TW05')['data']['parts'][0]))
        assert '1940' in texts and '1947' not in texts and '1973' in texts
        assert not any('Constitution of 1973' in t for t in texts)

    def test_mind_map_prints_the_centre_and_smaller_words(self):
        texts = _texts(parts_diagrams.mind_map_scene(_fixture('TW06')['data']['parts'][0]))
        assert {'پانی', 'پینا', 'فصل', 'باغ'} <= set(texts) and 'نہانا' not in texts

    def test_long_text_wraps_inside_a_box(self):
        lines = parts_diagrams.wrap('Plants make food from sunlight water and air', 13, 120)
        assert len(lines) > 1 and all(len(line) <= int(120 / (13 * 0.55)) for line in lines)

    def test_scenes_draw_to_svg_and_png(self, store):
        for name in ('TW02', 'TW04', 'TW05', 'TW06'):
            scene = parts_diagrams.SCENES[_fixture(name)['data']['parts'][0]['kind']](_fixture(name)['data']['parts'][0])
            assert to_svg(scene, store).startswith('<svg') and to_png(scene, store)[:4] == b'\x89PNG'


class TestKeyAndPrint:
    def test_keys(self):
        assert _key(_fixture('TW02')) == ['Can fly + Lays eggs: sparrow, hen; Can fly: bat; Lays eggs: snake; Outside: cow'] or \
            _key(_fixture('TW02')) == ['Can fly: bat; Lays eggs: snake; Can fly + Lays eggs: sparrow, hen; Outside: cow']
        assert _key(_fixture('TW04')) == ['1. Condensation, 2. Collection']
        assert _key(_fixture('TW05')) == ['1. 1947, 2. Constitution of 1973']
        assert _key(_fixture('TW06'), 'rtl') == ['1. نہانا, 2. کپڑے دھونا']

    def test_a_diagram_with_nothing_to_fill_asks_nothing(self):
        assert _key(_block({'id': 'f', 'kind': 'flow', 'steps': [{'text': 'a'}, {'text': 'b'}]})) == ['Marked by the teacher']

    def test_key_part_prints_editable_rows_in_word(self, store):
        block = _fixture('TW01')
        body = _body(render_html(_page(block), store))
        assert 'plegend' in body and '2 apples' in body and 'Key' in body
        doc = Document(io.BytesIO(render_docx(_page(block), store)))
        cells = [c.text for t in doc.tables for row in t.rows for c in row.cells]
        assert '= 2 apples' in cells and 'Key' in cells
        urdu = _body(render_html(_page(block, direction='rtl'), store))
        assert 'علامات' in urdu


# ---------------------------------------------------------------- batch 6b: maths layouts and makers

BATCH_6B = ['TW07', 'TW08', 'TW09', 'TW10', 'TW11']


@pytest.mark.parametrize('name', BATCH_6B)
def test_the_6b_samples_are_complete_and_print_in_english_and_urdu(store, name):
    test_the_samples_are_complete_and_print_in_english_and_urdu(store, name)


class TestMaths:
    def test_bonds_and_bars_work_out_the_missing_number(self):
        from examinations.paper_blocks.parts_maths import worked_bar, worked_bond
        bonds = _fixture('TW07')['data']['parts'][0]['children']
        assert [worked_bond(b) for b in bonds] == ['7', '4', '5']
        assert worked_bar(_fixture('TW08')['data']['parts'][0]) == '35'
        assert worked_bar({'pieces': [{'value': '2'}, {'value': '3'}], 'total': '?'}) == '5'
        assert worked_bar({'pieces': [{'value': '?'}, {'value': 'x'}], 'total': '9'}) == ''

    def test_checks(self):
        errors = validate_parts_block(_block(
            {'id': 'n', 'kind': 'number_bond', 'whole': '5', 'pieces': ['2', '3'], 'missing': 'part3'},
            {'id': 'b', 'kind': 'bar_model', 'pieces': [{'value': '?'}, {'value': '?'}], 'total': '9'}))
        assert any('not there' in e for e in errors) and any('only one number' in e for e in errors)
        to_fill = []
        validate_parts_block(_block({'id': 'g', 'kind': 'graph', 'style': 'pictograph', 'rows': [{'label': 'a', 'value': 2}]}), to_fill)
        assert any('Picture (pictograph)' in f for f in to_fill)

    def test_maths_stays_left_to_right_on_an_urdu_paper(self):
        from examinations.paper_blocks.parts_maths import SCENES
        for name, kind in (('TW07', None), ('TW08', 'bar_model'), ('TW09', 'graph')):
            part = _fixture(name)['data']['parts'][0]
            scene = SCENES[kind](part) if kind else SCENES['number_bond'](part['children'][0])
            assert scene.mirrored() is scene

    def test_a_bar_graph_draws_only_the_given_bars_and_a_pictograph_its_pictures(self):
        from examinations.paper_blocks.parts_maths import graph_scene
        part = _fixture('TW09')['data']['parts'][0]
        bars = lambda p: [x for k, x in graph_scene(p).items if k == 'rect']
        assert len(bars(part)) == 4
        part['rows'][1]['child'] = True
        assert len(bars(part)) == 3
        pictures = [x for k, x in graph_scene(_fixture('TW10')['data']['parts'][0]).items if k == 'picture']
        assert len(pictures) == 3 + 4 + 1  # Monday 6 / 2, Wednesday 8 / 2, and the key

    def test_dot_plot_and_empty_grid(self):
        from examinations.paper_blocks.parts_maths import graph_scene
        dots = graph_scene({'style': 'dot', 'rows': [{'label': 'a', 'value': 3}, {'label': 'b', 'value': 2, 'child': True}]})
        assert len([1 for k, _p in dots.items if k == 'circle']) == 3
        grid = graph_scene({'style': 'grid', 'rows': [{'label': 'a', 'value': 3}]})
        assert not [1 for k, _p in grid.items if k == 'rect']

    def test_keys(self):
        assert _key(_fixture('TW07')) == ['7; 4; 5']
        assert _key(_fixture('TW08'), 'rtl') == ['35', '35']
        assert _key(_fixture('TW10')) == ['Tuesday 4, Thursday 10']
        assert _key(_fixture('TW09')) == ['Mango', '5']


class TestMakers:
    def test_angle_draws_its_arms_and_writes_the_size(self):
        from examinations.paper_blocks.makers import make
        scene = make({'make': 'angle', 'degrees': 120, 'show_degrees': True})
        assert '120°' in _texts(scene)
        assert '90' in _texts(make({'make': 'angle', 'degrees': 45, 'protractor': True}))

    def test_coins_and_notes(self):
        from examinations.paper_blocks.makers import make
        scene = make({'make': 'coins_notes', 'values': [1000, 100, 10, 5, 2, 7]})
        texts = _texts(scene)
        assert {'Rs 1000', 'Rs 100', 'Rs 10', '5', '2'} <= set(texts) and '7' not in texts
        assert '10' in _texts(make({'make': 'coins_notes', 'values': [10], 'ten_as': 'coin'}))

    def test_nonsense_values_still_draw(self):
        from examinations.paper_blocks.makers import make
        for spec in ({'make': 'angle', 'degrees': 'x'}, {'make': 'angle', 'degrees': 999},
                     {'make': 'coins_notes', 'values': 'abc'}, {'make': 'coins_notes'}):
            assert make(spec).items


# ---------------------------------------------------------------- batch 6c: puzzles, cut and paste, maze, dot to dot

BATCH_6C = ['TW12', 'TW13', 'TW14', 'TW15', 'TW16']


@pytest.mark.parametrize('name', BATCH_6C)
def test_the_6c_samples_are_complete_and_print_in_english_and_urdu(store, name):
    test_the_samples_are_complete_and_print_in_english_and_urdu(store, name)


class TestPuzzles:
    def test_word_search_hides_every_word_the_same_way_each_time(self):
        from examinations.paper_blocks.parts_puzzles import layout_word_search
        part = _fixture('TW12')['data']['parts'][0]
        first, again = layout_word_search(part), layout_word_search(part)
        assert first['grid'] == again['grid'] and first['unplaced'] == []
        grid = first['grid']
        for index, r, c, dr, dc in first['placed']:
            word = first['words'][index]
            assert [grid[r + dr * k][c + dc * k] for k in range(len(word))] == word
        assert layout_word_search(dict(part, seed=1))['grid'] != grid  # Shuffle gives a new grid

    def test_easy_word_search_runs_only_across_and_down(self):
        from examinations.paper_blocks.parts_puzzles import layout_word_search
        placed = layout_word_search(dict(_fixture('TW12')['data']['parts'][0], level='easy'))['placed']
        assert {(dr, dc) for _i, _r, _c, dr, dc in placed} <= {(0, 1), (1, 0)}

    def test_urdu_word_search_fills_with_urdu_letters_and_reads_right_to_left(self):
        from examinations.paper_blocks.parts_puzzles import layout_word_search, word_search_scene
        part = _fixture('TW14')['data']['parts'][0]
        layout = layout_word_search(part)
        assert layout['urdu'] and all('؀' <= ch <= 'ۿ' for row in layout['grid'] for ch in row)
        assert word_search_scene(part).keep_ltr is False

    def test_crossword_words_cross_and_are_numbered(self):
        from examinations.paper_blocks.parts_puzzles import crossword_clues, layout_crossword
        part = _fixture('TW13')['data']['parts'][0]
        layout = layout_crossword(part)
        assert layout['unplaced'] == [] and len(layout['placed']) == 5
        cells = layout['cells']
        for index, r, c, across, _n in layout['placed']:
            word = layout['words'][index]
            assert [cells[(r, c + k) if across else (r + k, c)] for k in range(len(word))] == word
        clues = crossword_clues(part)
        assert len(clues['across']) + len(clues['down']) == 5
        numbers = [n for n, _t in clues['across'] + clues['down']]
        assert min(numbers) == 1

    def test_words_that_cannot_fit_are_still_to_fill_not_printed(self):
        to_fill = []
        block = _block({'id': 'c', 'kind': 'crossword', 'entries': [{'word': 'CAT', 'clue': 'a'}, {'word': 'XYZ', 'clue': 'b'},
                                                                     {'word': 'TOP', 'clue': 'c'}]})
        assert validate_parts_block(block, to_fill) == []
        assert any('XYZ' in f and 'Shuffle' in f for f in to_fill)
        to_fill = []
        validate_parts_block(_block({'id': 'w', 'kind': 'word_search', 'size': 6, 'words': ['ELEPHANTS']}), to_fill)
        assert any('ELEPHANTS' in f for f in to_fill)

    def test_clues_and_word_lists_stay_text_in_word(self, store):
        doc = Document(io.BytesIO(render_docx(_page(_fixture('TW13')), store)))
        text = '\n'.join(p.text for p in doc.paragraphs)
        assert 'Across' in text and 'Down' in text and 'The king of fruits in Pakistan.' in text
        doc = Document(io.BytesIO(render_docx(_page(_fixture('TW12')), store)))
        assert any('ZEBRA' in p.text for p in doc.paragraphs)

    def test_keys_show_the_solved_grid_on_the_page(self):
        lines = key_questions({'direction': 'ltr', 'blocks': [_fixture('TW13')]})[0].lines
        assert lines[0].text.startswith('Across: ') and 'MANGO' in lines[0].text and '<svg' in lines[0].html
        assert _key(_fixture('TW12')) == ['CAT, DOG, LION, TIGER, HORSE, SHEEP, GOAT, ZEBRA']
        urdu = key_questions({'direction': 'rtl', 'blocks': [_fixture('TW14')]})[0].lines
        assert '<svg' in urdu[0].html


class TestCutAndPaste:
    def test_pieces_print_mixed_and_the_key_gives_the_order(self, store):
        from examinations.paper_blocks.parts_html import cut_order
        block = _fixture('TW15')
        part = block['data']['parts'][0]
        assert sorted(cut_order(part, block)) == [0, 1, 2, 3] and cut_order(part, block) != [0, 1, 2, 3]
        assert cut_order(dict(part, shuffle=False), block) == [0, 1, 2, 3]
        assert _key(block) == ['1. egg, 2. caterpillar, 3. pupa, 4. butterfly']
        body = _body(render_html(_page(block), store))
        assert body.count('class="cbox"') == 4 and body.count('class="cpiece"') == 4 and 'Paste here' in body
        assert 'یہاں چپکائیں' in _body(render_html(_page(block, direction='rtl'), store))


class TestMazeAndDots:
    def test_maze_is_the_same_for_the_same_seed_and_has_a_way_through(self):
        from examinations.paper_blocks.makers import make
        one, two = make({'make': 'maze', 'size': 8}), make({'make': 'maze', 'size': 8})
        assert one.items == two.items and one.items != make({'make': 'maze', 'size': 8, 'seed': 3}).items
        solved = make({'make': 'maze', 'size': 8, 'solution': True})
        assert [p for k, p in solved.items if k == 'line' and p['color'] == '#dc2626']

    def test_dot_to_dot_numbers_count_by_the_step(self):
        from examinations.paper_blocks.makers import DOT_SHAPES, make
        assert len(DOT_SHAPES) == 12
        scene = make({'make': 'dot_to_dot', 'shape': 'kite', 'step': 5, 'start': 5})
        assert _texts(scene) == ['5', '10', '15', '20']
        for shape in DOT_SHAPES:
            assert len([1 for k, _p in make({'make': 'dot_to_dot', 'shape': shape}).items if k == 'circle']) == len(DOT_SHAPES[shape])

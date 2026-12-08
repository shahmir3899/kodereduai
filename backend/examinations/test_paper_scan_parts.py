"""Question Parts Phase 7, batch 7a (docs/QUESTION_PARTS_PHASE7.md): the scan returns questions made of parts.
Every AI and storage call is mocked; replies are saved examples of what a model sends back."""
import json
from copy import deepcopy
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from examinations import paper_scan_blocks as scan
from examinations import paper_scan_parts as sp
from examinations.paper_blocks.makers import MAKERS
from examinations.paper_blocks.parts import PART_KINDS, validate_parts_block, walk_raw
from examinations.test_paper_scan_blocks import PLAY_GROUP_REPLY, _photo_bytes, _resolver, stored  # noqa: F401

FIXTURES = Path(__file__).resolve().parents[2] / 'docs' / 'paper-contract' / 'parts-fixtures.json'
QUESTIONS = json.loads(FIXTURES.read_text(encoding='utf-8'))['questions']


def _kinds(parts):
    """The shape of a parts tree: kinds in order, with what each layout holds."""
    out = []
    for part in parts or []:
        entry = [part['kind']]
        if part['kind'] == 'list':
            entry.append(_kinds(part.get('template')))
            entry.append(len(part.get('items') or []))
        for key in ('children',):
            if part.get(key):
                entry.append(_kinds(part[key]))
        for key in ('columns', 'sections'):
            if part.get(key):
                entry.append([_kinds(c) for c in part[key]])
        out.append(entry)
    return out


def _gemini(payload, status=200, usage=None):
    response = MagicMock(ok=status < 400, status_code=status)
    response.json.return_value = {'candidates': [{'content': {'parts': [{'text': json.dumps(payload)}]}}],
                                  'usageMetadata': usage or {'promptTokenCount': 4100, 'candidatesTokenCount': 900}}
    response.text = ''
    return response


def _groq(payload):
    response = MagicMock(ok=True, status_code=200)
    response.json.return_value = {'choices': [{'message': {'content': json.dumps(payload)}}],
                                  'usage': {'prompt_tokens': 3000, 'completion_tokens': 400, 'total_tokens': 3400}}
    response.text = ''
    return response


# A model's reply for an imagined page, with the usual slips: a plural picture name, a crop, a maker, a choice in the
# wrong case, numbers as text, a printed part number, an unknown kind, a bad field and a section heading.
REPLY = {
    'header': {'school_name': 'Test School', 'subject': 'Science', 'total_marks': '20'},
    'questions': [
        {'title': 'Section A', 'parts': []},
        {'title': 'Q1: Choose the correct answer.', 'marks': '2', 'parts': [
            {'id': 'l', 'kind': 'list', 'numbering': 'Roman', 'template': [
                {'id': 'q', 'kind': 'text'}, {'id': 'o', 'kind': 'options', 'style': 'BOXED'}],
             'items': [{'q': {'text': '(i) The sun rises in the'}, 'o': {'options': [{'text': 'east'}, {'text': 'west'}],
                                                                       'answer': ['0']}},
                       {'q': {'text': '$3 \\times 4 =$'}, 'o': {'options': ['7', '12']}, 'ghost': {'text': 'x'}}]}]},
        {'title': 'Count and write.', 'parts': [
            {'id': 'l', 'kind': 'list', 'numbering': 'none', 'template': [
                {'id': 'r', 'kind': 'row', 'children': [{'id': 'p', 'kind': 'picture_repeat'}, {'id': 'b', 'kind': 'answer_box'}]}],
             'items': [{'p': {'picture': 'Butterflies', 'count': '4'}},
                       {'p': {'picture': {'crop': [100, 100, 300, 300], 'label': 'a toy robot'}, 'count': 2}}]}]},
        {'title': 'What time is it?', 'parts': [
            {'id': 'c', 'kind': 'picture', 'picture': {'make': 'clock', 'time': '3:00'}},
            {'id': 'x', 'kind': 'spinner', 'colour': 'red'},
            {'id': 'a', 'kind': 'answer_line', 'length': 'enormous'}]},
        {'design': 'venn_sort', 'title': 'Sort the animals.', 'parts': [
            {'id': 'v', 'kind': 'venn', 'circles': ['Pets', 'Farm animals'], 'entries': [{'text': 'dog', 'region': '1'}]}]},
        {'design': 'made_up_design', 'title': 'Hidden words', 'parts': [
            {'id': 'w', 'kind': 'word_search', 'words': ['CAT', 'DOG'], 'level': 'Hard'}]},
    ],
}


class TestPrompt:
    def test_names_every_part_kind_and_maker_and_the_library(self):
        prompt = sp.build_parts_prompt({'class_name': 'Class 3', 'subject_name': 'Science'})
        for kind in PART_KINDS:
            assert f'- {kind}: ' in prompt, kind
        for maker in MAKERS:
            assert f'"make": "{maker}"' in prompt, maker
        assert 'butterfly' in prompt and 'Class: Class 3' in prompt and '"questions"' in prompt

    def test_stays_inside_its_size_budget(self):
        # About 4,700 tokens before the OCR text; a larger prompt costs every scan, so a jump must be on purpose.
        assert len(sp.build_parts_prompt({})) < 22_000

    def test_examples_are_not_test_set_questions(self):
        prompt = sp.build_parts_prompt({})
        for question in QUESTIONS:
            title = question['block'].get('title') or ''
            assert len(title) < 12 or title not in prompt, question['id']

    def test_ocr_text_is_added(self):
        assert 'OCR service' in sp.build_parts_prompt({}, 'Q1 Count the apples')


class TestCleaning:
    def _clean(self, stored=None):
        return scan.clean_result(deepcopy(REPLY), _resolver())

    def test_a_reply_becomes_valid_custom_blocks(self, stored):
        result = self._clean()
        types = [b['type'] for b in result['blocks']]
        assert types == ['section_heading', 'custom', 'custom', 'custom', 'custom', 'custom']
        for block in result['blocks'][1:]:
            assert validate_parts_block(block, []) == [], block['title']

    def test_values_are_coerced_and_part_numbers_dropped(self, stored):
        mcq = self._clean()['blocks'][1]
        assert mcq['title'] == 'Choose the correct answer.' and mcq['marks'] == 2
        part = mcq['data']['parts'][0]
        assert part['numbering'] == 'roman' and part['template'][1]['style'] == 'boxed'
        first, second = part['items']
        assert first['q']['text'] == 'The sun rises in the' and first['o']['answer'] == [0]
        assert second['o']['options'] == [{'text': '7'}, {'text': '12'}] and 'ghost' not in second
        assert 'data-type="inlineMath"' in second['q']['text']

    def test_pictures_anywhere_in_the_tree(self, stored):
        result = self._clean()
        count_items = result['blocks'][2]['data']['parts'][0]['items']
        assert count_items[0]['p'] == {'picture': 'butterfly', 'count': 4}
        assert count_items[1]['p']['picture']['url'].startswith(scan.STORAGE if hasattr(scan, 'STORAGE') else 'https://')
        clock = result['blocks'][3]['data']['parts'][0]
        assert clock['picture'] == {'make': 'clock', 'time': '3:00'}
        assert result['pictures'] == {'library': 1, 'cropped': 1, 'missing': 0}

    def test_unknown_kinds_and_values_are_dropped_with_a_note(self, stored):
        result = self._clean()
        time_question = result['blocks'][3]
        assert [p['kind'] for p in time_question['data']['parts']] == ['picture', 'answer_line']
        assert 'length' not in time_question['data']['parts'][1]
        assert any("'spinner' part was left out" in note for note in result['notes'])

    def test_known_designs_are_kept_and_made_up_ones_dropped(self, stored):
        blocks = self._clean()['blocks']
        assert blocks[4]['design'] == 'venn_sort' and blocks[5]['design'] == 'word_search'
        assert blocks[5]['data']['parts'][0]['level'] == 'hard'

    def test_every_part_gets_an_id(self, stored):
        for block in self._clean()['blocks'][1:]:
            assert all(isinstance(p.get('id'), str) and p['id'] for p in walk_raw(block['data']['parts']))

    def test_a_broken_part_is_left_out_not_the_question(self, stored):
        raw = {'title': 'Odd', 'parts': [{'kind': 'text', 'text': 'Keep me'},
                                         {'kind': 'venn', 'circles': ['A'], 'entries': [{'text': 'x'}]}]}
        block, notes = sp.clean_parts_block(raw, _resolver())
        assert [p['kind'] for p in block['data']['parts']] == ['text']
        assert any("'venn' part could not be used" in n for n in notes)

    def test_old_blocks_in_the_same_reply_still_clean(self, stored):
        mixed = {'questions': [PLAY_GROUP_REPLY['blocks'][0], REPLY['questions'][1]]}
        result = scan.clean_result(mixed, _resolver())
        assert [b['type'] for b in result['blocks']] == ['writing_grid', 'custom']


@pytest.mark.parametrize('question', QUESTIONS, ids=[q['id'] for q in QUESTIONS])
def test_every_test_set_and_sample_question_survives_a_round_trip(question, stored):
    """The expected answer of each test-set and Wave 3 sample question, sent back as a model reply, cleans to the same
    shape and is complete: the cleaner never loses a part kind the editor can make."""
    block = question['block']
    raw = {'title': block.get('title'), 'marks': block.get('marks'), 'design': block.get('design'),
           'parts': deepcopy(block['data']['parts'])}
    cleaned, notes = sp.clean_parts_block(raw, _resolver())
    assert notes == [], notes
    assert _kinds(cleaned['data']['parts']) == _kinds(block['data']['parts'])
    to_fill = []
    assert validate_parts_block(cleaned, to_fill) == [] and to_fill == []


class TestScanPage:
    @pytest.fixture(autouse=True)
    def _setup(self, settings):
        settings.GOOGLE_VISION_API_KEY = ''
        settings.GEMINI_API_KEY = 'test-key'
        settings.PAPER_SCAN_PROVIDER = 'gemini'
        settings.PAPER_SCAN_FALLBACK = 'groq'
        settings.PAPER_SCAN_SHAPE = 'parts'

    def _scan(self, replies):
        with patch.object(scan.requests, 'post', side_effect=replies) as post, patch.object(scan.time, 'sleep'), \
                patch.object(scan, '_download', return_value=_photo_bytes()):
            result = scan.scan_page('https://x.test/p.jpg', {'school_id': 7})
        return result, post

    @staticmethod
    def _prompt(post, call=0):
        body = post.call_args_list[call].kwargs['json']
        if 'contents' in body:
            return body['contents'][0]['parts'][1]['text']
        return body['messages'][0]['content'][0]['text']

    def test_gemini_reads_parts_and_reports_its_tokens(self, stored):
        result, post = self._scan([_gemini(REPLY)])
        assert '- venn: ' in self._prompt(post) and result['shape'] == 'parts'
        assert result['usage'] == {'prompt_tokens': 4100, 'output_tokens': 900}
        assert sum(1 for b in result['blocks'] if b['type'] == 'custom') == 5

    def test_groq_fallback_keeps_the_old_block_prompt(self, stored):
        result, post = self._scan([_gemini({}, 503), _gemini({}, 503), _groq(PLAY_GROUP_REPLY)])
        assert 'Block types and their data fields' in self._prompt(post, 2)
        assert result['provider'] == 'groq' and result['shape'] == 'blocks'
        assert result['usage'] == {'prompt_tokens': 3000, 'output_tokens': 400}

    def test_the_switch_puts_gemini_back_on_the_old_prompt(self, settings, stored):
        settings.PAPER_SCAN_SHAPE = 'blocks'
        result, post = self._scan([_gemini(PLAY_GROUP_REPLY)])
        assert 'Block types and their data fields' in self._prompt(post) and result['shape'] == 'blocks'


def test_a_numbered_list_cut_by_a_page_break_is_joined():
    def page(title, n):
        return {'blocks': [{'id': title + str(n), 'type': 'custom', 'title': title, 'marks': n, 'data': {'parts': [
            {'id': 'l', 'kind': 'list', 'template': [{'id': 'q', 'kind': 'text'}],
             'items': [{'q': {'text': f'{title} {i}'}} for i in range(n)]}]}}]}
    merged = scan.merge_pages([(1, page('Answer these.', 3)), (2, page('', 2))])
    assert len(merged['blocks']) == 1 and merged['blocks'][0]['marks'] == 5
    assert len(merged['blocks'][0]['data']['parts'][0]['items']) == 5
    other = scan.merge_pages([(1, page('Answer these.', 3)), (2, page('Something else.', 2))])
    assert len(other['blocks']) == 2



class TestFoundInRunOne:
    """Fixes from the first test-set run (docs/QUESTION_PARTS_PHASE7.md, batch 7b)."""

    def test_a_heading_with_no_parts_key_is_a_section_heading(self, stored):
        result = scan.clean_result({'questions': [{'title': 'Test - Math'}]}, _resolver())
        assert [b['type'] for b in result['blocks']] == ['section_heading'] and not result['notes']

    def test_a_bad_setting_is_dropped_not_the_whole_part(self, stored):
        table = {'kind': 'table', 'rows': 1, 'cols': 2, 'widths': [4, 2],
                 'cells': [[{'parts': [{'kind': 'text', 'text': 'Hunza'}]}, {'parts': [{'kind': 'text', 'text': 'Rubies'}]}]]}
        block, notes = sp.clean_parts_block({'title': 'Match the places.', 'parts': [table]}, _resolver())
        assert block['data']['parts'][0]['kind'] == 'table' and 'widths' not in block['data']['parts'][0] and not notes

    def test_part_settings_do_not_make_an_urdu_paper_english(self, stored):
        grid = {'title': 'ا سے ے تک حروفِ تہجی لکھیے۔', 'parts': [
            {'kind': 'table', 'rows': 2, 'cols': 2, 'border': 'all', 'heading_row': False, 'cells': [[{}, {}], [{}, {}]]}]}
        result = scan.clean_result({'header': {'school_name': 'The Focus Montessori & School'}, 'questions': [grid]},
                                   _resolver())
        assert result['direction'] == 'rtl'

    @pytest.mark.parametrize('said, shown', [
        (r'___ \times 10 = 940', '___ × 10 = 940'),
        (r'Sum of the angles = 360^\circ', 'Sum of the angles = 360°'),
        (r'It is on the 10^{\text{th}} day.', 'It is on the 10th day.'),
        (r'91 \div 13 =', '91 ÷ 13 ='),
    ])
    def test_latex_signs_without_dollars_become_plain_signs(self, said, shown):
        assert scan.rich_text(said) == shown

    def test_signs_inside_dollars_stay_an_equation(self):
        assert 'data-latex="3 \\times 4"' in scan.rich_text(r'$3 \times 4$ = 12')



class TestRunTwo:
    """Changes made for run 2 of the test set (crop-first pictures, prompt hints, a row's whole-line answer)."""

    def test_the_prompt_asks_for_crops_first_and_names_the_printed_look(self):
        prompt = sp.build_parts_prompt({})
        assert prompt.index('"crop"') < prompt.index('a picture the app draws') < prompt.index('library picture')
        assert '"tick"' in prompt and 'egg' in prompt and 'Count pictures exactly' in prompt

    def test_a_whole_line_answer_beside_text_fills_the_row(self):
        from pathlib import Path
        from examinations.paper_blocks import layouts
        from examinations.paper_blocks.html_renderer import render_html
        from examinations.paper_blocks.pictures import PictureStore
        block = {'id': 'b', 'type': 'custom', 'title': 'Write in words.', 'marks': 2, 'data': {'parts': [
            {'id': 'r', 'kind': 'row', 'children': [{'id': 't', 'kind': 'text', 'text': '198'},
                                                     {'id': 'a', 'kind': 'answer_line', 'length': 'full'}]}]}}
        html = render_html({'direction': 'ltr', 'header': {}, 'blocks': [block]},
                           PictureStore([Path(layouts.__file__).parent / 'samples' / 'pictures']))
        assert '<div class="pcell grow"><span class="aline full">' in html and '.prow > .pcell.grow' in html


    def test_grid_cells_counted_from_zero_are_moved_to_one(self, stored):
        raw = {'title': 'Write 681 to 700.', 'parts': [
            {'kind': 'writing', 'style': 'grid', 'rows': 2, 'cols': 10, 'filled': {'0,0': '681', '1,9': '700'}}]}
        block, notes = sp.clean_parts_block(raw, _resolver())
        assert block['data']['parts'][0]['filled'] == {'1,1': '681', '2,10': '700'} and not notes


class TestDesigns:
    """The design named for the review, and used by the question bank to file numbered parts one by one."""

    @staticmethod
    def _list(*kinds, **item):
        template = [{'id': f't{i}', 'kind': k} if isinstance(k, str) else {'id': f't{i}', **k} for i, k in enumerate(kinds)]
        return [{'id': 'l', 'kind': 'list', 'template': template, 'items': [item]}]

    @pytest.mark.parametrize('kinds, item, design', [
        (['text', 'options'], {'t1': {'options': [{'text': 'a'}, {'text': 'b'}]}}, 'mcq'),
        (['blanks', 'options'], {'t1': {'options': [{'text': 'a'}, {'text': 'b'}]}}, 'mcq'),
        (['text', 'options'], {'t1': {'options': [{'picture': 'cat'}, {'picture': 'dog'}]}}, None),
        (['text', 'options'], {'t1': {'options': [{'text': c} for c in 'abcde']}}, None),
        (['text', 'true_false'], {}, 'true_false'),
        (['picture', 'blanks'], {}, 'fill_blank'),
        ([{'kind': 'row', 'children': [{'id': 'a', 'kind': 'text'}, {'id': 'b', 'kind': 'answer_line'}]}], {}, 'short_answer'),
        (['text', {'kind': 'writing', 'lines': 10}], {}, 'long_answer'),
        (['text', 'answer_box'], {}, None),
    ])
    def test_numbered_lists(self, kinds, item, design):
        assert sp.infer_design(self._list(*kinds, **item)) == design

    def test_other_questions(self):
        col = lambda kind: [{'kind': kind}]
        assert sp.infer_design([{'kind': 'columns', 'columns': [col('text'), col('text')]}]) == 'matching'
        assert sp.infer_design([{'kind': 'columns', 'columns': [col('picture'), col('text')]}]) == 'match_columns'
        assert sp.infer_design([{'kind': 'row', 'children': [{'kind': 'column_sum'}]}]) == 'column_sums'
        assert sp.infer_design([{'kind': 'table'}]) is None and sp.infer_design([]) is None

    def test_every_name_is_a_real_design(self):
        from examinations.paper_blocks.designs import designs_for_api
        real = {d['id'] for d in designs_for_api()}
        named = set(sp._SINGLE_PART_DESIGNS.values()) | set(sp._ROW_DESIGNS.values()) | {
            'mcq', 'true_false', 'fill_blank', 'short_answer', 'long_answer', 'count_write', 'word_bank_blanks',
            'passage_questions', 'read_graph', 'matching', 'match_columns', 'number_path', 'writing_grid',
            'handwriting_lines', 'pictograph', 'draw_graph'}
        assert named <= real, named - real

    def test_a_scanned_mcq_goes_to_the_bank_part_by_part(self, stored):
        from examinations.paper_document import _parts_item_fields, _per_item_design
        block = scan.clean_result(deepcopy(REPLY), _resolver())['blocks'][1]
        assert block['design'] == 'mcq' and _per_item_design(block)
        fields = _parts_item_fields(block, block['data']['parts'][0]['items'][0])
        assert fields['question_type'] == 'MCQ' and fields['option_a'] == 'east' and fields['correct_answer'] == 'A'


class TestPointers:
    """Pointers move from % of the drawing (the model) to % of its box (the editor): a 330 x 280 box at size m."""

    @staticmethod
    def _points(picture):
        raw = {'title': 'Label it.', 'parts': [{'kind': 'label_picture', 'picture': picture, 'pointers': [
            {'x': 0, 'y': 0, 'side': 'left'}, {'x': 50, 'y': 50, 'side': 'left'}, {'x': 100, 'y': 100, 'side': 'right'}]}]}
        block, _notes = sp.clean_parts_block(raw, _resolver())
        return [(p['x'], p['y']) for p in block['data']['parts'][0]['pointers']]

    def test_a_tall_drawing_is_narrower_than_its_box(self, stored):
        # The photo is 1000 x 1400: this crop is 200 wide and 560 tall, so it fills 100 of the box's 330 across.
        assert self._points({'crop': [100, 100, 500, 300], 'label': 'boy'}) == [(35, 0), (50, 50), (65, 100)]

    def test_a_wide_drawing_is_shorter_than_its_box(self, stored):
        assert self._points({'crop': [100, 100, 300, 900], 'label': 'bus'}) == [(0, 29), (50, 50), (100, 71)]

    def test_a_drawing_of_unknown_shape_is_left_alone(self, stored):
        assert self._points('no such picture') == [(0, 0), (50, 50), (100, 100)]


class TestNothingIsLost:
    """Class 1 Maths, 2026-12-08: parts in too many layouts were dropped, and list items came back empty."""

    @staticmethod
    def _cleaner():
        from unittest.mock import MagicMock
        from examinations.paper_scan_parts import _Cleaner
        return _Cleaner(MagicMock())

    def test_a_layout_too_deep_leaves_its_parts_behind(self):
        cleaner = self._cleaner()
        raw = {'kind': 'text', 'text': 'kept'}
        for _ in range(5):
            raw = {'kind': 'row', 'children': [raw]}
        part, depth = cleaner.parts([raw], 0)[0], 0
        while part['kind'] == 'row':
            part, depth = part['children'][0], depth + 1
        assert part['text'] == 'kept' and depth == 3 and cleaner.notes == []

    def test_a_list_too_deep_is_written_out(self):
        inner = {'kind': 'list', 'template': [{'id': 'q', 'kind': 'text'}], 'items': [{'q': {'text': 'one'}}, {'q': {'text': 'two'}}]}
        raw = {'kind': 'row', 'children': [{'kind': 'frame', 'children': [{'kind': 'row', 'children': [inner]}]}]}
        row = self._cleaner().parts([raw], 0)[0]['children'][0]['children'][0]
        assert [p['text'] for p in row['children']] == ['one', 'two']

    def test_item_content_inside_its_layout_part(self):
        template = [{'id': 'r', 'kind': 'row', 'children': [{'id': 'q', 'kind': 'text'}, {'id': 'o', 'kind': 'answer_box'}]}]
        want = [{'q': {'text': 'Sky'}}]
        for item in ({'q': {'text': 'Sky'}}, {'r': {'q': {'text': 'Sky'}}},
                     {'r': {'children': [{'id': 'q', 'kind': 'text', 'text': 'Sky'}, {'id': 'o', 'kind': 'answer_box'}]}}):
            part = self._cleaner().part({'kind': 'list', 'id': 'l', 'template': template, 'items': [item]}, 0)
            assert [{k: v for k, v in got.items() if k == 'q'} for got in part['items']] == want, item

    def test_content_for_no_part_is_reported(self):
        cleaner = self._cleaner()
        cleaner.part({'kind': 'list', 'template': [{'id': 'q', 'kind': 'text'}], 'items': [{'zz': {'text': 'lost'}}]}, 0)
        assert any('left out' in note for note in cleaner.notes)

    def test_a_list_whose_parts_differ_is_written_out(self):
        raw = {'id': 'l', 'kind': 'list', 'numbering': 'letter', 'template': [{'id': 'r', 'kind': 'row'}], 'items': [
            {'r': {'children': [{'id': 't', 'kind': 'text', 'text': '7 + 9 ='}, {'id': 'a', 'kind': 'answer_line'}]}},
            {'r': {'children': [{'id': 'u', 'kind': 'text', 'text': 'The longer one is'}]}}]}
        parts = self._cleaner().parts([raw], 0)
        assert [p['kind'] for p in parts] == ['row', 'row']
        assert [[c.get('text') for c in p['children']] for p in parts] == [['(a)', '7 + 9 =', None], ['(b)', 'The longer one is']]

    def test_an_ordinary_list_is_left_alone(self):
        raw = {'id': 'l', 'kind': 'list', 'template': [{'id': 'q', 'kind': 'text'}], 'items': [{'q': {'text': 'x'}}]}
        assert [p['kind'] for p in self._cleaner().parts([raw], 0)] == ['list']

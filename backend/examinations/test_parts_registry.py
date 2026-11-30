"""Question Parts Phase 1 (docs/QUESTION_PARTS_PHASE1.md): the parts registry and its checks.

No database: parts are plain JSON. The fixtures are the test-set questions in docs/paper-contract/parts-fixtures.json.
"""
import json
from copy import deepcopy
from pathlib import Path

import pytest

from examinations.paper_blocks import parts as parts_mod
from examinations.paper_blocks.registry import (
    per_item_marks, registry_for_api, structure_row, total_marks, validate_block, validate_document,
)

FIXTURES = Path(__file__).resolve().parents[2] / 'docs' / 'paper-contract' / 'parts-fixtures.json'


def fixtures():
    return json.loads(FIXTURES.read_text(encoding='utf-8'))['questions']


def fixture(name):
    return deepcopy(next(q['block'] for q in fixtures() if q['id'] == name))


def custom(*parts, **extra):
    return {'id': 'q', 'type': 'custom', 'title': 'Q', 'marks': 4, 'data': {'parts': list(parts)}, **extra}


def mcq_list(items, **extra):
    return {'id': 'l', 'kind': 'list', 'numbering': 'roman', **extra,
            'template': [{'id': 't', 'kind': 'text'}, {'id': 'o', 'kind': 'options'}], 'items': items}


def item(text='<p>Q?</p>', options=('a', 'b'), answer=None):
    out = {'t': {'text': text}, 'o': {'options': [{'text': o} for o in options]}}
    if answer is not None:
        out['o']['answer'] = answer
    return out


class TestFixtures:
    @pytest.mark.parametrize('question', fixtures(), ids=lambda q: q['id'])
    def test_every_test_set_question_is_valid_and_complete(self, question):
        to_fill = []
        assert validate_block(question['block'], to_fill) == []
        assert to_fill == []

    def test_a_parts_question_counts_in_the_paper_total(self):
        document = {'blocks': [fixture('TS01'), fixture('TS03'), {'type': 'section_heading', 'title': 'A'}]}
        assert validate_document(document) == []
        assert total_marks(document) == 10


class TestChecks:
    def test_unknown_kinds_and_bad_values_are_named(self):
        errors = validate_block(custom(
            {'kind': 'hologram'},
            {'id': 'o', 'kind': 'options', 'options': [{'text': 'only one'}], 'answer': [5]},
            {'id': 'w', 'kind': 'writing', 'style': 'grid', 'rows': 99},
        ))
        assert "A part: unknown part kind 'hologram'." in errors
        assert 'Options (o): Options: needs at least 2 entries.' in errors
        assert 'Options (o): a correct option is not one of the options.' in errors
        assert 'Writing space (w): Rows: must be between 1 and 30.' in errors

    def test_a_design_needs_ids_and_items_may_only_fill_design_parts(self):
        no_id = custom({'kind': 'list', 'template': [{'kind': 'text'}], 'items': [{}]})
        assert any('needs an id' in e for e in validate_block(no_id))
        stray = custom(mcq_list([dict(item(), zz={'text': 'x'})]))
        assert any("'zz' is not a part of the design" in e for e in validate_block(stray))

    def test_ids_must_be_unique_but_list_items_share_their_designs_ids(self):
        fine = custom(mcq_list([item(), item(), item()]))
        assert validate_block(fine) == []
        twice = custom({'id': 'a', 'kind': 'text', 'text': 'x'}, {'id': 'a', 'kind': 'text', 'text': 'y'})
        assert any("'a' is used twice" in e for e in validate_block(twice))

    def test_parts_nest_at_most_three_deep(self):
        def frame(inner, n):
            return {'id': f'f{n}', 'kind': 'frame', 'children': [inner]}
        text = {'id': 't', 'kind': 'text', 'text': 'x'}
        assert validate_block(custom(frame(frame(frame(text, 1), 2), 3))) == []
        errors = validate_block(custom(frame(frame(frame(frame(text, 1), 2), 3), 4)))
        assert any('at most 3 deep' in e for e in errors)

    def test_a_question_has_at_most_200_parts(self):
        many = [{'id': f't{i}', 'kind': 'text', 'text': 'x'} for i in range(201)]
        assert any('at most 200 parts' in e for e in validate_block(custom(*many)))

    def test_attempt_cannot_be_more_than_the_parts(self):
        errors = validate_block(custom(mcq_list([item(), item()], attempt=3)))
        assert any('Attempt any: cannot be more than the number of parts' in e for e in errors)

    def test_table_cells_must_match_rows_and_columns(self):
        table = {'id': 'tb', 'kind': 'table', 'rows': 2, 'cols': 2, 'cells': [[{}, {}]]}
        assert any('must have 2 rows of 2 cells' in e for e in validate_block(custom(table)))

    def test_matches_must_point_at_real_entries(self):
        columns = fixture('TS02')['data']['parts'][0]
        columns['answer'] = [[[0, 0], [1, 9]]]
        assert any('not there' in e for e in validate_block(custom(columns)))


class TestStillToFill:
    def test_empty_content_is_still_to_fill_not_an_error(self):
        half = custom(mcq_list([item(), {'t': {'text': ''}}]))
        to_fill = []
        assert validate_block(half, to_fill) == []
        assert to_fill == ['Numbered parts (l) part 2, Text (t): Text', 'Numbered parts (l) part 2, Options (o): Options']

    def test_an_optional_part_may_stay_empty(self):
        design = mcq_list([item()])
        design['template'].insert(0, {'id': 'p', 'kind': 'picture', 'optional': True})
        to_fill = []
        assert validate_block(custom(design), to_fill) == [] and to_fill == []

    def test_a_question_with_no_parts_yet(self):
        to_fill = []
        assert validate_block(custom(), to_fill) == [] and to_fill == ['Parts']
        assert validate_block(custom()) == ['has no parts.']

    def test_one_list_item_can_be_checked_on_its_own(self):
        design = mcq_list([item(), {'t': {'text': ''}}])
        assert parts_mod.item_to_fill(design, design['items'][0]) is False
        assert parts_mod.item_to_fill(design, design['items'][1]) is True


class TestShapeHelpers:
    def test_walk_resolves_list_items_in_print_order(self):
        texts = [p.get('text') for p in parts_mod.walk(fixture('TS01')['data']['parts']) if p['kind'] == 'text']
        assert texts[0] == '<p>Masjid is a word from:</p>' and len(texts) == 4

    def test_structure_rows_count_items_and_marks_are_shared(self):
        assert structure_row(fixture('TS01')) == {'type': 'custom', 'marks': 4, 'design': 'mcq', 'parts': 4}
        assert structure_row(fixture('TS03'))['parts'] == 6
        assert per_item_marks(fixture('TS01')) == 1.0
        attempt = custom(mcq_list([item(), item(), item(), item()], attempt=2))
        assert per_item_marks(attempt) == 2.0

    def test_missing_ids_are_given_outside_designs(self):
        parts = parts_mod.normalize_parts([{'kind': 'text', 'text': 'x'}, {'id': 'p1', 'kind': 'row', 'children': [
            {'kind': 'answer_box'}]}])
        ids = [p['id'] for p in parts_mod.walk_raw(parts)]
        assert len(ids) == len(set(ids)) == 3

    def test_the_old_type_list_does_not_offer_custom_yet(self):
        # Hidden from the type pickers and from the scan prompt until the parts editors exist (Phase 2).
        assert 'custom' not in {row['type'] for row in registry_for_api()}
        from examinations.paper_scan_blocks import describe_blocks
        assert 'custom' not in describe_blocks()

    def test_every_kind_is_served_with_the_common_fields(self):
        kinds = parts_mod.parts_for_api()
        assert {k['kind'] for k in kinds} == set(parts_mod.PART_KINDS)
        assert all({'align', 'width', 'optional'} <= {f['name'] for f in k['fields']} for k in kinds)

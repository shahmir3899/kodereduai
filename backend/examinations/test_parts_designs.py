"""Question Parts Phase 1: today's 20 question types as built-in designs (paper_blocks/designs.py)."""
import json
from pathlib import Path

import pytest

from examinations.paper_blocks import layouts
from examinations.paper_blocks.designs import PRESET_DESIGNS, designs_for_api, from_old_block, to_old_block
from examinations.paper_blocks.registry import BLOCK_TYPES, LAYOUT_BLOCKS, validate_block

SAMPLES = Path(layouts.__file__).parent / 'samples'


def _sample_blocks():
    return [b for p in sorted(SAMPLES.glob('*.json')) for b in json.loads(p.read_text(encoding='utf-8'))['blocks']
            if b['type'] not in LAYOUT_BLOCKS]


@pytest.mark.parametrize('block', _sample_blocks(), ids=lambda b: f'{b["type"]}-{b.get("id")}')
def test_every_sample_question_becomes_a_valid_parts_question(block):
    parts = from_old_block(block)
    assert parts['type'] == 'custom' and parts['design'] == block['type']
    assert parts['title'] == block.get('title') and parts.get('marks') == block.get('marks')
    assert validate_block(parts, []) == []


def test_every_type_has_a_design_and_every_design_is_well_formed():
    designs = {d['id']: d for d in designs_for_api()}
    assert {i for i, d in designs.items() if not d.get('new')} == set(BLOCK_TYPES) - LAYOUT_BLOCKS
    for design in designs.values():
        assert validate_block({'type': 'custom', 'design': design['id'], 'data': {'parts': design['parts']}}, []) == [], design['id']


@pytest.mark.parametrize('block', [b for b in _sample_blocks() if b['type'] in PRESET_DESIGNS],
                         ids=lambda b: f'{b["type"]}-{b.get("id")}')
def test_built_in_activity_designs_are_recognised_while_unchanged(block):
    back = to_old_block(from_old_block(block))
    assert back is not None and back['type'] == block['type']
    changed = from_old_block(block)
    changed['data']['parts'].append({'id': 'extra', 'kind': 'text', 'text': 'x'})
    assert to_old_block(changed) is None


def test_a_text_question_keeps_its_bank_link_and_bloom_level_on_the_part():
    block = {'type': 'mcq', 'data': {'items': [{'text': 'Q', 'options': ['a', 'b'], 'answer': 'B', 'question_id': 7,
                                                 'bloom_level': 'apply'}]}}
    item = from_old_block(block)['data']['parts'][0]['items'][0]
    assert item['question_id'] == 7 and item['bloom_level'] == 'apply' and item['opts']['answer'] == [1]


def test_the_part_list_file_for_web_and_phone_tests_is_current():
    """docs/paper-contract/parts-kinds.json is what GET paper-parts/ serves; the editors' tests read it. If this fails,
    write it again (see the file's "about")."""
    from examinations.paper_blocks.parts import GROUPS, parts_for_api
    path = Path(__file__).resolve().parents[2] / 'docs' / 'paper-contract' / 'parts-kinds.json'
    saved = json.loads(path.read_text(encoding='utf-8'))
    assert saved['kinds'] == json.loads(json.dumps(parts_for_api()))
    assert saved['groups'] == GROUPS
    assert saved['designs'] == json.loads(json.dumps(designs_for_api()))


def test_the_old_type_conversion_file_for_web_and_phone_is_current():
    """docs/paper-contract/parts-from-old.json is what from_old_block gives; partsDocument.fromOldBlock is tested
    against it. If this fails, write it again from the cases in it."""
    path = Path(__file__).resolve().parents[2] / 'docs' / 'paper-contract' / 'parts-from-old.json'
    cases = json.loads(path.read_text(encoding='utf-8'))['cases']
    assert len(cases) >= 40
    for case in cases:
        assert from_old_block(case['old']) == case['parts'], case['old'].get('type')

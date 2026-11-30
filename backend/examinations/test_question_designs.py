"""Question Parts Phase 2: question designs saved for the whole school (examinations/question_designs.py)."""
import json
from copy import deepcopy
from pathlib import Path

import pytest

from examinations.models import QuestionDesign
from examinations.paper_blocks.parts import strip_content

URL = '/api/examinations/question-designs/'
FIXTURES = Path(__file__).resolve().parents[2] / 'docs' / 'paper-contract' / 'parts-fixtures.json'


def _parts(name):
    questions = json.loads(FIXTURES.read_text(encoding='utf-8'))['questions']
    return deepcopy(next(q['block'] for q in questions if q['id'] == name)['data']['parts'])


def _save(api, seed_data, name='Boxed options', parts=None, who='teacher', school='SID_A'):
    return api.post(URL, {'name': name, 'parts': parts or _parts('TS01'), 'based_on': 'mcq'},
                    seed_data['tokens'][who], seed_data[school])


class TestStripping:
    def test_content_goes_but_the_size_stays(self):
        stripped = strip_content(_parts('TS01'))
        holder = stripped[0]
        assert holder['items'] == [{}, {}, {}, {}]
        assert holder['template'][1] == {'id': 'p3', 'kind': 'options', 'style': 'boxed', 'keys': 'none', 'per_row': 'auto'}
        table = strip_content(_parts('TS03'))[0]
        assert len(table['cells']) == 6 and table['cells'][0][0]['parts'][0] == {'id': 'c1', 'kind': 'text'}
        assert 'answer' not in table['cells'][0][1]
        columns = strip_content(_parts('TS02'))[0]
        assert 'answer' not in columns and len(columns['columns'][1]) == 4
        assert all('text' not in entry for entry in columns['columns'][0])


@pytest.mark.django_db
class TestSavedDesigns:
    def test_a_teacher_saves_a_design_for_the_whole_school(self, api, seed_data):
        response = _save(api, seed_data)
        assert response.status_code == 201, response.content
        body = response.json()
        assert body['based_on'] == 'mcq' and body['can_change'] is True
        assert body['parts'][0]['items'] == [{}, {}, {}, {}]
        listed = api.get(URL, seed_data['tokens']['principal'], seed_data['SID_A']).json()
        assert [d['name'] for d in listed] == ['Boxed options']

    def test_another_school_never_sees_it(self, api, seed_data):
        _save(api, seed_data)
        assert api.get(URL, seed_data['tokens']['admin_b'], seed_data['SID_B']).json() == []

    def test_names_are_unique_in_a_school(self, api, seed_data):
        _save(api, seed_data)
        again = _save(api, seed_data)
        assert again.status_code == 400 and 'already exists' in json.dumps(again.json())

    def test_a_design_with_broken_parts_is_refused(self, api, seed_data):
        bad = _parts('TS01') + [{'kind': 'hologram'}]
        response = _save(api, seed_data, parts=bad)
        assert response.status_code == 400 and 'hologram' in json.dumps(response.json())
        assert not QuestionDesign.objects.exists()

    def test_only_its_teacher_or_an_admin_can_rename_or_delete_it(self, api, seed_data):
        design_id = _save(api, seed_data, who='admin').json()['id']
        teacher, sid = seed_data['tokens']['teacher'], seed_data['SID_A']
        assert api.patch(f'{URL}{design_id}/', {'name': 'Mine now'}, teacher, sid).status_code == 403
        assert api.delete(f'{URL}{design_id}/', teacher, sid).status_code == 403
        own = _save(api, seed_data, name='Teacher design').json()['id']
        assert api.patch(f'{URL}{own}/', {'name': 'Renamed'}, teacher, sid).status_code == 200
        assert api.delete(f'{URL}{own}/', seed_data['tokens']['principal'], sid).status_code == 204
        assert list(QuestionDesign.objects.values_list('name', flat=True)) == ['Boxed options']

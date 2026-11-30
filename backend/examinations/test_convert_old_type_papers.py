"""Question Parts Phase 4 step 8: ``convert_old_type_papers`` lists papers still holding old-type questions and, with
``--apply``, saves them as questions made of parts. Uses the shared seed_data school."""
import io
import json
from copy import deepcopy
from pathlib import Path

import pytest
from django.core.management import call_command

from examinations.models import ExamPaper, PaperQuestion

PAPERS = '/api/examinations/exam-papers/'
CASES = Path(__file__).resolve().parents[2] / 'docs' / 'paper-contract' / 'parts-from-old.json'


def _old_mcq():
    cases = json.loads(CASES.read_text(encoding='utf-8'))['cases']
    return deepcopy(next(c['old'] for c in cases if c['old']['type'] == 'mcq'))


def _run(*args):
    out = io.StringIO()
    call_command('convert_old_type_papers', *args, stdout=out)
    return out.getvalue()


@pytest.mark.django_db
def test_dry_run_changes_nothing_and_apply_saves_parts(api, seed_data):
    response = api.post(f'{PAPERS}ensure-draft/', {
        'class_obj': seed_data['classes'][0].id, 'subject': seed_data['subjects'][0].id,
        'paper_title': 'Old type paper', 'duration_minutes': 60,
    }, seed_data['tokens']['admin'], seed_data['SID_A'])
    assert response.status_code == 201, response.content
    paper = ExamPaper.objects.get(id=response.json()['id'])
    old = {'version': 1, 'header': {}, 'blocks': [{'id': 'h', 'type': 'section_heading', 'title': 'Part A'}, _old_mcq()]}
    ExamPaper.objects.filter(id=paper.id).update(document=old)

    listed = _run()
    assert f'WOULD CONVERT paper {paper.id}' in listed and '1 old-type block(s)' in listed
    paper.refresh_from_db()
    assert paper.document['blocks'][1]['type'] == 'mcq'

    assert f'CONVERTED paper {paper.id}' in _run('--apply')
    paper.refresh_from_db()
    assert [b['type'] for b in paper.document['blocks']] == ['section_heading', 'custom']
    assert paper.document['blocks'][1]['design'] == 'mcq'
    assert PaperQuestion.objects.filter(exam_paper=paper).exists()
    assert f'paper {paper.id}' not in _run()  # nothing left to convert

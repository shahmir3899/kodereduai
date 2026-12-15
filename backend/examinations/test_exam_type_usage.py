"""Exam type usage counts and the exams list (docs/EXAM_TYPE_USAGE_PLAN.md)."""
from datetime import date

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext

from examinations.exam_type_usage import usage_by_type
from examinations.models import Exam, ExamGroup, ExamType, Question


pytestmark = pytest.mark.django_db

URL = '/api/examinations/exam-types/'


@pytest.fixture
def make(seed_data):
    """make.type(name), make.group(type, name), make.exam(type, name, class_index, **fields)"""
    school, year = seed_data['school_a'], seed_data['academic_year']

    class Make:
        def type(self, name):
            return ExamType.objects.create(school=school, name=f'SEED_TEST_{name}')

        def group(self, kind, name):
            return ExamGroup.objects.create(school=school, academic_year=year, exam_type=kind, name=f'SEED_TEST_{name}')

        def exam(self, kind, name, class_index=0, **fields):
            return Exam.objects.create(school=school, academic_year=year, exam_type=kind, name=f'SEED_TEST_{name}',
                                       class_obj=seed_data['classes'][class_index], **fields)

    return Make()


def _usage(api, seed_data, kind, role='admin'):
    res = api.get(f'{URL}?page_size=9999&with_usage=true', seed_data['tokens'][role], seed_data['SID_A'])
    assert res.status_code == 200, res.content
    return next(r for r in res.json()['results'] if r['id'] == kind.id).get('usage')


def _delete_status(api, seed_data, kind):
    return api.delete(f'{URL}{kind.id}/', seed_data['tokens']['admin'], seed_data['SID_A']).status_code


def test_a_group_counts_once_and_a_test_counts_once(seed_data, make, api):
    kind = make.type('Mid')
    group = make.group(kind, 'Mid-Term')
    for i in range(3):
        make.exam(kind, f'Mid {i}', i, exam_group=group, start_date=date(2025, 9, 1), end_date=date(2025, 9, 5 + i))
    make.exam(kind, 'Quiz', start_date=date(2025, 10, 2))
    assert _usage(api, seed_data, kind) == {
        'exam_count': 2, 'year_count': 1, 'latest_date': '2025-10-02',
        'removed_count': 0, 'question_count': 0, 'can_delete': False,
    }
    assert _delete_status(api, seed_data, kind) == 409


def test_one_active_class_keeps_a_group_in_use(seed_data, make, api):
    kind = make.type('Partly')
    group = make.group(kind, 'Partly')
    make.exam(kind, 'A', 0, exam_group=group, is_active=False)
    make.exam(kind, 'B', 1, exam_group=group)
    usage = _usage(api, seed_data, kind)
    assert (usage['exam_count'], usage['removed_count']) == (1, 0)


def test_removed_exam_is_separate_and_still_blocks_delete(seed_data, make, api):
    kind = make.type('Old')
    make.exam(kind, 'Old', is_active=False)
    usage = _usage(api, seed_data, kind)
    assert (usage['exam_count'], usage['removed_count'], usage['can_delete']) == (0, 1, False)
    assert _delete_status(api, seed_data, kind) == 409


def test_group_without_exams_still_blocks_delete(seed_data, make, api):
    kind = make.type('Empty')
    make.group(kind, 'Empty')
    usage = _usage(api, seed_data, kind)
    assert (usage['exam_count'], usage['removed_count'], usage['can_delete']) == (0, 1, False)
    assert _delete_status(api, seed_data, kind) == 409


def test_unused_type_can_be_deleted_and_names_its_questions(seed_data, make, api):
    kind = make.type('Unused')
    Question.objects.create(school=seed_data['school_a'], subject=seed_data['subjects'][0], exam_type=kind,
                            question_text='SEED_TEST_question', question_type='SHORT', marks=2)
    usage = _usage(api, seed_data, kind)
    assert (usage['exam_count'], usage['question_count'], usage['can_delete']) == (0, 1, True)
    assert _delete_status(api, seed_data, kind) == 204


def test_usage_is_opt_in(seed_data, make, api):
    kind = make.type('Plain')
    res = api.get(f'{URL}?page_size=9999', seed_data['tokens']['admin'], seed_data['SID_A'])
    assert 'usage' not in next(r for r in res.json()['results'] if r['id'] == kind.id)


def test_exams_list_is_newest_first_with_class_counts(seed_data, make, api):
    kind = make.type('List')
    group = make.group(kind, 'Finals')
    make.exam(kind, 'F1', 0, exam_group=group, start_date=date(2025, 12, 1), end_date=date(2025, 12, 5))
    make.exam(kind, 'F2', 1, exam_group=group, start_date=date(2025, 12, 1), end_date=date(2025, 12, 6))
    make.exam(kind, 'Quiz', start_date=date(2025, 9, 1))
    make.exam(kind, 'No date')
    res = api.get(f'{URL}{kind.id}/exams/', seed_data['tokens']['manager'], seed_data['SID_A'])
    assert res.status_code == 200, res.content
    rows = res.json()
    assert [r['name'] for r in rows] == ['SEED_TEST_Finals', 'SEED_TEST_Quiz', 'SEED_TEST_No date']
    assert rows[0] == {
        'name': 'SEED_TEST_Finals', 'academic_year_name': seed_data['academic_year'].name,
        'start_date': '2025-12-01', 'end_date': '2025-12-06', 'class_count': 2, 'is_group': True, 'removed': False,
    }


def test_access(seed_data, make, api):
    kind = make.type('Access')
    assert _usage(api, seed_data, kind, 'manager') is not None
    # A teacher still gets the plain list for the pickers, without the school-wide counts.
    assert _usage(api, seed_data, kind, 'teacher') is None
    assert api.get(f'{URL}{kind.id}/exams/', seed_data['tokens']['teacher'], seed_data['SID_A']).status_code == 403
    assert api.get(f'{URL}{kind.id}/exams/', seed_data['tokens']['admin_b'], seed_data['SID_B']).status_code == 404


def test_query_count_does_not_grow_with_types(make):
    ids = []
    for i in range(6):
        kind = make.type(f'Q{i}')
        make.exam(kind, f'Q{i}')
        ids.append(kind.id)
    with CaptureQueriesContext(connection) as ctx:
        usage_by_type(ids)
    assert len(ctx) == 3

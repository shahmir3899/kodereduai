"""GET exams/{id}/marks-missing/: why Announce Results is off."""
from datetime import date

import pytest

from academic_sessions.models import StudentEnrollment
from examinations.models import Exam, ExamSubject, ExamType, StudentMark
from students.models import Class, Student

pytestmark = pytest.mark.django_db


@pytest.fixture
def ctx(seed_data):
    school, year = seed_data['school_a'], seed_data['academic_year']
    cls = Class.objects.create(school=school, name='SEED_TEST_Missing', grade_level=3)
    exam = Exam.objects.create(
        school=school, academic_year=year, class_obj=cls, name='SEED_TEST_Missing exam',
        exam_type=ExamType.objects.create(school=school, name='SEED_TEST_Missing type'),
        start_date=date(2025, 9, 1), end_date=date(2025, 9, 5),
    )
    maths, urdu = [
        ExamSubject.objects.create(school=school, exam=exam, subject=s, total_marks=100, passing_marks=33)
        for s in seed_data['subjects'][:2]
    ]
    maths.marking_scheme = [{'key': k, 'label': k, 'title': '', 'max': 50} for k in 'ab']
    maths.save()

    def enroll(i, admitted=None, **kwargs):
        student = Student.objects.create(
            school=school, class_obj=cls, roll_number=str(i), name=f'SEED_TEST_S{i}', admission_date=admitted)
        StudentEnrollment.objects.create(
            school=school, student=student, academic_year=year, class_obj=cls, roll_number=str(i), **kwargs)
        return student

    students = [enroll(i) for i in range(1, 9)]
    enroll(20, is_active=False)  # left
    enroll(21, admitted=date(2025, 10, 1))  # admitted after the exam
    return {'exam': exam, 'maths': maths, 'urdu': urdu, 'students': students, 'school': school}


def mark(ctx, subject, student, **values):
    StudentMark.objects.create(school=ctx['school'], exam_subject=ctx[subject], student=student, **values)


def get(api, seed_data, ctx, who='admin'):
    return api.get(f"/api/examinations/exams/{ctx['exam'].id}/marks-missing/", seed_data['tokens'][who], seed_data['SID_A'])


def test_lists_what_is_left_and_agrees_with_the_count(api, seed_data, ctx):
    for s in ctx['students'][:6]:
        mark(ctx, 'urdu', s, marks_obtained=40)
    mark(ctx, 'urdu', ctx['students'][6], is_absent=True)
    mark(ctx, 'maths', ctx['students'][0], marks_obtained=80)
    mark(ctx, 'maths', ctx['students'][7], question_marks={'a': 2.5})
    body = get(api, seed_data, ctx).json()
    by_id = {s['exam_subject']: s for s in body['subjects']}
    assert by_id[ctx['urdu'].id]['missing_count'] == 1
    assert [s['name'] for s in by_id[ctx['urdu'].id]['students']] == ['SEED_TEST_S8']
    maths = by_id[ctx['maths'].id]
    assert maths['missing_count'] == 7 and len(maths['students']) == 5
    assert (maths['students'][0]['name'], maths['students'][0]['questions_blank']) == ('SEED_TEST_S8', 1)
    assert maths['students'][1] == {'id': ctx['students'][1].id, 'name': 'SEED_TEST_S2', 'questions_blank': 0}
    row = api.get(f"/api/examinations/exams/{ctx['exam'].id}/?include_marks_status=true",
                  seed_data['tokens']['admin'], seed_data['SID_A']).json()
    assert body['expected_count'] == row['marks_expected_count'] == 16
    assert body['missing_count'] == row['marks_expected_count'] - row['marks_entered_count'] == 8


def test_nothing_left_when_complete(api, seed_data, ctx):
    for s in ctx['students']:
        mark(ctx, 'maths', s, marks_obtained=1)
        mark(ctx, 'urdu', s, marks_obtained=0)
    body = get(api, seed_data, ctx).json()
    assert body['missing_count'] == 0 and body['subjects'] == []


def test_a_teacher_of_another_class_sees_no_names(api, seed_data, ctx):
    res = get(api, seed_data, ctx, 'teacher')
    assert res.status_code == 404 or res.json()['subjects'] == []

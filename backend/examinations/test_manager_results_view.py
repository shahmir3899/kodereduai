"""A manager reads results and report cards but changes nothing (docs/MANAGER_RESULTS_PLAN.md)."""
from datetime import date

import pytest

from examinations.models import Exam, ExamSubject, ExamType, StudentMark

pytestmark = pytest.mark.django_db

EX = '/api/examinations'


@pytest.fixture
def ctx(seed_data, seed_sections):
    school, year = seed_data['school_a'], seed_data['academic_year']
    exam = Exam.objects.create(
        school=school, academic_year=year, class_obj=seed_sections['master'], name='SEED_TEST_Mgr exam',
        exam_type=ExamType.objects.create(school=school, name='SEED_TEST_Mgr type'),
        start_date=date(2025, 9, 1), end_date=date(2025, 9, 5),
    )
    subject = ExamSubject.objects.create(
        school=school, exam=exam, subject=seed_data['subjects'][0], total_marks=100, passing_marks=33)
    student = seed_sections['a_students'][0]
    mark = StudentMark.objects.create(school=school, exam_subject=subject, student=student, marks_obtained=80)
    return {
        'exam': exam, 'subject': subject, 'student': student, 'mark': mark, 'year': year,
        'results': f'{EX}/exams/{exam.id}/results/',
        'card': f'{EX}/report-card/?student_id={student.id}&academic_year_id={year.id}&exam_ids={exam.id}',
    }


@pytest.mark.parametrize('role', ['admin', 'principal', 'manager', 'finance_manager'])
def test_can_read_results_and_report_card(api, seed_data, ctx, role):
    token, sid = seed_data['tokens'][role], seed_data['SID_A']
    res = api.get(ctx['results'], token, sid)
    assert res.status_code == 200, res.content
    body = res.json()
    rows = body if isinstance(body, list) else body['results']
    assert next(r for r in rows if r['student_id'] == ctx['student'].id)['total_obtained'] == 80
    card = api.get(ctx['card'], token, sid)
    assert card.status_code == 200, card.content
    assert card.json()['is_draft'] is True  # not announced yet, shown with the Draft label


def test_staff_is_still_refused(api, seed_data, ctx):
    token, sid = seed_data['tokens']['staff'], seed_data['SID_A']
    assert api.get(ctx['results'], token, sid).status_code == 403
    assert api.get(ctx['card'], token, sid).status_code == 403


def test_manager_cannot_open_marks_or_attendance(api, seed_data, ctx):
    token, sid = seed_data['tokens']['manager'], seed_data['SID_A']
    for url in (
        f'{EX}/marks/',
        f"{EX}/exams/{ctx['exam'].id}/marks-missing/",
        f"{EX}/exam-subjects/{ctx['subject'].id}/marks-roster/",
        f"{EX}/exam-subjects/{ctx['subject'].id}/marking-scheme/",
        '/api/attendance/records/',
    ):
        assert api.get(url, token, sid).status_code == 403, url


@pytest.mark.parametrize('role', ['manager', 'finance_manager'])
def test_manager_cannot_change_comments_or_print_details(api, seed_data, ctx, role):
    token, sid = seed_data['tokens'][role], seed_data['SID_A']
    exam, student, year = ctx['exam'].id, ctx['student'].id, ctx['year'].id
    overall = {'student_id': student, 'comment': 'x'}
    subject = {**overall, 'subject_id': ctx['subject'].subject_id}
    for url, data in (
        (f'{EX}/exams/{exam}/edit-comment/', overall),
        (f'{EX}/exams/{exam}/edit-comment/', subject),
        (f'{EX}/exams/{exam}/regenerate-comment/', overall),
        (f'{EX}/exams/{exam}/regenerate-comment/', subject),
        (f'{EX}/exams/{exam}/generate-comments/', {}),
        (f'{EX}/exams/{exam}/cancel-comment-job/', {}),
        (f'{EX}/report-card/meta/', {'student_id': student, 'academic_year_id': year, 'exam_ids': [exam], 'issue_date': '2025-10-01'}),
        (f'{EX}/report-card/meta/bulk/', {'student_ids': [student], 'academic_year_id': year, 'exam_ids': [exam], 'issue_date': '2025-10-01'}),
    ):
        assert api.post(url, data, token, sid).status_code == 403, url
    ctx['mark'].refresh_from_db()
    assert not ctx['mark'].ai_comment


def test_admin_can_still_edit_a_comment(api, seed_data, ctx):
    res = api.post(f"{EX}/exams/{ctx['exam'].id}/edit-comment/",
                   {'student_id': ctx['student'].id, 'subject_id': ctx['subject'].subject_id, 'comment': 'Good work'},
                   seed_data['tokens']['admin'], seed_data['SID_A'])
    assert res.status_code == 200, res.content
    ctx['mark'].refresh_from_db()
    assert ctx['mark'].ai_comment == 'Good work'


def test_other_school_is_not_readable(api, seed_data, ctx):
    """The same rows asked for by another school's user, and by the manager under another school's header."""
    for token, sid in (
        (seed_data['tokens']['admin_b'], seed_data['SID_B']),
        (seed_data['tokens']['manager'], seed_data['SID_B']),
    ):
        assert api.get(ctx['results'], token, sid).status_code in (403, 404)
        assert api.get(ctx['card'], token, sid).status_code in (403, 404)

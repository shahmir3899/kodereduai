"""
Exam status guard and the marks-entered count (docs/EXAMS_MOBILE_PARITY_PLAN.md, Step 1).

- PUBLISHED (results announced) can only be reached through Announce Results and left
  through Unpublish Results, not by editing the status.
- marks_entered_count only counts students in the expected roster, so a student who left
  after the exam no longer pushes "entered" past "expected" or completes an exam early.
"""
from datetime import date

import pytest
from django.db import connection

from academic_sessions.models import SessionClass, StudentEnrollment
from examinations.models import Exam, ExamGroup, ExamSubject, ExamType, StudentMark
from students.models import Class, Student


pytestmark = pytest.mark.django_db


@pytest.fixture
def exam_setup(seed_data):
    school, year = seed_data['school_a'], seed_data['academic_year']
    cls = seed_data['classes'][0]
    students = [s for s in seed_data['students'] if s.class_obj_id == cls.id][:3]
    enrollments = []
    for i, s in enumerate(students):
        e, _ = StudentEnrollment.objects.get_or_create(
            school=school, student=s, academic_year=year,
            defaults={'class_obj': cls, 'roll_number': str(i + 1)},
        )
        enrollments.append(e)
    StudentEnrollment.objects.filter(academic_year=year, class_obj=cls).exclude(
        id__in=[e.id for e in enrollments]).update(is_active=False)
    exam = Exam.objects.create(
        school=school, academic_year=year, class_obj=cls,
        exam_type=ExamType.objects.create(school=school, name='SEED_TEST_Term'),
        name='SEED_TEST_Term 1', start_date=date(2025, 9, 1), end_date=date(2025, 9, 5),
    )
    subject = ExamSubject.objects.create(
        school=school, exam=exam, subject=seed_data['subjects'][0], total_marks=100, passing_marks=33,
    )
    return {'exam': exam, 'subject': subject, 'students': students, 'enrollments': enrollments}


def _mark(setup, student, value=50):
    StudentMark.objects.create(
        school=setup['exam'].school, exam_subject=setup['subject'], student=student, marks_obtained=value,
    )


def _row(api, seed_data, exam):
    res = api.get(f'/api/examinations/exams/{exam.id}/?include_marks_status=true',
                  seed_data['tokens']['admin'], seed_data['SID_A'])
    assert res.status_code == 200, res.content
    return res.json()


def test_departed_students_marks_do_not_exceed_expected(seed_data, exam_setup, api):
    for s in exam_setup['students']:
        _mark(exam_setup, s)
    # One student leaves after the exam: their mark stays, but they are no longer expected.
    exam_setup['enrollments'][2].is_active = False
    exam_setup['enrollments'][2].save(update_fields=['is_active'])
    row = _row(api, seed_data, exam_setup['exam'])
    assert row['marks_expected_count'] == 2
    assert row['marks_entered_count'] == 2
    assert row['marks_entry_complete'] is True


def test_departed_students_mark_does_not_complete_the_exam(seed_data, exam_setup, api):
    students = exam_setup['students']
    _mark(exam_setup, students[0])
    _mark(exam_setup, students[2])
    exam_setup['enrollments'][2].is_active = False
    exam_setup['enrollments'][2].save(update_fields=['is_active'])
    # Students 0 and 1 are expected; only student 0 has a mark. Before the fix the departed
    # student's mark made this 2 of 2 and opened Announce Results.
    row = _row(api, seed_data, exam_setup['exam'])
    assert row['marks_entered_count'] == 1
    assert row['marks_entry_complete'] is False


def _patch(api, seed_data, exam, data):
    return api.patch(f'/api/examinations/exams/{exam.id}/', data, seed_data['tokens']['admin'], seed_data['SID_A'])


def test_edit_cannot_set_published(seed_data, exam_setup, api):
    res = _patch(api, seed_data, exam_setup['exam'], {'status': 'PUBLISHED'})
    assert res.status_code == 400
    exam_setup['exam'].refresh_from_db()
    assert exam_setup['exam'].status == 'SCHEDULED'


def test_edit_cannot_leave_published(seed_data, exam_setup, api):
    Exam.objects.filter(pk=exam_setup['exam'].pk).update(status='PUBLISHED')
    assert _patch(api, seed_data, exam_setup['exam'], {'status': 'COMPLETED'}).status_code == 400
    # Saving an announced exam with its status unchanged (what the web edit form sends) still works.
    res = _patch(api, seed_data, exam_setup['exam'], {'status': 'PUBLISHED', 'name': 'SEED_TEST_Renamed'})
    assert res.status_code == 200, res.content


def test_edit_other_statuses_still_works(seed_data, exam_setup, api):
    res = _patch(api, seed_data, exam_setup['exam'], {'status': 'MARKS_ENTRY'})
    assert res.status_code == 200, res.content
    exam_setup['exam'].refresh_from_db()
    assert exam_setup['exam'].status == 'MARKS_ENTRY'


def test_exam_type_create_reply_has_its_id(seed_data, api):
    # The exam wizards (web and phone) select the type they just created by this id.
    res = api.post('/api/examinations/exam-types/', {'name': 'SEED_TEST_Quarterly', 'weight': 25},
                   seed_data['tokens']['admin'], seed_data['SID_A'])
    assert res.status_code == 201, res.content
    body = res.json()
    assert ExamType.objects.get(pk=body['id']).name == 'SEED_TEST_Quarterly'


# ── Several exams counted in one list ───────────────────────────────────────
# Only PostgreSQL ever got this wrong (2026-12-15: 24 of 61 live exams), so on SQLite these pass either
# way. After touching _annotate_marks_completion run this file on PostgreSQL too: config/settings_test_pg.py.

@pytest.fixture
def exam_group(seed_data):
    """One exam group: A, B and C whole-class, D for one section. A, B and D fully marked, C is one mark short."""
    school, year = seed_data['school_a'], seed_data['academic_year']
    group = ExamGroup.objects.create(
        school=school, academic_year=year, name='SEED_TEST_Group',
        exam_type=ExamType.objects.create(school=school, name='SEED_TEST_Group type'),
        start_date=date(2025, 9, 1), end_date=date(2025, 9, 5),
    )

    def enroll(cls, name, **kwargs):
        student = Student.objects.create(
            school=school, class_obj=cls, roll_number=name, name=f'SEED_TEST_{name}',
            admission_date=kwargs.pop('admitted', None),
        )
        StudentEnrollment.objects.create(
            school=school, student=student, academic_year=year, class_obj=cls, roll_number=name, **kwargs)
        return student

    exams = {}
    for n, letter in enumerate('ABCD'):
        cls = Class.objects.create(school=school, name=f'SEED_TEST_Group {letter}', grade_level=n + 1)
        sections = [SessionClass.objects.create(
            school=school, academic_year=year, class_obj=cls, display_name=cls.name, section=s, grade_level=n + 1,
        ) for s in 'PQ'] if letter == 'D' else [None]
        students = [enroll(cls, f'{letter}{i}', session_class=sections[0]) for i in range(6)]
        extra = [
            enroll(cls, f'{letter}left', session_class=sections[0], is_active=False),
            enroll(cls, f'{letter}late', session_class=sections[0], admitted=date(2025, 10, 1)),
        ]
        if letter == 'D':
            extra.append(enroll(cls, 'Dother', session_class=sections[1]))
        exam = Exam.objects.create(
            school=school, academic_year=year, class_obj=cls, session_class=sections[0], exam_group=group,
            exam_type=group.exam_type, name=f'SEED_TEST_Exam {letter}', start_date=group.start_date, end_date=group.end_date,
        )
        for subject in seed_data['subjects'][:2]:
            exam_subject = ExamSubject.objects.create(
                school=school, exam=exam, subject=subject, total_marks=100, passing_marks=33)
            # Marks of those outside the roster are on file too, and must not count.
            StudentMark.objects.bulk_create([
                StudentMark(school=school, exam_subject=exam_subject, student=s, marks_obtained=50)
                for s in students[:-1] + extra])
            if letter != 'C':
                StudentMark.objects.create(school=school, exam_subject=exam_subject, student=students[-1], is_absent=True)
        exams[letter] = exam
    if connection.vendor == 'postgresql':
        with connection.cursor() as cursor:
            cursor.execute('ANALYZE')  # plans depend on table sizes
    return {'group': group, 'exams': exams}


EXPECTED = {'A': (12, 12, True), 'B': (12, 12, True), 'C': (10, 12, False), 'D': (12, 12, True)}


def _counts(rows, exams):
    by_id = {r['id']: r for r in rows}
    return {k: tuple(by_id[e.id][f] for f in ('marks_entered_count', 'marks_expected_count', 'marks_entry_complete'))
            for k, e in exams.items()}


def test_every_class_of_a_group_is_counted_on_its_own_students(seed_data, exam_group, api):
    res = api.get(f"/api/examinations/exam-groups/{exam_group['group'].id}/", seed_data['tokens']['admin'], seed_data['SID_A'])
    assert res.status_code == 200, res.content
    assert _counts(res.json()['exams'], exam_group['exams']) == EXPECTED


def test_the_exam_list_counts_the_same(seed_data, exam_group, api):
    res = api.get('/api/examinations/exams/?include_marks_status=true&page_size=200',
                  seed_data['tokens']['admin'], seed_data['SID_A'])
    assert _counts(res.json()['results'], exam_group['exams']) == EXPECTED


def test_announce_all_announces_every_complete_class(seed_data, exam_group, api):
    res = api.post(f"/api/examinations/exam-groups/{exam_group['group'].id}/announce-results-all/", {},
                   seed_data['tokens']['admin'], seed_data['SID_A'])
    assert res.status_code == 200, res.content
    assert res.json()['published_count'] == 3
    assert [s['id'] for s in res.json()['skipped']] == [exam_group['exams']['C'].id]


# ── Announce from Marks Entry (docs/MARKS_ENTRY_PARITY_PLAN.md) ──

def _announce(api, seed_data, exam, who='admin'):
    return api.post(f'/api/examinations/exams/{exam.id}/announce-results/', {}, seed_data['tokens'][who], seed_data['SID_A'])


def test_announcing_twice_notifies_once(seed_data, exam_setup, api, monkeypatch):
    sent = []
    monkeypatch.setattr('notifications.triggers.trigger_exam_result_published', lambda exam: sent.append(exam.id))
    for s in exam_setup['students']:
        _mark(exam_setup, s)
    assert _announce(api, seed_data, exam_setup['exam']).status_code == 200
    again = _announce(api, seed_data, exam_setup['exam'])
    assert again.status_code == 200
    assert again.json()['status'] == 'PUBLISHED'
    assert sent == [exam_setup['exam'].id]


def test_only_admins_and_principals_announce(seed_data, exam_setup, api):
    for s in exam_setup['students']:
        _mark(exam_setup, s)
    assert _announce(api, seed_data, exam_setup['exam'], 'teacher').status_code in (403, 404)
    assert _announce(api, seed_data, exam_setup['exam'], 'principal').status_code == 200


def test_saving_some_students_leaves_the_others_alone(seed_data, exam_setup, api):
    first, second, third = exam_setup['students']
    _mark(exam_setup, first, 40)
    _mark(exam_setup, second, 41)
    res = api.post('/api/examinations/marks/bulk_entry/', {
        'exam_subject_id': exam_setup['subject'].id,
        'marks': [{'student_id': second.id, 'marks_obtained': 45, 'is_absent': False, 'remarks': ''}],
    }, seed_data['tokens']['admin'], seed_data['SID_A'])
    assert res.status_code == 200, res.content
    saved = dict(StudentMark.objects.filter(exam_subject=exam_setup['subject']).values_list('student_id', 'marks_obtained'))
    assert saved == {first.id: 40, second.id: 45}

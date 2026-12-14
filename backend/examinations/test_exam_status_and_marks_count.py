"""
Exam status guard and the marks-entered count (docs/EXAMS_MOBILE_PARITY_PLAN.md, Step 1).

- PUBLISHED (results announced) can only be reached through Announce Results and left
  through Unpublish Results, not by editing the status.
- marks_entered_count only counts students in the expected roster, so a student who left
  after the exam no longer pushes "entered" past "expected" or completes an exam early.
"""
from datetime import date

import pytest

from academic_sessions.models import StudentEnrollment
from examinations.models import Exam, ExamSubject, ExamType, StudentMark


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

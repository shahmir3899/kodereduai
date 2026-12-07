"""Subject teachers enter marks for their own subjects and sections only (findings D1). Class_1A is split into A and B;
staff 1 teaches Maths in A only and is nobody's class teacher."""
import pytest

from academics.models import ClassSubject, ClassTeacherAssignment
from examinations.models import Exam, ExamSubject, ExamType, StudentMark

pytestmark = pytest.mark.django_db

BULK = '/api/examinations/marks/bulk_entry/'


@pytest.fixture
def ctx(seed_data, seed_sections, api):
    school, year, master = seed_data['school_a'], seed_data['academic_year'], seed_sections['master']
    maths, urdu = seed_data['subjects']
    teacher = seed_data['staff'][1]
    # Only what this test gives them: no leftover assignments.
    ClassSubject.objects.filter(teacher=teacher).delete()
    ClassTeacherAssignment.objects.filter(teacher=teacher).delete()
    ClassSubject.objects.create(
        school=school, academic_year=year, session_class=seed_sections['section_a'], class_obj=master,
        subject=maths, teacher=teacher,
    )
    exam_type = ExamType.objects.create(school=school, name='Term')

    def exam(section, *subjects):
        made = Exam.objects.create(
            school=school, academic_year=year, exam_type=exam_type, class_obj=master, session_class=section,
            name=f'Term {section or "whole"}',
        )
        return [ExamSubject.objects.create(school=school, exam=made, subject=s, total_marks=100, passing_marks=33) for s in subjects]

    whole_maths, whole_urdu = exam(None, maths, urdu)
    (a_maths,), (b_maths,) = exam(seed_sections['section_a'], maths), exam(seed_sections['section_b'], maths)
    token = api.login(teacher.user.username)

    class Ctx:
        a, b = seed_sections['a_students'], seed_sections['b_students']
        sections = seed_sections

        @staticmethod
        def get(url):
            return api.get(url, token, seed_data['SID_A'])

        @staticmethod
        def save(exam_subject, student, marks=50):
            return api.post(BULK, {'exam_subject_id': exam_subject.id, 'marks': [{'student_id': student.id, 'marks_obtained': marks}]},
                            token, seed_data['SID_A'])

        @staticmethod
        def patch(url, data):
            return api.patch(url, data, token, seed_data['SID_A'])

        @staticmethod
        def mark(exam_subject, student):
            return StudentMark.objects.create(school=school, exam_subject=exam_subject, student=student, marks_obtained=10)

    Ctx.whole_maths, Ctx.whole_urdu, Ctx.a_maths, Ctx.b_maths = whole_maths, whole_urdu, a_maths, b_maths
    Ctx.teacher, Ctx.school, Ctx.year, Ctx.master = teacher, school, year, master
    return Ctx


def roster(ctx, exam_subject):
    return ctx.get(f'/api/examinations/exam-subjects/{exam_subject.id}/marks-roster/')


def test_the_class_is_listed_with_only_the_section_taught(ctx):
    rows = ctx.get('/api/examinations/marks/my-classes/').json()
    assert [(r['id'], r['session_class_ids']) for r in rows] == [(ctx.master.id, [ctx.sections['section_a'].id])]


def test_the_roster_is_the_section_taught_and_holds_no_more_than_marks_entry_needs(ctx):
    for exam_subject in (ctx.a_maths, ctx.whole_maths):
        rows = roster(ctx, exam_subject).json()
        assert {r['id'] for r in rows} == {s.id for s in ctx.a}
        assert set(rows[0]) == {'id', 'name', 'roll_number'}


def test_own_subject_and_section_can_be_saved(ctx):
    for exam_subject in (ctx.a_maths, ctx.whole_maths):
        response = ctx.save(exam_subject, ctx.a[0])
        assert response.status_code == 200 and not response.json()['errors'], response.content
    assert StudentMark.objects.filter(student=ctx.a[0]).count() == 2


def test_another_subject_is_refused(ctx):
    assert ctx.save(ctx.whole_urdu, ctx.a[0]).status_code == 403
    assert roster(ctx, ctx.whole_urdu).status_code == 404


def test_another_sections_exam_is_refused(ctx):
    assert ctx.save(ctx.b_maths, ctx.b[0]).status_code == 403
    assert roster(ctx, ctx.b_maths).status_code == 404
    assert ctx.get(f'/api/examinations/marks/download_template/?exam_subject_id={ctx.b_maths.id}').status_code == 403


def test_another_sections_student_is_refused_in_a_whole_class_exam(ctx):
    response = ctx.save(ctx.whole_maths, ctx.b[0])
    assert [e['student_id'] for e in response.json()['errors']] == [ctx.b[0].id]
    assert not StudentMark.objects.filter(student=ctx.b[0]).exists()


def test_a_saved_mark_of_another_section_cannot_be_changed(ctx):
    theirs = ctx.mark(ctx.whole_maths, ctx.b[0])
    assert ctx.patch(f'/api/examinations/marks/{theirs.id}/', {'marks_obtained': 99}).status_code == 403
    theirs.refresh_from_db()
    assert theirs.marks_obtained == 10


def test_a_teacher_of_the_whole_class_marks_every_section(ctx):
    ClassSubject.objects.filter(teacher=ctx.teacher).update(session_class=None)
    assert {r['id'] for r in roster(ctx, ctx.whole_maths).json()} == {s.id for s in ctx.a + ctx.b}
    assert not ctx.save(ctx.whole_maths, ctx.b[0]).json()['errors']


def test_the_students_list_still_shows_a_subject_teacher_nobody(ctx):
    assert ctx.get(f'/api/students/?class_id={ctx.master.id}').json()['count'] == 0

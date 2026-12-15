"""Exam types marked Exam or Test (docs/EXAM_OR_TEST_PLAN.md)."""
from datetime import date
from importlib import import_module

import pytest
from django.apps import apps

from academic_sessions.promotion_advisor_service import PromotionAdvisorService
from academic_sessions.session_health_service import SessionHealthService
from examinations.exam_off_days import default_auto_off_days
from examinations.models import Exam, ExamGroup, ExamSubject, ExamType, StudentMark


pytestmark = pytest.mark.django_db

TYPES = '/api/examinations/exam-types/'


@pytest.fixture
def world(seed_data, seed_sections, api):
    school, year = seed_data['school_a'], seed_data['academic_year']

    class World:
        exam_type = ExamType.objects.create(school=school, name='SEED_TEST_Final')
        test_type = ExamType.objects.create(school=school, name='SEED_TEST_Monthly', is_test=True)
        student = seed_sections['a_students'][0]
        section = seed_sections['section_a']
        master = seed_sections['master']

        def exam(self, kind, name, end, pct=None, **fields):
            exam = Exam.objects.create(
                school=school, academic_year=year, class_obj=self.master, exam_type=kind, name=f'SEED_TEST_{name}',
                start_date=end, end_date=end, **fields)
            subject = ExamSubject.objects.create(
                school=school, exam=exam, subject=seed_data['subjects'][0], total_marks=100, passing_marks=40)
            if pct is not None:
                StudentMark.objects.create(school=school, exam_subject=subject, student=self.student, marks_obtained=pct)
            return exam

        def call(self, method, url, *data):
            return getattr(api, method)(url, *data, seed_data['tokens']['admin'], seed_data['SID_A'])

        def card(self, *exam_ids):
            ids = f"&exam_ids={','.join(str(i) for i in exam_ids)}" if exam_ids else ''
            res = self.call('get', f'/api/examinations/report-card/?student_id={self.student.id}'
                                   f'&academic_year_id={year.id}{ids}')
            assert res.status_code == 200, res.content
            return (res.json().get('main_exam') or {}).get('name')

        def wizard(self, kind, name):
            return self.call('post', '/api/examinations/exam-groups/wizard-create/', {
                'academic_year': year.id, 'exam_type': kind.id, 'name': name, 'session_class_ids': [self.section.id]})

        year_id, school_id = year.id, school.id
    return World()


# ── The exam type ─────────────────────────────────────────────

def test_a_type_is_an_exam_or_a_test_never_a_final_test(world):
    res = world.call('post', TYPES, {'name': 'SEED_TEST_Unit', 'weight': 10, 'is_test': True})
    assert res.status_code == 201 and res.json()['is_test'] is True
    url = f"{TYPES}{res.json()['id']}/"
    assert world.call('patch', url, {'is_final': True}).status_code == 400
    assert world.call('patch', url, {'is_final': True, 'is_test': False}).status_code == 200


@pytest.mark.parametrize('name,fields,expected', [
    ('SEED TEST', {}, True), ('Weekly Quiz', {}, True), ('Half Year', {}, False),
    ('Monthly Final', {'is_final': True}, False), ('Monthly', {'is_test': False}, False),
])
def test_an_older_app_that_does_not_send_the_choice_goes_by_the_name(world, name, fields, expected):
    res = world.call('post', TYPES, {'name': name, 'weight': 10, **fields})
    assert res.status_code == 201, res.content
    assert res.json()['is_test'] is expected


def test_the_migration_marks_types_by_name(seed_data):
    school = seed_data['school_a']
    names = ['Monthly Tests', 'Test', 'Formative Assessment', 'Term Exam', 'Latest Exam', 'Final Term']
    ids = [ExamType.objects.create(school=school, name=n).id for n in names]
    final = ExamType.objects.create(school=school, name='Final Test', is_final=True)
    import_module('examinations.migrations.0049_exam_type_is_test').mark_tests(apps, None)
    marked = set(ExamType.objects.filter(id__in=[*ids, final.id], is_test=True).values_list('name', flat=True))
    assert marked == {'Monthly Tests', 'Test', 'Formative Assessment'}


def test_off_days_follow_the_choice_not_the_name(world):
    assert default_auto_off_days(world.exam_type) is True
    assert default_auto_off_days(world.test_type) is False
    assert default_auto_off_days(ExamType(name='Monthly', is_test=False)) is True


# ── Lists ─────────────────────────────────────────────────────

def test_kind_filters_exams_and_groups(world):
    for kind in (world.exam_type, world.test_type):
        group = ExamGroup.objects.create(school_id=world.school_id, academic_year_id=world.year_id,
                                         exam_type=kind, name=f'{kind.name} group')
        world.exam(kind, f'{kind.name} single', date(2025, 9, 1))
        world.exam(kind, f'{kind.name} grouped', date(2025, 9, 1), exam_group=group)

    def kinds(path):
        rows = world.call('get', f'/api/examinations/{path}page_size=9999').json()['results']
        return sorted({r['is_test'] for r in rows}), len(rows)

    for path, each in (('exams/?', 2), ('exam-groups/?', 1)):
        assert kinds(path) == ([False, True], each * 2)
        assert kinds(f'{path}kind=exam&') == ([False], each)
        assert kinds(f'{path}kind=test&') == ([True], each)


# ── Automatic choices ─────────────────────────────────────────

def test_report_card_never_picks_a_test_by_itself(world):
    quiz = world.exam(world.test_type, 'Quiz', date(2025, 12, 1), 90)
    assert world.card() is None
    final = world.exam(world.exam_type, 'Final', date(2025, 10, 1), 50)
    assert world.card() == final.name
    # Added by hand: a newer test does not take the exam's place, and a test alone is the main one.
    assert world.card(quiz.id, final.id) == final.name
    assert world.card(quiz.id) == quiz.name


def test_promotion_advice_skips_tests_when_there_is_an_exam(world):
    def average():
        rows = PromotionAdvisorService(world.school_id, world.year_id).get_recommendations(world.master.id)
        return next(r for r in rows if r['student_id'] == world.student.id)['average_score']

    world.exam(world.test_type, 'Quiz', date(2025, 12, 1), 90)
    assert average() == 90
    world.exam(world.exam_type, 'Final', date(2025, 10, 1), 50)
    assert average() == 50


def test_session_health_uses_the_exam(world, seed_data):
    def score():
        return SessionHealthService(world.school_id, world.year_id)._exam_performance_metrics(seed_data['academic_year'])['average_score']

    world.exam(world.exam_type, 'Final', date(2025, 10, 1), 50)
    before = score()
    world.exam(world.test_type, 'Quiz', date(2025, 12, 1), 90)
    assert score() == before


# ── Creating several at once ──────────────────────────────────

def test_a_test_repeats_in_a_term_but_an_exam_does_not(world):
    assert world.wizard(world.test_type, 'Monthly March').status_code == 201
    assert world.wizard(world.test_type, 'Monthly April').status_code == 201
    assert world.wizard(world.test_type, 'monthly april').status_code == 409
    assert world.wizard(world.exam_type, 'Final A').status_code == 201
    assert world.wizard(world.exam_type, 'Final B').status_code == 409


def test_a_one_class_test_also_repeats_under_another_name(world, seed_data):
    from academics.models import ClassSubject
    subject = seed_data['subjects'][0]
    ClassSubject.objects.get_or_create(
        school_id=world.school_id, academic_year_id=world.year_id, class_obj=world.master, subject=subject)

    def create(kind, name):
        return world.call('post', '/api/examinations/exams/bulk-test-apply/', {
            'academic_year': world.year_id, 'exam_type': kind.id, 'class_obj': world.master.id,
            'tests': [{'subject_id': subject.id, 'name': name, 'exam_date': '2025-09-01', 'total_marks': 20}],
        }).status_code

    assert [create(world.test_type, n) for n in ('March', 'April', 'april')] == [201, 201, 409]
    assert [create(world.exam_type, n) for n in ('Final A', 'Final B')] == [201, 409]

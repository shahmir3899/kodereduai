"""A term, academic year or exam type that still holds records cannot be deleted, by any path.

On 2026-12-01 a school's terms were deleted and added again to rearrange them, and its published
1st Term exams and marks went with them.
"""
from datetime import date

import pytest
from django.db.models import RestrictedError

from academic_sessions.models import AcademicYear, StudentEnrollment, Term
from core.models import AdminActionLog
from examinations.models import Exam, ExamGroup, ExamType, StudentTermAssessment

pytestmark = pytest.mark.django_db

TERMS, YEARS = '/api/sessions/terms/', '/api/sessions/academic-years/'
TYPES, GROUPS = '/api/examinations/exam-types/', '/api/examinations/exam-groups/'


@pytest.fixture
def ctx(seed_data):
    """A year of its own, so that only the records made here hold it."""
    school = seed_data['school_a']
    year = AcademicYear.objects.create(
        school=school, name='RESTRICT year', start_date=date(2030, 4, 1), end_date=date(2031, 3, 31))
    term = Term.objects.create(
        school=school, academic_year=year, name='First', order=1, start_date=date(2030, 4, 1), end_date=date(2030, 8, 31))
    exam_type = ExamType.objects.create(school=school, name='RESTRICT type')
    return {**seed_data, 'school': school, 'year': year, 'term': term, 'type': exam_type}


@pytest.fixture
def exams(ctx):
    links = dict(school=ctx['school'], academic_year=ctx['year'], term=ctx['term'], exam_type=ctx['type'])
    group = ExamGroup.objects.create(name='Group', **links)
    return [Exam.objects.create(name=f'E{i}', class_obj=ctx['classes'][i], exam_group=group, **links) for i in range(2)]


def delete(api, ctx, url, pk):
    return api.delete(f'{url}{pk}/', ctx['tokens']['admin'], ctx['SID_A'])


@pytest.mark.parametrize('url,key,message', [
    (TERMS, 'term', "First has 2 exams, so it can't be deleted. Change its name or dates instead."),
    (YEARS, 'year', "RESTRICT year has 2 exams, so it can't be deleted. Change its name or dates instead."),
    (TYPES, 'type', "RESTRICT type has 2 exams, so it can't be deleted. Rename it instead."),
])
def test_refused_while_it_has_exams(api, ctx, exams, url, key, message):
    response = delete(api, ctx, url, ctx[key].id)
    assert (response.status_code, response.json()['detail']) == (409, message)
    assert Exam.objects.filter(id__in=[e.id for e in exams]).count() == 2
    assert not AdminActionLog.objects.filter(action='hard_delete', target_type=type(ctx[key]).__name__).exists()


@pytest.mark.parametrize('key', ['term', 'year', 'type'])
def test_a_script_cannot_do_it_either(ctx, exams, key):
    with pytest.raises(RestrictedError):
        ctx[key].delete()
    with pytest.raises(RestrictedError):
        type(ctx[key]).objects.filter(pk=ctx[key].pk).delete()


def test_an_assessment_holds_a_term(api, ctx):
    StudentTermAssessment.objects.create(
        school=ctx['school'], student=ctx['students'][0], academic_year=ctx['year'], term=ctx['term'], month=4)
    response = delete(api, ctx, TERMS, ctx['term'].id)
    assert response.status_code == 409 and '1 student assessment,' in response.json()['detail']


def test_enrolled_students_hold_a_year(api, ctx):
    StudentEnrollment.objects.create(
        school=ctx['school'], student=ctx['students'][0], academic_year=ctx['year'], class_obj=ctx['classes'][0],
        roll_number='1')
    response = delete(api, ctx, YEARS, ctx['year'].id)
    assert response.status_code == 409 and 'has 1 student,' in response.json()['detail']


def test_empty_ones_can_go_and_are_logged(api, ctx):
    for url, key in ((TERMS, 'term'), (TYPES, 'type'), (YEARS, 'year')):
        assert delete(api, ctx, url, ctx[key].id).status_code == 204
        log = AdminActionLog.objects.get(
            action='hard_delete', target_type=type(ctx[key]).__name__, target_id=str(ctx[key].id))
        assert log.actor == ctx['users']['admin']


def test_rearranging_keeps_the_exams(api, ctx, exams):
    response = api.patch(f"{TERMS}{ctx['term'].id}/", {'name': 'Renamed', 'end_date': '2030-09-30'},
                         ctx['tokens']['admin'], ctx['SID_A'])
    assert response.status_code == 200
    assert Exam.objects.filter(term=ctx['term']).count() == 2


def test_deleting_an_exam_group_is_logged(api, ctx, exams):
    group = exams[0].exam_group
    assert delete(api, ctx, GROUPS, group.id).status_code == 204
    assert AdminActionLog.objects.filter(target_type='ExamGroup', target_id=str(group.id)).exists()


def test_a_whole_school_can_still_be_deleted(ctx, exams):
    """RESTRICT, unlike PROTECT, steps aside when the school takes the exams with it."""
    from django.db.models.deletion import Collector
    Collector(using='default').collect([ctx['school']])

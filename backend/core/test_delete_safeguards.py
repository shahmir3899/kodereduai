"""Deletes that used to take real history with them are refused instead (docs/DELETE_SAFEGUARDS_PLAN.md).

Follows test_restricted_delete.py: a class section with exams, an exam with marks, an account with money, and the
setup records under discounts, fees, transport and inventory.
"""
from datetime import date, time
from decimal import Decimal

import pytest
from django.db.models import RestrictedError
from django.db.models.deletion import Collector

from academic_sessions.models import AcademicYear, SessionClass, StudentEnrollment
from core.models import AdminActionLog
from examinations.models import Exam, ExamGroup, ExamSubject, ExamType, StudentMark
from finance.models import (
    Account, Discount, FeePayment, MonthlyFeeCategory, StudentDiscount, StudentFeeEnrollment, Transfer,
)
from inventory.models import InventoryCategory, InventoryItem, StockTransaction
from transport.models import TransportAssignment, TransportRoute, TransportStop

pytestmark = pytest.mark.django_db

EXAMS, GROUPS = '/api/examinations/exams/', '/api/examinations/exam-groups/'
SECTIONS, ACCOUNTS = '/api/sessions/session-classes/', '/api/finance/accounts/'


@pytest.fixture
def ctx(seed_data):
    """A year of its own, so that only the records made here hold it."""
    school = seed_data['school_a']
    year = AcademicYear.objects.create(
        school=school, name='SAFE year', start_date=date(2031, 4, 1), end_date=date(2032, 3, 31))
    section = SessionClass.objects.create(school=school, academic_year=year, display_name='Class 5', section='A')
    group = ExamGroup.objects.create(
        school=school, academic_year=year, exam_type=ExamType.objects.create(school=school, name='SAFE type'),
        name='Mid Term')
    exams = [Exam.objects.create(
        school=school, academic_year=year, exam_type=group.exam_type, exam_group=group,
        class_obj=seed_data['classes'][i], session_class=section if i == 0 else None, name='Math Test',
    ) for i in range(2)]
    subjects = [ExamSubject.objects.create(school=school, exam=exam, subject=seed_data['subjects'][0]) for exam in exams]
    return {**seed_data, 'school': school, 'year': year, 'section': section, 'group': group, 'exams': exams,
            'exam_subjects': subjects}


def call(api, ctx, method, url, data=None, who='admin'):
    args = (url, data) if method == 'post' else (url,)
    return getattr(api, method)(*args, ctx['tokens'][who], ctx['SID_A'])


def mark(ctx, i, **values):
    return StudentMark.objects.create(
        school=ctx['school'], exam_subject=ctx['exam_subjects'][i], student=ctx['students'][0],
        **(values or {'marks_obtained': Decimal('40')}))


# ── Class sections ──────────────────────────────────────────────────────────────

def test_a_section_with_exams_is_refused(api, ctx):
    response = call(api, ctx, 'delete', f"{SECTIONS}{ctx['section'].id}/")
    assert (response.status_code, response.json()['detail']) == (
        409, "Class 5 - A has 1 exam, so it can't be deleted. Mark it inactive instead.")
    assert Exam.objects.filter(id=ctx['exams'][0].id).exists()


def test_a_section_with_students_is_refused(api, ctx):
    Exam.objects.filter(session_class=ctx['section']).update(session_class=None)
    StudentEnrollment.objects.create(
        school=ctx['school'], student=ctx['students'][0], academic_year=ctx['year'], class_obj=ctx['classes'][0],
        session_class=ctx['section'], roll_number='1')
    response = call(api, ctx, 'delete', f"{SECTIONS}{ctx['section'].id}/")
    assert (response.status_code, response.json()['detail']) == (
        409, "Class 5 - A has 1 student, so it can't be deleted. Mark it inactive instead.")


def test_an_empty_section_can_go(api, ctx):
    Exam.objects.filter(session_class=ctx['section']).update(session_class=None)
    assert call(api, ctx, 'delete', f"{SECTIONS}{ctx['section'].id}/").status_code == 204


def test_a_script_cannot_delete_a_section_with_exams(ctx):
    with pytest.raises(RestrictedError):
        ctx['section'].delete()


# ── Exams with marks ────────────────────────────────────────────────────────────

def test_an_exam_without_marks_can_go(api, ctx):
    assert call(api, ctx, 'delete', f"{EXAMS}{ctx['exams'][1].id}/").status_code == 204


@pytest.mark.parametrize('values', [{'marks_obtained': Decimal('40')}, {'is_absent': True}])
def test_an_exam_with_marks_is_refused(api, ctx, values):
    mark(ctx, 1, **values)
    response = call(api, ctx, 'delete', f"{EXAMS}{ctx['exams'][1].id}/")
    assert (response.status_code, response.json()['detail']) == (
        409, "Math Test has marks for 1 student, so it can't be deleted. Clear its marks first.")
    assert StudentMark.objects.filter(exam_subject__exam=ctx['exams'][1]).count() == 1


def test_an_empty_mark_row_does_not_hold_an_exam(api, ctx):
    mark(ctx, 1, marks_obtained=None)
    assert call(api, ctx, 'delete', f"{EXAMS}{ctx['exams'][1].id}/").status_code == 204


def test_bulk_delete_is_all_or_nothing(api, ctx):
    mark(ctx, 1)
    response = call(api, ctx, 'post', f'{EXAMS}bulk_delete/', {'ids': [e.id for e in ctx['exams']]})
    assert response.status_code == 409
    assert response.json()['detail'].startswith('1 of the chosen exams has marks, so nothing was deleted.')
    assert Exam.objects.filter(id__in=[e.id for e in ctx['exams']]).count() == 2


@pytest.mark.parametrize('bulk', [False, True])
def test_an_exam_group_with_marks_is_refused(api, ctx, bulk):
    mark(ctx, 0)
    response = (call(api, ctx, 'post', f'{GROUPS}bulk_delete/', {'ids': [ctx['group'].id]}) if bulk
                else call(api, ctx, 'delete', f"{GROUPS}{ctx['group'].id}/"))
    assert response.status_code == 409
    assert ExamGroup.objects.filter(id=ctx['group'].id).exists()
    assert Exam.objects.filter(exam_group=ctx['group']).count() == 2


# ── Clear all marks ─────────────────────────────────────────────────────────────

def test_clear_marks_needs_the_exact_name(api, ctx):
    mark(ctx, 1)
    response = call(api, ctx, 'post', f"{EXAMS}{ctx['exams'][1].id}/clear_marks/", {'confirm_name': 'Math'})
    assert response.status_code == 400
    assert StudentMark.objects.filter(exam_subject__exam=ctx['exams'][1]).count() == 1


@pytest.mark.parametrize('who', ['teacher', 'manager'])
def test_clear_marks_is_for_admin_and_principal_only(api, ctx, who):
    mark(ctx, 1)
    response = call(api, ctx, 'post', f"{EXAMS}{ctx['exams'][1].id}/clear_marks/", {'confirm_name': 'Math Test'}, who)
    assert response.status_code == 403
    assert StudentMark.objects.filter(exam_subject__exam=ctx['exams'][1]).count() == 1


@pytest.mark.parametrize('who', ['admin', 'principal'])
def test_clearing_marks_is_logged_and_then_the_exam_can_go(api, ctx, who):
    mark(ctx, 1)
    exam_id = ctx['exams'][1].id
    response = call(api, ctx, 'post', f'{EXAMS}{exam_id}/clear_marks/', {'confirm_name': 'Math Test'}, who)
    assert response.json() == {'marks_removed': 1}
    log = AdminActionLog.objects.get(action='clear_marks', target_type='Exam', target_id=str(exam_id))
    assert (log.actor, log.metadata['marks_removed']) == (ctx['users'][who], 1)
    assert call(api, ctx, 'delete', f'{EXAMS}{exam_id}/').status_code == 204


# ── Accounts ────────────────────────────────────────────────────────────────────

@pytest.fixture
def accounts(ctx):
    return [Account.objects.create(school=ctx['school'], name=name, account_type='CASH') for name in ('Till', 'Bank')]


def test_an_account_with_payments_is_refused(api, ctx, accounts):
    FeePayment.objects.create(school=ctx['school'], student=ctx['students'][0], month=4, year=2031,
                              amount_due=Decimal('100'), amount_paid=Decimal('100'), payment_date=date(2031, 4, 2),
                              account=accounts[0])
    response = call(api, ctx, 'delete', f'{ACCOUNTS}{accounts[0].id}/')
    assert (response.status_code, response.json()['detail']) == (
        409, "Till has 1 fee payment, so it can't be deleted. Mark it inactive instead.")


def test_an_account_with_transfers_is_refused(api, ctx, accounts):
    Transfer.objects.create(school=ctx['school'], from_account=accounts[0], to_account=accounts[1],
                            amount=Decimal('10'), date=date(2031, 4, 2), recorded_by=ctx['users']['admin'])
    response = call(api, ctx, 'delete', f'{ACCOUNTS}{accounts[1].id}/')
    assert (response.status_code, response.json()['detail']) == (
        409, "Bank has 1 transfer, so it can't be deleted. Mark it inactive instead.")


def test_an_unused_account_can_go(api, ctx, accounts):
    assert call(api, ctx, 'delete', f'{ACCOUNTS}{accounts[0].id}/').status_code == 204


# ── Discounts, fee categories, transport, inventory (any path) ───────────────────

def discount(ctx):
    rule = Discount.objects.create(school=ctx['school'], name='Sibling', discount_type='PERCENTAGE', value=10)
    StudentDiscount.objects.create(school=ctx['school'], academic_year=ctx['year'], student=ctx['students'][0],
                                   discount=rule)
    return rule


def fee_category(ctx):
    category = MonthlyFeeCategory.objects.create(school=ctx['school'], name='Lab')
    StudentFeeEnrollment.objects.create(school=ctx['school'], student=ctx['students'][0], monthly_category=category,
                                        start_date=date(2031, 4, 1))
    return category


def route(ctx):
    road = TransportRoute.objects.create(school=ctx['school'], name='North', start_location='A', end_location='B',
                                         estimated_duration_minutes=30)
    stop = TransportStop.objects.create(route=road, name='Gate', stop_order=1, pickup_time=time(7), drop_time=time(14))
    TransportAssignment.objects.create(school=ctx['school'], academic_year=ctx['year'], student=ctx['students'][0],
                                       route=road, stop=stop)
    return road


def inventory_category(ctx):
    category = InventoryCategory.objects.create(school=ctx['school'], name='Stationery')
    item = InventoryItem.objects.create(school=ctx['school'], category=category, name='Chalk')
    StockTransaction.objects.create(school=ctx['school'], item=item, transaction_type='PURCHASE', quantity=5,
                                    date=date(2031, 4, 2))
    return category


@pytest.mark.parametrize('make', [discount, fee_category, route, inventory_category, lambda ctx: ctx['year']])
def test_setup_with_history_cannot_be_deleted_by_any_path(ctx, make):
    record = make(ctx)  # the year is held by its section, which holds an exam
    with pytest.raises(RestrictedError):
        record.delete()


def test_a_whole_school_can_still_be_deleted(ctx, accounts):
    """RESTRICT, unlike PROTECT, steps aside when the school takes the held records with it."""
    mark(ctx, 0)
    discount(ctx)
    fee_category(ctx)
    route(ctx)
    inventory_category(ctx)
    Transfer.objects.create(school=ctx['school'], from_account=accounts[0], to_account=accounts[1],
                            amount=Decimal('10'), date=date(2031, 4, 2), recorded_by=ctx['users']['admin'])
    Collector(using='default').collect([ctx['school']])

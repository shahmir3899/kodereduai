"""Kuickpay bills for fee rows made outside one bulk run, and the page-driven batched paths.

Production runs no background worker, so nothing repairs a missing bill later: every path that
creates a monthly fee row must issue the bill itself, and bulk work runs as short page-driven batches.
"""
from datetime import date
from decimal import Decimal as D

import pytest

from admissions.models import AdmissionEnquiry
from finance.kuickpay import bills
from finance.models import (
    Account, FeePayment, FeeStructure, KuickpayBill, KuickpayBiller, KuickpaySchoolMapping, MonthlyFeeCategory,
)

pytestmark = [pytest.mark.kuickpay, pytest.mark.django_db]

SINGLE = '/api/finance/fee-payments/generate_single/'
GENERATE = '/api/finance/fee-payments/generate_monthly/'
ISSUE = '/api/finance/fee-payments/issue_kuickpay_bills/'


@pytest.fixture
def ctx(seed_data):
    school = seed_data['school_a']
    school.contact_email, school.contact_phone = 'office@alpha.pk', '03001234567'
    school.save(update_fields=['contact_email', 'contact_phone'])
    students = [s for s in seed_data['students'] if s.school_id == school.id]
    tuition = MonthlyFeeCategory.objects.create(school=school, name='Tuition K')
    for st in students:
        FeeStructure.objects.create(
            school=school, student=st, fee_type='MONTHLY', monthly_category=tuition,
            monthly_amount=D('2150'), effective_from=date(2024, 1, 1),
        )
    biller = KuickpayBiller.objects.create(name='Live', prefix='33690', mode='PROD', consumer_number_length=12, is_enabled=True)
    bank = Account.objects.create(school=school, name='HBL', account_type='BANK')
    mapping = KuickpaySchoolMapping.objects.create(school=school, biller=biller, settlement_account=bank, is_enabled=True)
    return {**seed_data, 'school': school, 'students': students, 'tuition': tuition, 'mapping': mapping}


def _single(api, ctx, student, month=12):
    return api.post(SINGLE, {
        'student': student.id, 'fee_type': 'MONTHLY', 'month': month, 'year': 2026,
        'monthly_category': ctx['tuition'].id,
    }, ctx['tokens']['admin'], ctx['school'].id)


def _bill(student, month=12):
    return KuickpayBill.objects.filter(student_ref=student.id, year=2026, month=month, status__in=bills.OPEN).first()


def _run_batches(api, ctx, url, body, size=2):
    """Drive the batched endpoint like the page does; returns every response body."""
    pages, offset = [], 0
    while offset is not None:
        resp = api.post(url, {**body, 'batch_offset': offset, 'batch_size': size}, ctx['tokens']['admin'], ctx['school'].id)
        assert resp.status_code == 200, resp.content
        pages.append(resp.json())
        offset = pages[-1]['next_offset']
    return pages


class TestSingleFeeRecord:
    def test_creates_the_bill(self, api, ctx, django_capture_on_commit_callbacks):
        student = ctx['students'][0]
        with django_capture_on_commit_callbacks(execute=True):
            resp = _single(api, ctx, student)
        assert resp.status_code == 201, resp.content
        bill = _bill(student)
        assert bill and bill.consumer_number.startswith('33690') and len(bill.consumer_number) == 12

    def test_pressing_it_again_repairs_a_student_without_a_bill(self, api, ctx, django_capture_on_commit_callbacks):
        student = ctx['students'][0]
        _single(api, ctx, student)              # callbacks not run: like the old code, no bill
        assert _bill(student) is None
        with django_capture_on_commit_callbacks(execute=True):
            resp = _single(api, ctx, student)
        assert resp.json()['skipped'] is True
        assert _bill(student) is not None

    def test_no_bill_when_kuickpay_is_off(self, api, ctx, django_capture_on_commit_callbacks):
        KuickpaySchoolMapping.objects.filter(pk=ctx['mapping'].pk).update(is_enabled=False)
        with django_capture_on_commit_callbacks(execute=True):
            assert _single(api, ctx, ctx['students'][0]).status_code == 201
        assert not KuickpayBill.objects.exists()

    def test_a_kuickpay_failure_never_fails_the_fee_record(self, api, ctx, django_capture_on_commit_callbacks, monkeypatch):
        def boom(*a, **k):
            raise RuntimeError('kuickpay down')
        monkeypatch.setattr(bills, 'activate_bill_for_cycle', boom)
        student = ctx['students'][0]
        with django_capture_on_commit_callbacks(execute=True):
            resp = _single(api, ctx, student)
        assert resp.status_code == 201
        assert FeePayment.objects.filter(student=student, month=12, year=2026).exists()


class TestBatchedGeneration:
    def test_batches_cover_every_student_once(self, api, ctx):
        pages = _run_batches(api, ctx, GENERATE, {'month': 12, 'year': 2026, 'monthly_category_ids': [ctx['tuition'].id]})
        total = pages[0]['total']
        assert total == len(ctx['students'])
        assert [p['done'] for p in pages][-1] == total
        assert sum(p['result'].get('created', 0) for p in pages) == total
        assert FeePayment.objects.filter(school=ctx['school'], monthly_category=ctx['tuition'], month=12).count() == total
        # Bulk generation no longer issues bills itself: the page does it next, with a progress bar.
        assert not KuickpayBill.objects.exists()

    def test_closed_period_is_refused(self, api, ctx):
        from finance.models import MonthlyClosing
        MonthlyClosing.objects.create(school=ctx['school'], year=2026, month=12, closed_by=ctx['users']['admin'])
        resp = api.post(GENERATE, {'month': 12, 'year': 2026, 'monthly_category_ids': [ctx['tuition'].id], 'batch_offset': 0},
                        ctx['tokens']['admin'], ctx['school'].id)
        assert resp.status_code == 400


class TestIssueBills:
    def _generate(self, api, ctx):
        _run_batches(api, ctx, GENERATE, {'month': 12, 'year': 2026, 'monthly_category_ids': [ctx['tuition'].id]}, size=50)

    def test_issues_in_batches_and_is_safe_to_repeat(self, api, ctx):
        self._generate(api, ctx)
        pages = _run_batches(api, ctx, ISSUE, {'month': 12, 'year': 2026})
        total = len(ctx['students'])
        assert pages[0]['enabled'] and pages[0]['total'] == total
        assert sum(p['counts'].get(bills.CREATED, 0) for p in pages) == total
        assert KuickpayBill.objects.filter(school=ctx['school'], year=2026, month=12).count() == total

        again = _run_batches(api, ctx, ISSUE, {'month': 12, 'year': 2026})
        assert sum(p['counts'].get(bills.UNCHANGED, 0) for p in again) == total

    def test_only_students_with_that_months_rows_count(self, api, ctx):
        _single(api, ctx, ctx['students'][0])
        pages = _run_batches(api, ctx, ISSUE, {'month': 12, 'year': 2026})
        assert pages[0]['total'] == 1

    def test_an_offset_past_the_end_never_reports_done_above_total(self, api, ctx):
        self._generate(api, ctx)
        total = len(ctx['students'])
        for url in (ISSUE, GENERATE):
            resp = api.post(url, {'month': 12, 'year': 2026, 'monthly_category_ids': [ctx['tuition'].id], 'batch_offset': 999},
                            ctx['tokens']['admin'], ctx['school'].id)
            body = resp.json()
            assert (body['done'], body['total'], body['next_offset']) == (total, total, None), url
        assert not KuickpayBill.objects.exists()

    def test_school_without_kuickpay_returns_at_once(self, api, ctx):
        KuickpaySchoolMapping.objects.filter(pk=ctx['mapping'].pk).update(is_enabled=False)
        resp = api.post(ISSUE, {'month': 12, 'year': 2026, 'batch_offset': 0}, ctx['tokens']['admin'], ctx['school'].id)
        assert resp.json() == {'enabled': False, 'total': 0, 'done': 0, 'next_offset': None, 'counts': {}}

    def test_teacher_cannot_issue_or_generate(self, api, ctx):
        body = {'month': 12, 'year': 2026, 'batch_offset': 0}
        assert api.post(ISSUE, body, ctx['tokens']['teacher'], ctx['school'].id).status_code == 403
        assert api.post(GENERATE, body, ctx['tokens']['teacher'], ctx['school'].id).status_code == 403


class TestOtherPaths:
    def test_admissions_conversion_issues_the_bill(self, api, ctx, django_capture_on_commit_callbacks):
        klass = ctx['classes'][0]
        FeeStructure.objects.create(
            school=ctx['school'], class_obj=klass, fee_type='MONTHLY', monthly_category=ctx['tuition'],
            monthly_amount=D('2150'), effective_from=date(2024, 1, 1),
        )
        enquiry = AdmissionEnquiry.objects.create(
            school=ctx['school'], name='New Child', father_name='Father', mobile='03001112223', status='CONFIRMED',
        )
        with django_capture_on_commit_callbacks(execute=True):
            resp = api.post('/api/admissions/enquiries/batch-convert/', {
                'enquiry_ids': [enquiry.id], 'academic_year_id': ctx['academic_year'].id, 'class_id': klass.id,
                'generate_fees': True, 'fee_types': ['MONTHLY'],
            }, ctx['tokens']['admin'], ctx['school'].id)
        assert resp.status_code in (200, 201), resp.content
        body = resp.json()
        assert body['fees_generated_count'] == 1, body
        student_id = body['converted'][0]['student_id']
        assert KuickpayBill.objects.filter(student_ref=student_id, status__in=bills.OPEN).exists()


PREVIEW = '/api/finance/fee-payments/preview_generation/'
VOUCHERS = '/api/finance/fee-payments/vouchers/'
VOUCHER_NUMBERS = '/api/finance/fee-payments/voucher_numbers/'


class TestMissingNumbers:
    """Records that exist without a Kuickpay number (a run stopped before step 2)."""

    @pytest.fixture
    def records(self, api, ctx):
        _run_batches(api, ctx, GENERATE, {'month': 12, 'year': 2026, 'monthly_category_ids': [ctx['tuition'].id]}, size=50)
        return len(ctx['students'])

    def _preview(self, api, ctx):
        return api.get(f"{PREVIEW}?fee_type=MONTHLY&month=12&year=2026&monthly_categories={ctx['tuition'].id}",
                       ctx['tokens']['admin'], ctx['school'].id).json()

    def test_generation_preview_counts_records_without_a_number(self, api, ctx, records):
        assert self._preview(api, ctx)['missing_kuickpay_numbers'] == records
        _run_batches(api, ctx, ISSUE, {'month': 12, 'year': 2026})
        assert self._preview(api, ctx)['missing_kuickpay_numbers'] == 0

    def test_generation_preview_counts_nothing_without_kuickpay(self, api, ctx, records):
        KuickpaySchoolMapping.objects.filter(pk=ctx['mapping'].pk).update(is_enabled=False)
        assert self._preview(api, ctx)['missing_kuickpay_numbers'] == 0

    def test_voucher_preview_reports_missing_and_paused(self, api, ctx, records):
        body = api.get(f'{VOUCHERS}?month=12&year=2026&format=json', ctx['tokens']['admin'], ctx['school'].id).json()
        assert body['kuickpay'] == {'enabled': True, 'missing_numbers': records, 'not_payable': []}
        # The preview only reads: nothing was issued.
        assert not KuickpayBill.objects.exists()

    def test_voucher_numbers_issues_until_none_remain_and_is_safe_to_repeat(self, api, ctx, records):
        issued, remaining = 0, None
        while remaining != 0:
            body = api.post(f'{VOUCHER_NUMBERS}?month=12&year=2026', {}, ctx['tokens']['admin'], ctx['school'].id).json()
            issued += body['issued']
            remaining = body['remaining']
        assert issued == records
        again = api.post(f'{VOUCHER_NUMBERS}?month=12&year=2026', {}, ctx['tokens']['admin'], ctx['school'].id).json()
        assert (again['issued'], again['remaining']) == (0, 0)

    def test_teacher_may_issue_numbers_for_vouchers(self, api, ctx, records):
        resp = api.post(f'{VOUCHER_NUMBERS}?month=12&year=2026', {}, ctx['tokens']['teacher'], ctx['school'].id)
        assert resp.status_code == 200

    def test_voucher_numbers_accepts_the_null_body_the_web_and_phone_send(self, api, ctx, records):
        # axios post(url, null) sends the JSON text "null"; it used to be a 500 for every school admin.
        resp = api.post(f'{VOUCHER_NUMBERS}?month=12&year=2026', None, ctx['tokens']['admin'], ctx['school'].id)
        assert resp.status_code == 200, resp.content
        assert resp.json()['issued'] > 0

    def test_pdf_issues_a_few_missing_numbers_itself(self, api, ctx, records):
        resp = api.get(f'{VOUCHERS}?month=12&year=2026', ctx['tokens']['admin'], ctx['school'].id)
        assert resp.status_code == 200 and resp['X-Kuickpay-Missing'] == '0'
        assert KuickpayBill.objects.filter(school=ctx['school'], year=2026, month=12).count() == records

    def test_pdf_with_too_many_missing_still_prints_and_says_so(self, api, ctx, records, monkeypatch):
        from finance import views
        monkeypatch.setattr(views, 'VOUCHER_INLINE_ISSUE_MAX', 0)
        resp = api.get(f'{VOUCHERS}?month=12&year=2026', ctx['tokens']['admin'], ctx['school'].id)
        assert resp.status_code == 200 and resp['X-Kuickpay-Missing'] == str(records)
        assert not KuickpayBill.objects.exists()

    def test_slip_without_a_number_is_flagged_for_the_note(self, ctx, records):
        from finance import vouchers
        built = vouchers.build_vouchers(ctx['school'], [s.id for s in ctx['students']], 2026, 12)
        assert built and all(v['kuickpay_on'] and v['kuickpay_number'] == '' for v in built)
        # The PDF draws "Kuickpay number not available yet. Ask the school office." for these.
        assert vouchers.render_vouchers_pdf(ctx['school'], built)[:4] == b'%PDF'


class TestLatestMonthOnly:
    """Only the latest month is payable: a request for an older month issues the latest month's bill."""

    def _generate(self, api, ctx, month):
        _run_batches(api, ctx, GENERATE, {'month': month, 'year': 2026, 'monthly_category_ids': [ctx['tuition'].id]}, size=50)

    def test_asking_for_an_older_month_issues_the_latest_and_expires_the_old(self, api, ctx):
        self._generate(api, ctx, 11)
        _run_batches(api, ctx, ISSUE, {'month': 11, 'year': 2026})
        student = ctx['students'][0]
        november = _bill(student, month=11)
        assert november is not None

        self._generate(api, ctx, 12)
        _run_batches(api, ctx, ISSUE, {'month': 11, 'year': 2026})   # an older-month request
        november.refresh_from_db()
        assert november.status == 'SUPERSEDED'
        assert _bill(student, month=12) is not None
        assert not KuickpayBill.objects.filter(month=11, status__in=bills.OPEN).exists()

    def test_missing_counts_only_the_latest_month(self, api, ctx):
        self._generate(api, ctx, 11)
        self._generate(api, ctx, 12)
        preview = lambda m: api.get(
            f"{PREVIEW}?fee_type=MONTHLY&month={m}&year=2026&monthly_categories={ctx['tuition'].id}",
            ctx['tokens']['admin'], ctx['school'].id).json()['missing_kuickpay_numbers']
        assert preview(11) == 0
        assert preview(12) == len(ctx['students'])

    def test_voucher_numbers_for_an_older_month_issue_nothing(self, api, ctx):
        self._generate(api, ctx, 11)
        self._generate(api, ctx, 12)
        body = api.post(f'{VOUCHER_NUMBERS}?month=11&year=2026', {}, ctx['tokens']['admin'], ctx['school'].id).json()
        assert (body['issued'], body['remaining']) == (0, 0)
        assert not KuickpayBill.objects.exists()

    def test_single_record_for_an_older_month_gives_the_latest_bill(self, api, ctx, django_capture_on_commit_callbacks):
        student = ctx['students'][0]
        _single(api, ctx, student, month=12)
        with django_capture_on_commit_callbacks(execute=True):
            _single(api, ctx, student, month=11)
        assert _bill(student, month=12) is not None and _bill(student, month=11) is None

"""Fee vouchers: totals agree with the student's pending balance, the PDF endpoint, settings.

Worked example (one Tuition category carrying balance forward, plus one annual fee):

    Jan   base 1000   carried    0   due 1000   paid   0
    Feb   base 1000   carried 1000   due 2000   paid 500
    Mar   base 1000   carried 1500   due 2500   paid   0
    Annual fee                       due  800   paid 300

March voucher: Tuition 1000 + Annual 500 current, previous unpaid 1500, total 3000,
the same 3000 student_pending_fees reports as owed today.
"""
import io
from datetime import date
from decimal import Decimal

import pypdfium2
import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from rest_framework.test import APIClient

from core.models import AdminActionLog
from finance.models import (
    Account, FeePayment, KuickpayBill, KuickpayBiller, KuickpaySchoolMapping, MonthlyFeeCategory,
)
from finance.student_balance import student_pending_fees
from finance.voucher_qr import read_image, saved_text
from finance.voucher_stamp import short_name
from finance.vouchers import build_vouchers, compute_voucher, render_vouchers_pdf, voucher_accounts

URL = '/api/finance/fee-payments/vouchers/'
SETTINGS_URL = '/api/finance/voucher-settings/'


@pytest.fixture
def ctx(seed_data):
    school = seed_data['school_a']
    return {
        **seed_data,
        'school': school,
        'student': seed_data['students'][0],
        'tuition': MonthlyFeeCategory.objects.create(school=school, name='Tuition'),
        'transport': MonthlyFeeCategory.objects.create(school=school, name='Transport'),
        'cash': Account.objects.create(school=school, name='Cash', account_type='CASH'),
    }


def pay(ctx, fee_type, month, due, paid, *, prev='0', base=None, category='tuition', student=None, **kw):
    paid = Decimal(paid)
    extra = {'payment_date': date(2026, max(month, 1), 5), 'account': ctx['cash']} if paid else {}
    return FeePayment.objects.create(
        school=ctx['school'], academic_year=ctx['academic_year'], student=student or ctx['student'],
        fee_type=fee_type, month=month, year=2026,
        monthly_category=ctx[category] if fee_type == 'MONTHLY' else None,
        amount_due=Decimal(due), previous_balance=Decimal(prev),
        base_monthly_fee=Decimal(base) if base is not None else None,
        amount_paid=paid,
        status='PAID' if Decimal(due) == paid else ('PARTIAL' if paid else 'UNPAID'),
        **extra, **kw,
    )


def worked_example(ctx):
    pay(ctx, 'MONTHLY', 1, '1000', '0', base='1000')
    pay(ctx, 'MONTHLY', 2, '2000', '500', prev='1000', base='1000')
    pay(ctx, 'MONTHLY', 3, '2500', '0', prev='1500', base='1000')
    pay(ctx, 'ANNUAL', 0, '800', '300')


def rows(ctx):
    return list(FeePayment.objects.filter(student=ctx['student']).select_related('monthly_category', 'annual_category'))


class TestComputeVoucher:
    def test_march_matches_pending_balance(self, ctx):
        worked_example(ctx)
        v = compute_voucher(rows(ctx), 2026, 3)
        assert [(l['label'], l['amount']) for l in v['lines']] == [
            ('Tuition', Decimal('1000')), ('Annual (Annual 2026)', Decimal('500')),
        ]
        assert (v['current_total'], v['previous_unpaid'], v['paid']) == (Decimal('1500'), Decimal('1500'), Decimal('0'))
        assert v['total_payable'] == Decimal('3000') == student_pending_fees(ctx['student'])['total']

    def test_earlier_month_ignores_later_rows_and_subtracts_paid(self, ctx):
        worked_example(ctx)
        v = compute_voucher(rows(ctx), 2026, 2)
        assert (v['previous_unpaid'], v['paid']) == (Decimal('1000'), Decimal('500'))
        # Feb row balance 1500 + annual 500; March is never counted in a February voucher.
        assert v['total_payable'] == Decimal('2000')

    def test_category_without_a_row_this_month_counts_as_previous_unpaid(self, ctx):
        worked_example(ctx)
        pay(ctx, 'MONTHLY', 1, '700', '0', base='700', category='transport')
        v = compute_voucher(rows(ctx), 2026, 3)
        assert v['previous_unpaid'] == Decimal('2200')
        assert v['total_payable'] == Decimal('3700') == student_pending_fees(ctx['student'])['total']

    def test_overpaid_row_does_not_reduce_other_fees(self, ctx):
        pay(ctx, 'MONTHLY', 3, '1000', '1200', base='1000')
        pay(ctx, 'MONTHLY', 3, '500', '0', base='500', category='transport')
        v = compute_voucher(rows(ctx), 2026, 3)
        assert v['paid'] == Decimal('1000')
        assert v['total_payable'] == Decimal('500')

    def test_many_fees_fold_into_other_charges(self, ctx):
        for i in range(8):
            cat = MonthlyFeeCategory.objects.create(school=ctx['school'], name=f'Fee {i}')
            FeePayment.objects.create(
                school=ctx['school'], academic_year=ctx['academic_year'], student=ctx['student'],
                fee_type='MONTHLY', month=3, year=2026, monthly_category=cat,
                amount_due=Decimal('100'), base_monthly_fee=Decimal('100'), amount_paid=0,
            )
        v = compute_voucher(rows(ctx), 2026, 3)
        assert len(v['lines']) == 6
        assert v['lines'][-1] == {'label': 'Other charges', 'amount': Decimal('300')}
        assert v['total_payable'] == Decimal('800')


class TestBuildAndRender:
    def test_only_unpaid_skips_settled_students(self, ctx):
        other = ctx['students'][1]
        pay(ctx, 'MONTHLY', 3, '1000', '0', base='1000')
        pay(ctx, 'MONTHLY', 3, '1000', '1000', base='1000', student=other)
        ids = [ctx['student'].id, other.id]
        assert [v['student_id'] for v in build_vouchers(ctx['school'], ids, 2026, 3)] == [ctx['student'].id]
        assert len(build_vouchers(ctx['school'], ids, 2026, 3, only_unpaid=False)) == 2

    def test_due_date_and_kuickpay_number(self, ctx):
        school = ctx['school']
        bank = Account.objects.create(
            school=school, name='HBL', account_type='BANK', bank_name='HBL', account_number='12345678',
        )
        biller = KuickpayBiller.objects.create(name='K', prefix='12345', mode='UAT', is_enabled=True)
        KuickpaySchoolMapping.objects.create(school=school, biller=biller, settlement_account=bank, is_enabled=True)
        KuickpayBill.objects.create(
            school=school, biller=biller, student=ctx['student'], student_ref=ctx['student'].id,
            year=2026, month=3, consumer_number='1234500000017',
        )
        school.finance_config = {'due_day': 15, 'voucher_bank_account_id': bank.id}
        school.save()
        pay(ctx, 'MONTHLY', 3, '1000', '0', base='1000')

        [v] = build_vouchers(school, [ctx['student'].id], 2026, 3)
        assert v['due_date'] == date(2026, 3, 15)
        assert v['kuickpay_number'] == '1234500000017'
        pdf = render_vouchers_pdf(school, [v])
        assert pdf.startswith(b'%PDF')

    def test_student_copies_only_halves_the_pages(self, ctx):
        import re
        pay(ctx, 'MONTHLY', 3, '1000', '0', base='1000')
        [v] = build_vouchers(ctx['school'], [ctx['student'].id], 2026, 3)
        pages = lambda pdf: len(re.findall(rb'/Type /Page[^s]', pdf))
        # 7 students: both copies = 7 strips = 3 pages; student copies = 4 strips (last half empty) = 2 pages.
        assert pages(render_vouchers_pdf(ctx['school'], [v] * 7)) == 3
        assert pages(render_vouchers_pdf(ctx['school'], [v] * 7, student_copies_only=True)) == 2
        assert pages(render_vouchers_pdf(ctx['school'], [v] * 12, student_copies_only=True)) == 2

    def test_empty_pdf_still_renders(self, ctx):
        assert render_vouchers_pdf(ctx['school'], []).startswith(b'%PDF')


class TestVoucherEndpoint:
    def test_admin_downloads_pdf_for_the_month(self, ctx, api):
        pay(ctx, 'MONTHLY', 3, '1000', '0', base='1000')
        resp = api.get(f'{URL}?month=3&year=2026', ctx['tokens']['admin'], ctx['school'].id)
        assert resp.status_code == 200
        assert resp['Content-Type'] == 'application/pdf'
        assert resp['X-Voucher-Count'] == '1'

    def test_student_copies_download(self, ctx, api):
        pay(ctx, 'MONTHLY', 3, '1000', '0', base='1000')
        resp = api.get(f'{URL}?month=3&year=2026&copies=student', ctx['tokens']['admin'], ctx['school'].id)
        assert resp.status_code == 200
        assert 'student-copies' in resp['Content-Disposition']
        assert resp['X-Voucher-Count'] == '1'

    def test_month_is_required(self, ctx, api):
        resp = api.get(URL, ctx['tokens']['admin'], ctx['school'].id)
        assert resp.status_code == 400

    def test_student_ids_narrow_the_list(self, ctx, api):
        other = ctx['students'][1]
        pay(ctx, 'MONTHLY', 3, '1000', '0', base='1000')
        pay(ctx, 'MONTHLY', 3, '1000', '0', base='1000', student=other)
        resp = api.get(f'{URL}?month=3&year=2026&student_ids={other.id}', ctx['tokens']['admin'], ctx['school'].id)
        assert resp['X-Voucher-Count'] == '1'

    def test_staff_cannot_print(self, ctx, api):
        resp = api.get(f'{URL}?month=3&year=2026', ctx['tokens']['staff'], ctx['school'].id)
        assert resp.status_code == 403


class TestVoucherSettings:
    def test_defaults(self, ctx, api):
        resp = api.get(SETTINGS_URL, ctx['tokens']['admin'], ctx['school'].id)
        assert resp.status_code == 200
        body = resp.json()
        assert body['due_day'] == 10 and body['voucher_bank_account_id'] is None
        assert body['kuickpay_enabled'] is False

    def put(self, ctx, api, data, user='admin'):
        return api.client.put(
            SETTINGS_URL, data, content_type='application/json',
            HTTP_AUTHORIZATION=f"Bearer {ctx['tokens'][user]}", HTTP_X_SCHOOL_ID=str(ctx['school'].id),
        )

    def test_admin_sets_due_day_and_kuickpay_follows(self, ctx, api):
        bank = Account.objects.create(school=ctx['school'], name='HBL', account_type='BANK')
        biller = KuickpayBiller.objects.create(name='K', prefix='12345', mode='UAT', is_enabled=True)
        mapping = KuickpaySchoolMapping.objects.create(school=ctx['school'], biller=biller, settlement_account=bank)
        printed = Account.objects.create(school=ctx['school'], name='MCB', account_type='BANK')
        resp = self.put(ctx, api, {
            'due_day': 20, 'voucher_bank_account_id': printed.id, 'voucher_note': 'Late fee Rs 200',
            'transfer_proof_number': '03001234567'})
        assert resp.status_code == 200, resp.content
        assert resp.json()['due_day'] == 20
        mapping.refresh_from_db()
        assert mapping.due_day == 20
        ctx['school'].refresh_from_db()
        assert ctx['school'].finance_config['voucher_bank_account_id'] == printed.id

    def test_rejects_bad_values(self, ctx, api):
        assert self.put(ctx, api, {'due_day': 31}).status_code == 400
        cash = ctx['cash']
        assert self.put(ctx, api, {'voucher_bank_account_id': cash.id}).status_code == 400
        other_bank = Account.objects.create(school=ctx['school_b'], name='B', account_type='BANK')
        assert self.put(ctx, api, {'voucher_bank_account_id': other_bank.id}).status_code == 400

    def test_finance_manager_reads_but_cannot_change(self, ctx, api):
        assert api.get(SETTINGS_URL, ctx['tokens']['finance_manager'], ctx['school'].id).status_code == 200
        assert self.put(ctx, api, {'due_day': 5}, user='finance_manager').status_code == 403

    def test_a_change_is_logged_once_with_old_and_new(self, ctx, api):
        bank = Account.objects.create(school=ctx['school'], name='MCB', account_type='BANK')
        before = api.get(SETTINGS_URL, ctx['tokens']['admin'], ctx['school'].id).json()
        assert before['last_change'] is None
        data = {'due_day': 15, 'voucher_bank_account_ids': [bank.id], 'voucher_note': '',
                'transfer_proof_number': '03001234567'}
        body = self.put(ctx, api, data).json()
        self.put(ctx, api, data)  # the same values again: nothing to log

        [log] = AdminActionLog.objects.filter(action='voucher_settings_update')
        assert log.school_id == ctx['school'].id
        assert log.metadata['changes'] == {
            'due_day': [10, 15], 'voucher_bank_account_ids': [None, f'MCB (#{bank.id})'],
            'transfer_proof_number': ['', '03001234567'],
        }
        assert body['last_change']['by'] and body['last_change']['at']


class TestVoucherAccounts:
    """The bank and wallet accounts on a voucher are the school's own choice, whatever Kuickpay is doing."""
    PROOF = '0300 1234567'

    @pytest.fixture
    def kp(self, ctx):
        school = ctx['school']
        settlement = Account.objects.create(school=school, name='Settlement', account_type='BANK', iban='PK00BKIP0001')
        printed = Account.objects.create(
            school=school, name='MCB', account_type='BANK', bank_name='MCB', account_number='999')
        wallet = Account.objects.create(
            school=school, name='Office wallet', account_type='BANK', bank_name='Easypaisa', account_number='03451112223')
        biller = KuickpayBiller.objects.create(name='K', prefix='12345', mode='UAT', is_enabled=True)
        mapping = KuickpaySchoolMapping.objects.create(
            school=school, biller=biller, settlement_account=settlement, is_enabled=True)
        return {'settlement': settlement, 'printed': printed, 'wallet': wallet, 'mapping': mapping}

    def put(self, ctx, api, data):
        resp = TestVoucherSettings.put(None, ctx, api, data)
        ctx['school'].refresh_from_db()
        return resp

    def test_both_print_while_kuickpay_is_on_with_no_super_admin_step(self, ctx, api, kp):
        school, student = ctx['school'], ctx['student']
        KuickpayBill.objects.create(school=school, biller=kp['mapping'].biller, student=student, student_ref=student.id,
                                    year=2026, month=3, consumer_number='1234500000017')
        pay(ctx, 'MONTHLY', 3, '1000', '0', base='1000')
        resp = self.put(ctx, api, {'voucher_bank_account_ids': [kp['printed'].id], 'transfer_proof_number': self.PROOF})
        assert resp.status_code == 200, resp.content
        vouchers = build_vouchers(school, [student.id], 2026, 3)
        text = pdf_text(render_vouchers_pdf(school, vouchers))
        assert '1234500000017' in text and 'A/C: 999' in text
        assert f'Send the fee transfer screenshot and this voucher via WhatsApp to {self.PROOF}.' in text
        assert 'Without the screenshot, the fee may not be marked as paid.' in text

        # The account that receives Kuickpay money may print too; the screen only points it out.
        body = self.put(ctx, api, {'voucher_bank_account_ids': [kp['settlement'].id]}).json()
        assert voucher_accounts(school) == [kp['settlement']]
        assert [a['name'] for a in body['bank_accounts'] if a['receives_kuickpay']] == ['Settlement']

    def test_biller_off_prints_no_number_and_leaves_the_account(self, ctx, api, kp):
        """Banks refuse the number while the biller is off, so the voucher must not offer it."""
        school, student, biller = ctx['school'], ctx['student'], kp['mapping'].biller
        self.put(ctx, api, {'voucher_bank_account_ids': [kp['printed'].id], 'transfer_proof_number': self.PROOF})
        KuickpayBill.objects.create(school=school, biller=biller, student=student, student_ref=student.id,
                                    year=2026, month=3, consumer_number='1234500000017')
        pay(ctx, 'MONTHLY', 3, '1000', '0', base='1000')
        [v] = build_vouchers(school, [student.id], 2026, 3)
        assert v['kuickpay_number'] == '1234500000017' and v['kuickpay_on'] is True
        biller.is_enabled = False
        biller.save()
        [v] = build_vouchers(school, [student.id], 2026, 3)
        assert v['kuickpay_number'] == '' and v['kuickpay_on'] is False
        assert voucher_accounts(school) == [kp['printed']]

    def test_two_accounts_print_in_order_two_per_page(self, ctx, api, kp):
        school = ctx['school']
        resp = self.put(ctx, api, {
            'voucher_bank_account_ids': [kp['wallet'].id, kp['printed'].id], 'transfer_proof_number': self.PROOF})
        assert resp.json()['strips_per_page'] == 2 and resp.json()['voucher_bank_account_id'] == kp['wallet'].id
        pay(ctx, 'MONTHLY', 3, '1000', '0', base='1000')
        three = build_vouchers(school, [ctx['student'].id], 2026, 3) * 3
        pdf = render_vouchers_pdf(school, three)
        assert len(pypdfium2.PdfDocument(pdf)) == 2
        assert len(pypdfium2.PdfDocument(render_vouchers_pdf(school, three, student_copies_only=True))) == 1
        text = pdf_text(pdf)
        assert 'Easypaisa Number: 03451112223' in text and 'Bank transfer MCB A/C: 999' in text
        preview = api.get(f'{URL}?month=3&year=2026&format=json', ctx['tokens']['admin'], school.id).json()
        assert [a['title'] for a in preview['accounts']] == ['Easypaisa', 'Bank transfer']
        assert preview['bank']['bank_name'] == 'Easypaisa' and self.PROOF in preview['transfer_line']

        self.put(ctx, api, {'voucher_bank_account_ids': [kp['printed'].id]})
        assert len(pypdfium2.PdfDocument(render_vouchers_pdf(school, three))) == 1

    def test_only_two_active_bank_accounts_of_this_school(self, ctx, api, kp):
        third = Account.objects.create(school=ctx['school'], name='HBL', account_type='BANK')
        ids = [kp['printed'].id, kp['wallet'].id, third.id]
        for bad in (ids, [999999], 'x', ['a'], None):
            resp = self.put(ctx, api, {'voucher_bank_account_ids': bad, 'transfer_proof_number': self.PROOF})
            assert resp.status_code == 400, bad
        self.put(ctx, api, {'voucher_bank_account_ids': ids[:2], 'transfer_proof_number': self.PROOF})
        Account.objects.filter(id=kp['wallet'].id).update(is_active=False)
        assert voucher_accounts(ctx['school']) == [kp['printed']]

    def test_an_account_needs_the_screenshot_number(self, ctx, api, kp):
        pick = {'voucher_bank_account_ids': [kp['printed'].id]}
        assert self.put(ctx, api, pick).status_code == 400
        for bad in ('123', 'call me', '0300-12'):
            assert self.put(ctx, api, {**pick, 'transfer_proof_number': bad}).status_code == 400, bad
        assert self.put(ctx, api, {**pick, 'transfer_proof_number': self.PROOF}).status_code == 200
        assert self.put(ctx, api, {'transfer_proof_number': ''}).status_code == 400
        assert self.put(ctx, api, {'transfer_proof_number': '', 'voucher_bank_account_ids': []}).status_code == 200

    def test_a_school_that_printed_an_account_before_keeps_it(self, ctx, api, kp):
        school = ctx['school']
        school.finance_config = {'voucher_bank_account_id': kp['printed'].id}
        school.save()
        assert voucher_accounts(school) == [kp['printed']]
        resp = self.put(ctx, api, {'voucher_note': 'Hello'})
        assert resp.status_code == 200 and resp.json()['voucher_bank_account_ids'] == [kp['printed'].id]
        assert resp.json()['transfer_proof_number'] == ''

    def test_an_old_phone_app_does_not_drop_the_second_account(self, ctx, api, kp):
        both = [kp['printed'].id, kp['wallet'].id]
        self.put(ctx, api, {'voucher_bank_account_ids': both, 'transfer_proof_number': self.PROOF})
        old_app = {'due_day': 12, 'voucher_bank_account_id': both[0], 'voucher_note': 'Hi'}
        body = self.put(ctx, api, old_app).json()
        assert body['voucher_bank_account_ids'] == both and body['due_day'] == 12
        assert body['bank_details_locked'] is False
        # It can still choose another account, or none.
        assert self.put(ctx, api, {'voucher_bank_account_id': both[1]}).json()['voucher_bank_account_ids'] == [both[1]]
        assert self.put(ctx, api, {'voucher_bank_account_id': None}).json()['voucher_bank_account_ids'] == []


RAAST = '00020101021202110410Demo Bank0424PK36SCBL000000112345670252045802PK5911Demo School6304A1B2'


def qr_picture(text, size=700, margin=40, **kwargs):
    """A PNG like a bank app's screenshot: the code on a page, with room around it."""
    from PIL import Image, ImageDraw
    from finance.voucher_qr import matrix
    rows = matrix(text)
    cell = (size - 2 * margin) // len(rows)
    page = Image.new('RGB', (size, size + 300), kwargs.get('back', 'white'))
    pen = ImageDraw.Draw(page)
    for r, row in enumerate(rows):
        for c, value in enumerate(row):
            if value == '1':
                x, y = margin + c * cell, margin + 100 + r * cell
                pen.rectangle([x, y, x + cell - 1, y + cell - 1], fill=kwargs.get('ink', 'black'))
    out = io.BytesIO()
    page.save(out, 'PNG')
    return out.getvalue()


class TestVoucherQR:
    QR = SETTINGS_URL + 'qr/'

    @pytest.fixture
    def bank(self, ctx):
        return Account.objects.create(
            school=ctx['school'], name='SCB', account_type='BANK', bank_name='Standard Chartered',
            account_title='Demo School', iban='PK36 SCBL 0000 0011 2345 6702')

    def send(self, ctx, data, account, user='admin', name='qr.png'):
        client = APIClient()
        client.credentials(HTTP_AUTHORIZATION=f"Bearer {ctx['tokens'][user]}", HTTP_X_SCHOOL_ID=str(ctx['school'].id))
        resp = client.post(self.QR, {'account': account.id, 'image': SimpleUploadedFile(name, data, 'image/png')},
                           format='multipart')
        ctx['school'].refresh_from_db()
        return resp

    def test_the_code_is_read_drawn_again_and_reads_back_the_same(self, ctx, api, bank):
        school = ctx['school']
        resp = self.send(ctx, qr_picture(RAAST), bank)
        assert resp.status_code == 200, resp.content
        assert resp.json()['bank_accounts'][0]['qr'] and 'voucher_qr' not in resp.json()
        school.finance_config = {**school.finance_config, 'voucher_bank_account_ids': [bank.id]}
        school.save()
        pay(ctx, 'MONTHLY', 3, '1000', '0', base='1000')
        pdf = render_vouchers_pdf(school, build_vouchers(school, [ctx['student'].id], 2026, 3))
        page = pypdfium2.PdfDocument(pdf)[0].render(scale=300 / 72).to_pil()
        out = io.BytesIO()
        page.crop((0, 0, page.width // 2, page.height // 3)).save(out, 'PNG')
        assert read_image(SimpleUploadedFile('page.png', out.getvalue())) == RAAST

        log = AdminActionLog.objects.get(action='voucher_settings_update')
        assert log.metadata['changes'] == {f'QR code: SCB (#{bank.id})': [None, 'added']}
        assert 'PK36SCBL' not in str(log.metadata)

    def test_a_dark_mode_or_tightly_cropped_code_is_read(self):
        for picture in (qr_picture(RAAST, ink='white', back='black'), qr_picture(RAAST, size=330, margin=0)):
            assert read_image(SimpleUploadedFile('a.png', picture)) == RAAST

    def test_refuses_what_is_not_this_accounts_code(self, ctx, bank):
        from PIL import Image
        blank = io.BytesIO()
        Image.new('RGB', (400, 400), 'white').save(blank, 'PNG')
        for data, says in ((b'not a picture', 'not a picture'), (blank.getvalue(), 'No QR code'),
                           (qr_picture(RAAST.replace('6702', '9999')), 'another account')):
            resp = self.send(ctx, data, bank)
            assert resp.status_code == 400 and says in resp.json()['detail']
        assert 'voucher_qr' not in ctx['school'].finance_config
        other = Account.objects.create(name='Other', account_type='BANK')
        assert self.send(ctx, qr_picture(RAAST), other).status_code == 400
        for who in ('finance_manager', 'teacher'):
            assert self.send(ctx, qr_picture(RAAST), bank, user=who).status_code == 403

    def test_a_changed_account_number_stops_the_code(self, ctx, api, bank):
        self.send(ctx, qr_picture(RAAST), bank)
        bank.iban = 'PK36SCBL0000001123456702'  # the same one, typed without spaces
        bank.save()
        assert saved_text(ctx['school'].finance_config, bank) == RAAST
        bank.iban = 'PK36SCBL0000001123450000'
        bank.save()
        assert saved_text(ctx['school'].finance_config, bank) is None
        [row] = api.get(SETTINGS_URL, ctx['tokens']['admin'], ctx['school'].id).json()['bank_accounts']
        assert row['qr'] is None and row['qr_outdated'] is True

    def test_removing_it(self, ctx, api, bank):
        self.send(ctx, qr_picture(RAAST), bank)
        resp = api.delete(f'{self.QR}?account={bank.id}', ctx['tokens']['admin'], ctx['school'].id)
        assert resp.status_code == 200 and resp.json()['bank_accounts'][0]['qr'] is None
        assert api.delete(f'{self.QR}?account=x', ctx['tokens']['admin'], ctx['school'].id).status_code == 400


LONG_NOTE = ('Please pay before the due date. A late fee of Rs 200 applies after it. Keep this copy safe and '
             'bring it when you pay cash at the school office, thanks')


def pdf_text(data):
    """The first page's text on one line."""
    return ' '.join(pypdfium2.PdfDocument(data)[0].get_textpage().get_text_range().split())


class TestVoucherOptions:
    """What a school chooses to print (finance_config); defaults print what vouchers always printed."""
    put = TestVoucherSettings.put

    def text(self, ctx, config=None):
        school = ctx['school']
        if config is not None:
            school.finance_config = config
            school.save()
        vouchers = build_vouchers(school, [ctx['student'].id], 2026, 3)
        return pdf_text(render_vouchers_pdf(school, vouchers))

    @pytest.fixture
    def fee(self, ctx):
        ctx['school'].contact_phone, ctx['school'].address = '03001234567', 'Street 5,\nLahore'
        ctx['school'].save()
        ctx['student'].parent_name = 'Imran Ahmed'
        ctx['student'].save()
        return pay(ctx, 'MONTHLY', 3, '900', '0', base='900', discount_amount=Decimal('100'))

    def test_defaults_keep_todays_content(self, ctx, fee):
        text = self.text(ctx, {})
        for shown in ('Imran Ahmed', 'Less: discount', 'Signature / Stamp', 'Pay at the school accounts office.'):
            assert shown in text
        assert '03001234567' not in text and 'also pay at the office' not in text

    def test_each_option_changes_the_print(self, ctx, fee):
        text = self.text(ctx, {'voucher_show': {
            'contact': True, 'parent_name': False, 'discount': False, 'signature': False}})
        assert '03001234567 | Street 5, Lahore' in text
        for hidden in ('Imran Ahmed', 'Father/Guardian', 'Less: discount', 'Signature'):
            assert hidden not in text

    def test_the_digital_stamp_replaces_the_signature_line(self, ctx, fee):
        text = self.text(ctx, {'voucher_stamp': 'digital', 'stamp_name': 'FMS'})
        for shown in ('DIGITALLY', 'ISSUED', 'No signature or stamp needed'):
            assert shown in text
        assert 'Signature / Stamp' not in text
        # Turned off, nothing prints, whichever of the two was chosen.
        text = self.text(ctx, {'voucher_stamp': 'digital', 'voucher_show': {'signature': False}})
        assert 'DIGITALLY' not in text and 'ignature' not in text

    @pytest.mark.parametrize('name, short', [
        ('Focus Montessori School', 'Focus Montessori School'),
        ('The City School (Satellite Town Branch)', 'The City School'),
        ('Roots School - Boys Campus', 'Roots School'),
        ('Government High School for Boys, Lahore', 'GHSB'),
        ('', ''),
    ])
    def test_the_school_name_is_shortened_for_the_stamp(self, name, short):
        assert short_name(name) == short

    def test_stamp_settings_are_checked_and_previewed(self, ctx, api, fee):
        body = self.put(ctx, api, {'voucher_stamp': 'digital', 'stamp_name': ' Focus  School '}).json()
        assert (body['voucher_stamp'], body['stamp_name']) == ('digital', 'Focus School')
        assert body['stamp_name_default'] == short_name(ctx['school'].name)
        preview = api.get(f'{URL}?month=3&year=2026&format=json', ctx['tokens']['admin'], ctx['school'].id).json()
        assert preview['stamp']['name'] == 'FOCUS SCHOOL' and preview['stamp']['date']
        self.put(ctx, api, {'voucher_stamp': 'line'})
        preview = api.get(f'{URL}?month=3&year=2026&format=json', ctx['tokens']['admin'], ctx['school'].id).json()
        assert preview['stamp'] is None
        for bad in ({'voucher_stamp': 'paid'}, {'stamp_name': 'x' * 25}, {'stamp_name': 'اسکول'}):
            assert self.put(ctx, api, bad).status_code == 400, bad

    def test_hiding_the_discount_never_changes_the_total(self, ctx, fee):
        shown = compute_voucher(rows(ctx), 2026, 3)
        hidden = compute_voucher(rows(ctx), 2026, 3, show_discount=False)
        assert shown['total_payable'] == hidden['total_payable'] == Decimal('900')
        assert hidden['discount'] == 0 and hidden['lines'][0]['amount'] == Decimal('900')
        assert shown['lines'][0]['amount'] == Decimal('1000')

    def test_a_150_character_note_prints_in_full(self, ctx, fee):
        assert len(LONG_NOTE) == 150
        assert LONG_NOTE in self.text(ctx, {'voucher_note': LONG_NOTE})

    def test_office_line_is_added_beside_another_way_to_pay(self, ctx, fee):
        bank = Account.objects.create(school=ctx['school'], name='MCB', account_type='BANK', bank_name='MCB')
        text = self.text(ctx, {'voucher_bank_account_id': bank.id, 'print_office_line': True})
        assert 'Bank transfer' in text and 'You can also pay at the office.' in text
        # With nothing else printed the office box already says it.
        assert 'also pay' not in self.text(ctx, {'print_office_line': True})

    def test_hiding_kuickpay_prints_no_number(self, ctx, api, fee):
        school, student = ctx['school'], ctx['student']
        settlement = Account.objects.create(school=school, name='S', account_type='BANK')
        biller = KuickpayBiller.objects.create(name='K', prefix='12345', mode='UAT', is_enabled=True)
        KuickpaySchoolMapping.objects.create(
            school=school, biller=biller, settlement_account=settlement, is_enabled=True)
        bill = KuickpayBill.objects.create(
            school=school, biller=biller, student=student, student_ref=student.id,
            year=2026, month=3, consumer_number='1234500000017')
        assert bill.consumer_number in self.text(ctx, {})
        assert self.put(ctx, api, {'print_kuickpay': False}).status_code == 200
        school.refresh_from_db()
        assert bill.consumer_number not in self.text(ctx)
        KuickpayBill.objects.all().delete()
        body = api.get(f'{URL}?month=3&year=2026&format=json', ctx['tokens']['admin'], school.id).json()
        # Not printed, so the print window must not stop to issue numbers first.
        assert body['kuickpay'] == {'enabled': False, 'missing_numbers': 0, 'not_payable': []}

    def test_settings_are_saved_one_at_a_time_and_checked(self, ctx, api):
        body = self.put(ctx, api, {'voucher_show': {'logo': False}, 'default_copies': 'student'}).json()
        assert body['voucher_show'] == {
            'logo': False, 'contact': False, 'parent_name': True, 'discount': True, 'signature': True}
        body = self.put(ctx, api, {'voucher_show': {'contact': True}}).json()
        assert body['voucher_show']['logo'] is False and body['voucher_show']['contact'] is True
        assert body['default_copies'] == 'student' and body['default_only_unpaid'] is True
        log = AdminActionLog.objects.filter(action='voucher_settings_update').order_by('-id').first()
        assert log.metadata['changes'] == {'voucher_show.contact': [False, True]}

        for bad in ({'voucher_show': {'logo': 'no'}}, {'voucher_show': {'other': True}}, {'voucher_show': None},
                    {'default_copies': 'three'}, {'print_kuickpay': 'false'}):
            assert self.put(ctx, api, bad).status_code == 400, bad

    def test_unknown_settings_are_not_stored(self, ctx, api):
        """A QR must come in as a picture that is checked, never as text in the settings."""
        self.put(ctx, api, {'voucher_qr': {'1': {'text': 'x', 'for': '|'}}, 'other': 'x', 'due_day': 9})
        ctx['school'].refresh_from_db()
        assert not {'voucher_qr', 'other'} & set(ctx['school'].finance_config)

    def test_teacher_reads_only_the_print_defaults(self, ctx, api):
        resp = api.get(SETTINGS_URL, ctx['tokens']['teacher'], ctx['school'].id)
        assert resp.status_code == 200
        assert resp.json() == {
            'due_day': 10, 'strips_per_page': 3, 'default_copies': 'both', 'default_only_unpaid': True}
        assert self.put(ctx, api, {'due_day': 5}, user='teacher').status_code == 403


class TestVoucherSample:
    SAMPLE = SETTINGS_URL + 'sample/'

    def test_sample_uses_unsaved_settings_and_saves_nothing(self, ctx, api):
        before = dict(ctx['school'].finance_config)
        resp = api.post(self.SAMPLE, {'voucher_note': 'Draft note', 'default_copies': 'student'},
                        ctx['tokens']['admin'], ctx['school'].id)
        assert resp.status_code == 200
        text = pdf_text(b''.join(resp.streaming_content))
        assert 'SAMPLE' in text and 'Draft note' in text and 'SCHOOL COPY' not in text
        ctx['school'].refresh_from_db()
        assert ctx['school'].finance_config == before

        assert api.post(self.SAMPLE, {'due_day': 40}, ctx['tokens']['admin'], ctx['school'].id).status_code == 400
        for who in ('finance_manager', 'teacher'):
            assert api.post(self.SAMPLE, {}, ctx['tokens'][who], ctx['school'].id).status_code == 403


class TestVoucherPreviewAndDueDate:
    def test_json_preview_and_due_date_override(self, ctx, api):
        pay(ctx, 'MONTHLY', 3, '1000', '0', base='1000')
        resp = api.get(f'{URL}?month=3&year=2026&format=json&due_date=2026-03-20', ctx['tokens']['admin'], ctx['school'].id)
        assert resp.status_code == 200, resp.content
        body = resp.json()
        assert body['count'] == 1 and body['vouchers'][0]['due_date'] == '2026-03-20'
        assert Decimal(body['vouchers'][0]['total_payable']) == Decimal('1000')
        assert api.get(f'{URL}?month=3&year=2026&due_date=bad', ctx['tokens']['admin'], ctx['school'].id).status_code == 400

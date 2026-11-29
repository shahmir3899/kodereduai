"""Moving a school's Kuickpay mapping to another biller, keeping or reissuing its current bills."""
from datetime import timedelta
from decimal import Decimal
from types import SimpleNamespace

import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from core.models import AdminActionLog
from finance.kuickpay import bills, services, switch
from finance.models import (
    Account, KuickpayBill, KuickpayBiller, KuickpaySchoolMapping, KuickpayTransaction,
)
from users.models import User

pytestmark = [pytest.mark.kuickpay, pytest.mark.django_db]

MAPPINGS = '/api/finance/kuickpay-admin/mappings/'


@pytest.fixture
def kp(seed_data):
    school = seed_data['school_a']
    # An enabled mapping is only valid when the school has Kuickpay-ready contact details.
    school.contact_email, school.contact_phone = 'office@alpha.pk', '03001234567'
    school.save(update_fields=['contact_email', 'contact_phone'])
    su =User.objects.create_user(username='PYTEST_kp_switch', email='kps@x.com', password='x', role='SUPER_ADMIN')
    client = APIClient()
    client.force_authenticate(su)
    uat = KuickpayBiller.objects.create(name='Test', prefix='01520', mode='UAT', consumer_number_length=12, is_enabled=True)
    prod = KuickpayBiller.objects.create(name='Live', prefix='33690', mode='PROD', consumer_number_length=12, is_enabled=True)
    bank = Account.objects.create(school=school, name='HBL', account_type='BANK')
    mapping = KuickpaySchoolMapping.objects.create(school=school, biller=uat, settlement_account=bank, is_enabled=True)
    students = seed_data['students'][:2]
    open_bills = [
        KuickpayBill.objects.create(school=school, biller=uat, student=s, student_ref=s.id,
                                    year=2026, month=11, consumer_number=f'0152000000{i}1')
        for i, s in enumerate(students)
    ]
    return SimpleNamespace(client=client, school=school, uat=uat, prod=prod, mapping=mapping,
                           bills=open_bills, seed=seed_data, url=f'{MAPPINGS}{mapping.id}/')


def _pay(bill, at):
    return KuickpayTransaction.objects.create(
        bill=bill, consumer_number=bill.consumer_number, tran_auth_id='123456',
        tran_date=at.date(), tran_time=at.time(), tran_at=at, amount=Decimal('1000'),
    )


def test_preview_counts_and_is_super_admin_only(kp):
    _pay(kp.bills[1], timezone.now())
    res = kp.client.get(f'{kp.url}switch-preview/')
    assert res.status_code == 200
    assert res.data == {'open_bills': 2, 'untouched': 1, 'with_payment': 1}

    other = APIClient()
    other.force_authenticate(kp.seed['users']['admin'])
    assert other.get(f'{kp.url}switch-preview/').status_code == 403


def test_switch_without_open_bills_needs_no_choice(kp):
    KuickpayBill.objects.filter(school=kp.school).update(status='SUPERSEDED', superseded_at=timezone.now())
    res = kp.client.patch(kp.url, {'biller': kp.prod.id}, format='json')
    assert res.status_code == 200, res.data
    kp.mapping.refresh_from_db()
    assert kp.mapping.biller_id == kp.prod.id


def test_switch_with_open_bills_requires_a_choice(kp):
    res = kp.client.patch(kp.url, {'biller': kp.prod.id}, format='json')
    assert res.status_code == 400
    assert '2 current bills' in str(res.data['current_bills'])
    kp.mapping.refresh_from_db()
    assert kp.mapping.biller_id == kp.uat.id


def test_keep_leaves_current_numbers(kp):
    res = kp.client.patch(kp.url, {'biller': kp.prod.id, 'current_bills': 'keep'}, format='json')
    assert res.status_code == 200, res.data
    kp.mapping.refresh_from_db()
    assert kp.mapping.biller_id == kp.prod.id
    assert set(KuickpayBill.objects.filter(school=kp.school, status__in=bills.OPEN)
               .values_list('consumer_number', flat=True)) == {b.consumer_number for b in kp.bills}
    log = AdminActionLog.objects.get(action='kuickpay_mapping_update')
    assert log.metadata['current_bills'] == 'keep' and log.metadata['kept'] == 2


def test_reissue_replaces_untouched_bills_and_keeps_paid_ones(kp):
    untouched, paid = kp.bills
    _pay(paid, timezone.now())
    res = kp.client.patch(kp.url, {'biller': kp.prod.id, 'current_bills': 'reissue'}, format='json')
    assert res.status_code == 200, res.data

    untouched.refresh_from_db()
    paid.refresh_from_db()
    assert untouched.status == 'SUPERSEDED' and untouched.superseded_by is not None
    new = untouched.superseded_by
    assert new.biller_id == kp.prod.id and new.consumer_number.startswith('33690')
    assert len(new.consumer_number) == 12
    assert (new.year, new.month, new.student_ref) == (2026, 11, untouched.student_ref)
    assert new.status in bills.OPEN
    assert paid.status in bills.OPEN and paid.biller_id == kp.uat.id

    log = AdminActionLog.objects.get(action='kuickpay_mapping_update')
    assert (log.metadata['reissued'], log.metadata['kept']) == (1, 1)


def test_reissue_refused_when_new_biller_has_no_room(kp, monkeypatch):
    monkeypatch.setattr(switch.consumer_numbers, 'format_for_biller', lambda b: SimpleNamespace(capacity=0))
    res = kp.client.patch(kp.url, {'biller': kp.prod.id, 'current_bills': 'reissue'}, format='json')
    assert res.status_code == 400 and 'biller' in res.data
    kp.mapping.refresh_from_db()
    assert kp.mapping.biller_id == kp.uat.id
    assert KuickpayBill.objects.filter(school=kp.school, status__in=bills.OPEN).count() == 2
    assert not AdminActionLog.objects.filter(action='kuickpay_mapping_update').exists()


def test_reissue_refused_when_new_biller_has_no_length(kp):
    kp.prod.consumer_number_length = None
    kp.prod.save()
    res = kp.client.patch(kp.url, {'biller': kp.prod.id, 'current_bills': 'reissue'}, format='json')
    assert res.status_code == 400 and 'cannot issue numbers' in str(res.data['biller'])


def test_old_number_paid_after_switch_is_held_as_expired(kp):
    old = kp.bills[0]
    switch.reissue_untouched(kp.school.id, kp.prod)
    old.refresh_from_db()
    txn = _pay(old, old.superseded_at + timedelta(minutes=5))
    assert services.post_transaction(txn.id).status == KuickpayTransaction.Status.EXCEPTIONAL_EXPIRED


def test_old_number_paid_before_switch_goes_to_the_new_bill(kp):
    old = kp.bills[0]
    paid_at = timezone.now() - timedelta(minutes=5)
    switch.reissue_untouched(kp.school.id, kp.prod)
    # Arrives after the switch, but was made before it: the in-flight path targets the new bill.
    txn = _pay(old, paid_at)
    result = services.post_transaction(txn.id)
    assert result.status != KuickpayTransaction.Status.EXCEPTIONAL_EXPIRED
    assert result.reason.startswith('inflight_') or result.status == KuickpayTransaction.Status.POSTED


def test_monthly_activation_picks_the_reissued_bill(kp):
    old = kp.bills[0]
    switch.reissue_untouched(kp.school.id, kp.prod)
    old.refresh_from_db()
    KuickpaySchoolMapping.objects.filter(pk=kp.mapping.pk).update(biller=kp.prod)
    result = bills.activate_bill_for_cycle(kp.school.id, old.student_ref, 2026, 11)
    assert result.action == bills.UNCHANGED and result.bill.id == old.superseded_by_id

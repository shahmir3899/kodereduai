"""Switching Kuickpay billers and school mappings on/off from the platform admin's Kuickpay tab."""
from types import SimpleNamespace

import pytest
from django.test import override_settings
from rest_framework.test import APIClient

from core.models import AdminActionLog
from finance.models import Account, KuickpayBiller, KuickpaySchoolMapping
from users.models import User

pytestmark = [pytest.mark.kuickpay, pytest.mark.django_db]

BILLERS = '/api/finance/kuickpay-admin/billers/'
MAPPINGS = '/api/finance/kuickpay-admin/mappings/'
READY = dict(KUICKPAY_ENABLED=True, KUICKPAY_USERNAME='u', KUICKPAY_PASSWORD='p',
             KUICKPAY_AMOUNT_UNIT='RUPEES', KUICKPAY_REQUIRE_HTTPS=True)


@pytest.fixture
def kp(seed_data):
    school = seed_data['school_a']
    su = User.objects.create_user(username='PYTEST_kp_golive', email='kpg@x.com', password='x', role='SUPER_ADMIN')
    client = APIClient()
    client.force_authenticate(su)
    biller = KuickpayBiller.objects.create(name='Live', prefix='33690', mode='PROD', consumer_number_length=12)
    bank = Account.objects.create(school=school, name='HBL', account_type='BANK')
    mapping = KuickpaySchoolMapping.objects.create(school=school, biller=biller, settlement_account=bank)
    return SimpleNamespace(client=client, school=school, biller=biller, mapping=mapping, seed=seed_data)


def _set(kp, url, enabled):
    return kp.client.post(f'{url}set-enabled/', {'enabled': enabled}, format='json')


def test_non_super_admin_gets_403(kp):
    other = APIClient()
    other.force_authenticate(kp.seed['users']['admin'])
    assert other.post(f'{BILLERS}{kp.biller.id}/set-enabled/', {'enabled': True}, format='json').status_code == 403
    assert other.post(f'{MAPPINGS}{kp.mapping.id}/set-enabled/', {'enabled': True}, format='json').status_code == 403


@override_settings(**READY)
def test_prod_biller_enables_when_ready_and_is_logged(kp):
    res = _set(kp, f'{BILLERS}{kp.biller.id}/', True)
    assert res.status_code == 200, res.data
    kp.biller.refresh_from_db()
    assert kp.biller.is_enabled
    log = AdminActionLog.objects.get(action='kuickpay_biller_enable')
    assert log.actor.username == 'PYTEST_kp_golive'


@pytest.mark.parametrize('override,fragment', [
    ({'KUICKPAY_ENABLED': False}, 'EDU_KUICKPAY_ENABLED'),
    ({'KUICKPAY_PASSWORD': ''}, 'username and password'),
    ({'KUICKPAY_AMOUNT_UNIT': ''}, 'Amount unit'),
    ({'KUICKPAY_REQUIRE_HTTPS': False}, 'HTTPS'),
])
def test_prod_biller_blocked_when_server_not_ready(kp, override, fragment):
    with override_settings(**{**READY, **override}):
        res = _set(kp, f'{BILLERS}{kp.biller.id}/', True)
    assert res.status_code == 400
    assert fragment in str(res.data['problems'])
    kp.biller.refresh_from_db()
    assert not kp.biller.is_enabled


@override_settings(**READY)
def test_biller_without_length_is_blocked(kp):
    kp.biller.consumer_number_length = None
    kp.biller.save()
    res = _set(kp, f'{BILLERS}{kp.biller.id}/', True)
    assert res.status_code == 400 and 'length is not set' in str(res.data['problems'])


def test_uat_biller_does_not_need_server_credentials(kp):
    uat = KuickpayBiller.objects.create(name='Test', prefix='01520', mode='UAT', consumer_number_length=12)
    with override_settings(KUICKPAY_ENABLED=False, KUICKPAY_PASSWORD=''):
        assert _set(kp, f'{BILLERS}{uat.id}/', True).status_code == 200


def test_mapping_needs_school_contacts(kp):
    res = _set(kp, f'{MAPPINGS}{kp.mapping.id}/', True)
    assert res.status_code == 400
    assert 'contact email' in str(res.data['problems'])
    kp.mapping.refresh_from_db()
    assert not kp.mapping.is_enabled


def test_mapping_enables_and_records_when(kp):
    kp.school.contact_email, kp.school.contact_phone = 'office@alpha.pk', '03001234567'
    kp.school.save(update_fields=['contact_email', 'contact_phone'])
    res = _set(kp, f'{MAPPINGS}{kp.mapping.id}/', True)
    assert res.status_code == 200, res.data
    kp.mapping.refresh_from_db()
    assert kp.mapping.is_enabled and kp.mapping.enabled_at is not None
    assert AdminActionLog.objects.get(action='kuickpay_mapping_enable').school_id == kp.school.id


def test_disable_is_never_blocked_and_is_logged(kp):
    KuickpaySchoolMapping.objects.filter(pk=kp.mapping.pk).update(is_enabled=True)
    with override_settings(KUICKPAY_ENABLED=False):
        res = _set(kp, f'{MAPPINGS}{kp.mapping.id}/', False)
    assert res.status_code == 200
    kp.mapping.refresh_from_db()
    assert not kp.mapping.is_enabled
    assert AdminActionLog.objects.filter(action='kuickpay_mapping_disable').exists()


def test_enabled_must_be_a_boolean(kp):
    assert _set(kp, f'{BILLERS}{kp.biller.id}/', 'yes').status_code == 400


def test_edit_still_cannot_enable(kp):
    kp.client.patch(f'{BILLERS}{kp.biller.id}/', {'is_enabled': True}, format='json')
    kp.biller.refresh_from_db()
    assert not kp.biller.is_enabled

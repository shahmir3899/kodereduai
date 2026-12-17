"""Super-admin write endpoints behind the platform admin's Kuickpay tab."""
import pytest
from rest_framework.test import APIClient

from core.models import AdminActionLog
from finance.models import Account, KuickpayBill, KuickpayBiller, KuickpaySchoolMapping
from users.models import User

pytestmark = [pytest.mark.kuickpay, pytest.mark.django_db]

BILLERS = '/api/finance/kuickpay-admin/billers/'
MAPPINGS = '/api/finance/kuickpay-admin/mappings/'
ACCOUNTS = '/api/finance/kuickpay-admin/bank-accounts/'


@pytest.fixture
def kp(seed_data):
    school = seed_data['school_a']
    su = User.objects.create_user(username='PYTEST_kp_super', email='kp@x.com', password='x', role='SUPER_ADMIN')
    client = APIClient()
    client.force_authenticate(su)
    return {
        'client': client,
        'school': school,
        'biller': KuickpayBiller.objects.create(name='Central', prefix='12345', mode='UAT',
                                                consumer_number_length=13),
        'bank': Account.objects.create(school=school, name='HBL', account_type='BANK'),
        'cash': Account.objects.create(school=school, name='Till', account_type='CASH'),
        'other_bank': Account.objects.create(school=seed_data['school_b'], name='Other HBL', account_type='BANK'),
        'seed': seed_data,
    }


def _bill(biller, school, student):
    return KuickpayBill.objects.create(
        school=school, biller=biller, student=student, student_ref=student.id,
        year=2026, month=1, consumer_number='1234500000001',
    )


class TestPermissions:
    def test_non_super_admin_gets_403(self, kp):
        admin = kp['seed']['users']['admin']
        client = APIClient()
        client.force_authenticate(admin)
        assert client.post(BILLERS, {'name': 'X', 'prefix': '1', 'mode': 'UAT'}, format='json').status_code == 403
        assert client.patch(f"{BILLERS}{kp['biller'].id}/", {'name': 'Y'}, format='json').status_code == 403
        assert client.post(MAPPINGS, {}, format='json').status_code == 403
        assert client.get(ACCOUNTS, {'school': kp['school'].id}).status_code == 403

    def test_delete_is_not_offered(self, kp):
        assert kp['client'].delete(f"{BILLERS}{kp['biller'].id}/").status_code == 405


class TestBillers:
    def test_create_logs_who_and_ignores_secrets_and_enable(self, kp):
        res = kp['client'].post(BILLERS, {
            'name': 'North', 'prefix': '55501', 'mode': 'PROD', 'consumer_number_length': 14,
            'check_digit_scheme': 'NONE', 'credentials_key': 'NORTH',
            'username': 'u', 'password': 'secret-pw', 'is_enabled': True,
        }, format='json')
        assert res.status_code == 201, res.data
        assert 'secret-pw' not in res.content.decode()
        biller = KuickpayBiller.objects.get(prefix='55501')
        assert biller.is_enabled is False
        log = AdminActionLog.objects.get(action='kuickpay_biller_create')
        assert log.actor.username == 'PYTEST_kp_super'
        assert log.metadata['changes']['prefix'] == [None, '55501']

    @pytest.mark.parametrize('payload,field', [
        ({'prefix': '12a'}, 'prefix'),
        ({'prefix': '123456'}, 'prefix'),
        ({'consumer_number_length': 19}, 'consumer_number_length'),
        # 5-digit prefix leaves only 5 reference digits.
        ({'consumer_number_length': 10}, 'consumer_number_length'),
        ({'check_digit_scheme': 'LUHN'}, 'check_digit_scheme'),
    ])
    def test_invalid_values_rejected(self, kp, payload, field):
        res = kp['client'].patch(f"{BILLERS}{kp['biller'].id}/", payload, format='json')
        assert res.status_code == 400
        assert field in res.data

    def test_duplicate_prefix_and_mode_rejected(self, kp):
        res = kp['client'].post(BILLERS, {'name': 'Dup', 'prefix': '12345', 'mode': 'UAT'}, format='json')
        assert res.status_code == 400

    def test_biller_with_bills_cannot_change_prefix(self, kp):
        _bill(kp['biller'], kp['school'], kp['seed']['students'][0])
        url = f"{BILLERS}{kp['biller'].id}/"
        res = kp['client'].patch(url, {'prefix': '99999'}, format='json')
        assert res.status_code == 400
        assert 'Add a new biller' in str(res.data['prefix'])
        kp['biller'].refresh_from_db()
        assert kp['biller'].prefix == '12345'
        for payload in ({'mode': 'PROD'}, {'consumer_number_length': 14}):
            assert kp['client'].patch(url, payload, format='json').status_code == 400

    def test_biller_with_bills_can_still_rename(self, kp):
        _bill(kp['biller'], kp['school'], kp['seed']['students'][0])
        res = kp['client'].patch(f"{BILLERS}{kp['biller'].id}/",
                                 {'name': 'Renamed', 'prefix': '12345'}, format='json')
        assert res.status_code == 200, res.data
        log = AdminActionLog.objects.get(action='kuickpay_biller_update')
        assert log.metadata['changes'] == {'name': ['Central', 'Renamed']}


class TestMappings:
    def test_create_with_bank_account(self, kp):
        res = kp['client'].post(MAPPINGS, {
            'school': kp['school'].id, 'biller': kp['biller'].id,
            'settlement_account': kp['bank'].id, 'due_day': 12, 'is_enabled': True,
        }, format='json')
        assert res.status_code == 201, res.data
        mapping = KuickpaySchoolMapping.objects.get(school=kp['school'])
        assert mapping.is_enabled is False and mapping.due_day == 12
        assert AdminActionLog.objects.get(action='kuickpay_mapping_create').school_id == kp['school'].id

    @pytest.mark.parametrize('account_key,message', [
        ('cash', 'must be a Bank account'),
        ('other_bank', 'same school'),
    ])
    def test_model_clean_errors_are_returned(self, kp, account_key, message):
        res = kp['client'].post(MAPPINGS, {
            'school': kp['school'].id, 'biller': kp['biller'].id,
            'settlement_account': kp[account_key].id, 'due_day': 10,
        }, format='json')
        assert res.status_code == 400
        assert message in str(res.data['settlement_account'])

    def test_due_day_must_be_1_to_28(self, kp):
        res = kp['client'].post(MAPPINGS, {
            'school': kp['school'].id, 'biller': kp['biller'].id,
            'settlement_account': kp['bank'].id, 'due_day': 29,
        }, format='json')
        assert res.status_code == 400 and 'due_day' in res.data

    def test_school_cannot_change_and_billed_school_must_choose(self, kp):
        mapping = KuickpaySchoolMapping.objects.create(
            school=kp['school'], biller=kp['biller'], settlement_account=kp['bank'])
        url = f'{MAPPINGS}{mapping.id}/'
        res = kp['client'].patch(url, {'school': kp['seed']['school_b'].id}, format='json')
        assert res.status_code == 400 and 'school' in res.data

        other = KuickpayBiller.objects.create(name='Other', prefix='77777', mode='UAT')
        _bill(kp['biller'], kp['school'], kp['seed']['students'][0])
        # Switching biller is allowed, but with open bills the admin must say what happens to them.
        res = kp['client'].patch(url, {'biller': other.id}, format='json')
        assert res.status_code == 400 and 'current_bills' in res.data

        res = kp['client'].patch(url, {'due_day': 5}, format='json')
        assert res.status_code == 200, res.data

    def test_the_school_voucher_due_day_follows_this_one(self, kp):
        school = kp['school']
        school.finance_config = {'due_day': 5, 'voucher_note': 'Keep me'}
        school.save()
        data = {'school': school.id, 'biller': kp['biller'].id, 'settlement_account': kp['bank'].id}
        # Left blank: the new mapping takes the day the school's vouchers already use.
        mapping_id = kp['client'].post(MAPPINGS, data, format='json').data['id']
        mapping = KuickpaySchoolMapping.objects.get(id=mapping_id)
        assert mapping.due_day == 5

        url = f'{MAPPINGS}{mapping_id}/'
        assert kp['client'].patch(url, {'due_day': 18}, format='json').status_code == 200
        school.refresh_from_db()
        assert school.finance_config == {'due_day': 18, 'voucher_note': 'Keep me'}

        # A save that does not change the day leaves the school's alone, even if they differ already.
        school.finance_config = {'due_day': 7}
        school.save()
        kp['client'].patch(url, {'due_day': 18}, format='json')
        school.refresh_from_db()
        assert school.finance_config['due_day'] == 7

    def test_a_day_typed_on_a_new_mapping_is_saved_on_the_school(self, kp):
        kp['client'].post(MAPPINGS, {
            'school': kp['school'].id, 'biller': kp['biller'].id, 'settlement_account': kp['bank'].id, 'due_day': 12,
        }, format='json')
        kp['school'].refresh_from_db()
        assert kp['school'].finance_config['due_day'] == 12

    def test_the_tab_shows_each_schools_status(self, kp, settings):
        school = kp['school']
        school.contact_email, school.contact_phone = '', ''
        school.save()
        mapping = KuickpaySchoolMapping.objects.create(
            school=school, biller=kp['biller'], settlement_account=kp['bank'])

        def row():
            return kp['client'].get('/api/finance/kuickpay-status/').data['mappings'][0]

        settings.KUICKPAY_ENABLED = False
        assert row()['status'] == 'DETAILS_MISSING'
        school.contact_email, school.contact_phone = 'office@x.com', '03001234567'
        school.save()
        assert row()['status'] == 'SCHOOL_OFF'
        KuickpaySchoolMapping.objects.filter(id=mapping.id).update(is_enabled=True)
        assert row()['status'] == 'SERVER_OFF'
        settings.KUICKPAY_ENABLED = True
        assert row()['status'] == 'BILLER_OFF'
        KuickpayBiller.objects.filter(id=kp['biller'].id).update(is_enabled=True)
        assert row()['status'] == 'LIVE'


class TestBankAccounts:
    def test_lists_only_that_schools_active_bank_accounts(self, kp):
        Account.objects.create(school=kp['school'], name='Closed', account_type='BANK', is_active=False)
        res = kp['client'].get(ACCOUNTS, {'school': kp['school'].id})
        assert res.status_code == 200
        assert [a['name'] for a in res.data] == ['HBL']

    def test_school_required(self, kp):
        assert kp['client'].get(ACCOUNTS).status_code == 400

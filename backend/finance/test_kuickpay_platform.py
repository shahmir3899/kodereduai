from django.test import override_settings
from rest_framework.test import APITestCase

from finance.models import KuickpayBiller
from users.models import User


@override_settings(KUICKPAY_ENABLED=True, KUICKPAY_USERNAME='u', KUICKPAY_PASSWORD='secret-pw')
class KuickpayPlatformStatusTests(APITestCase):
    url = '/api/finance/kuickpay-status/'

    def test_requires_super_admin(self):
        self.assertIn(self.client.get(self.url).status_code, (401, 403))
        user = User.objects.create_user(username='a', email='a@x.com', password='x', role='SCHOOL_ADMIN')
        self.client.force_authenticate(user)
        self.assertEqual(self.client.get(self.url).status_code, 403)

    def test_super_admin_sees_status_without_credentials(self):
        KuickpayBiller.objects.create(name='B', prefix='33690', mode='PROD', consumer_number_length=13)
        user = User.objects.create_user(username='s', email='s@x.com', password='x', role='SUPER_ADMIN')
        self.client.force_authenticate(user)
        res = self.client.get(self.url)
        self.assertEqual(res.status_code, 200)
        self.assertTrue(res.data['settings']['credentials_set'])
        self.assertEqual(res.data['billers'][0]['prefix'], '33690')
        self.assertNotIn('secret-pw', res.content.decode())

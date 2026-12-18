from datetime import timedelta

from django.test import override_settings
from django.urls import reverse
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from rest_framework.test import APITestCase

from . import gate
from .models import Account, GateAccessLog, GatePassword


@override_settings(DEMO_GATE_PASSWORD='', GATE_ADMIN_PASSWORD='1111')
class DemoGateTests(APITestCase):
    """デモ入口のパスワード（発行・期限・停止・API の保護・アクセスログ）"""

    def setUp(self):
        self.master = Account.objects.create_user(
            username='m', email='m@example.com', password='pass12345', role=Account.Role.MASTER,
        )

    def _verify(self, password, ip='203.0.113.5'):
        return self.client.post(reverse('auth-gate-verify'), {'password': password}, HTTP_X_FORWARDED_FOR=f'{ip}, 10.0.0.1')

    def _admin_headers(self):
        self.client.force_authenticate(self.master)
        token = self.client.post(reverse('gate-admin-unlock'), {'password': '1111'}).data['token']
        return {'HTTP_X_GATE_ADMIN': token}

    def test_gate_disabled_when_nothing_issued(self):
        self.assertEqual(self.client.get(reverse('auth-gate-status')).data, {'enabled': False, 'passed': True})
        self.client.force_authenticate(self.master)
        self.assertEqual(self.client.get(reverse('auth-me')).status_code, 200)

    def test_api_blocked_until_valid_password_entered(self):
        GatePassword.objects.create(keyword='hello-demo', duration='forever')
        self.client.force_authenticate(self.master)
        response = self.client.get(reverse('auth-me'))
        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.json()['code'], 'gate_required')

        self.assertEqual(self._verify('wrong').data['reason'], 'invalid')
        response = self._verify('hello-demo')
        self.assertTrue(response.data['success'])
        self.assertTrue(response.cookies[gate.COOKIE_NAME]['httponly'])
        self.assertEqual(self.client.get(reverse('auth-me')).status_code, 200)
        self.assertTrue(self.client.get(reverse('auth-gate-status')).data['passed'])

        # 「入口に戻る」で通過の記録が消え、もう一度パスワードの入力が要る
        self.assertEqual(self.client.post(reverse('auth-gate-leave')).status_code, 200)
        self.assertFalse(self.client.get(reverse('auth-gate-status')).data['passed'])
        self.assertEqual(self.client.get(reverse('auth-me')).status_code, 403)

    def test_expired_or_stopped_password_is_rejected_and_revokes_pass(self):
        password = GatePassword.objects.create(keyword='one-day', duration='days', days=1, expires_at=timezone.now() + timedelta(hours=1))
        self._verify('one-day')
        self.client.force_authenticate(self.master)
        self.assertEqual(self.client.get(reverse('auth-me')).status_code, 200)

        password.is_active = False
        password.save()
        self.assertEqual(self.client.get(reverse('auth-me')).status_code, 403)  # 停止したら、入った人も締め出す
        self.assertEqual(self._verify('one-day').data['reason'], 'expired')

        GatePassword.objects.filter(pk=password.pk).update(is_active=True, expires_at=timezone.now() - timedelta(minutes=1))
        self.assertEqual(self._verify('one-day').data['reason'], 'expired')

    def test_stopping_every_password_keeps_gate_closed(self):
        GatePassword.objects.create(keyword='stopped', duration='forever', is_active=False)
        self.assertEqual(self.client.get(reverse('auth-gate-status')).data, {'enabled': True, 'passed': False})

    @override_settings(DEMO_GATE_PASSWORD='env-pass')
    def test_environment_password_still_works(self):
        self.assertTrue(self._verify('env-pass').data['success'])
        self.client.force_authenticate(self.master)
        self.assertEqual(self.client.get(reverse('auth-me')).status_code, 200)
        with override_settings(DEMO_GATE_PASSWORD='changed'):
            self.assertEqual(self.client.get(reverse('auth-me')).status_code, 403)

    def test_attempts_are_logged_with_ip_and_locked_after_repeated_failures(self):
        GatePassword.objects.create(keyword='hello-demo', duration='forever')
        for _ in range(10):
            self._verify('nope')
        self.assertEqual(self._verify('hello-demo').status_code, 429)
        self.assertTrue(self._verify('hello-demo', ip='198.51.100.9').data['success'])  # 別のIPは入れる
        log = GateAccessLog.objects.first()
        self.assertEqual((log.ip_address, log.result, log.password.keyword), ('198.51.100.9', 'success', 'hello-demo'))
        self.assertEqual(GateAccessLog.objects.filter(result='locked').count(), 1)

    def test_admin_api_needs_master_and_admin_password(self):
        self.client.force_authenticate(self.master)
        self.assertEqual(self.client.get(reverse('gate-passwords')).status_code, 403)
        self.assertEqual(self.client.post(reverse('gate-admin-unlock'), {'password': '0000'}).status_code, 403)
        admin = Account.objects.create_user(username='a', email='a@example.com', password='pass12345', role=Account.Role.ADMIN)
        self.client.force_authenticate(admin)
        self.assertEqual(self.client.post(reverse('gate-admin-unlock'), {'password': '1111'}).status_code, 403)

    def test_master_issues_lists_stops_passwords_and_reads_logs(self):
        headers = self._admin_headers()
        response = self.client.post(reverse('gate-passwords'), {'keyword': 'for-client-a', 'duration': 'days', 'days': 14, 'note': 'A社'}, **headers)
        self.assertEqual(response.status_code, 201)
        expires_in = parse_datetime(response.data['expires_at']) - timezone.now()
        self.assertTrue(timedelta(days=13, hours=23) < expires_in <= timedelta(days=14))
        self._verify('for-client-a')  # 発行した時点でゲートが有効になるので、マスターも入口を通る
        forever = self.client.post(reverse('gate-passwords'), {'keyword': 'forever-1', 'duration': 'forever'}, **headers).data
        self.assertIsNone(forever['expires_at'])
        self.assertEqual(self.client.post(reverse('gate-passwords'), {'keyword': 'abc', 'duration': 'days', 'days': 1}, **headers).status_code, 400)
        for bad_days in (None, 0, 366):
            body = {'keyword': f'bad-days-{bad_days}', 'duration': 'days'}
            if bad_days is not None:
                body['days'] = bad_days
            self.assertEqual(self.client.post(reverse('gate-passwords'), body, **headers).status_code, 400)

        listed = {row['keyword']: row for row in self.client.get(reverse('gate-passwords'), **headers).data}
        self.assertEqual(listed['for-client-a']['use_count'], 1)
        self.assertEqual(listed['for-client-a']['created_by_name'], 'm')

        url = reverse('gate-password-detail', args=[forever['id']])
        self.assertFalse(self.client.patch(url, {'is_active': False}, **headers).data['is_usable'])
        logs = self.client.get(reverse('gate-logs'), **headers).data
        self.assertEqual(logs['results'][0]['ip_address'], '203.0.113.5')
        self.assertEqual(logs['results'][0]['password_keyword'], 'for-client-a')
        self.assertEqual(self.client.delete(url, **headers).status_code, 204)

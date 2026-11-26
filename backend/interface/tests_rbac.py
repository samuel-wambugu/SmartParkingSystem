from django.test import Client, TestCase
from django.utils import timezone
from datetime import timedelta
import pyotp

from interface.models import AuditLog, User, UserProfile
from interface.security import issue_token_pair
from rest_framework_simplejwt.tokens import AccessToken
from vehicles.models import ParkingLocation, ParkingSession, ParkingSlot


class RoleBasedAccessTests(TestCase):
    def setUp(self):
        self.client = Client()
        self.users = {}
        for role in User.Role:
            user = User.objects.create_user(
                username=role.value.lower(),
                password='A-longer-secure-password-123!',
                role=role.value,
            )
            UserProfile.objects.create(
                user=user,
                role=role.value,
                phone_number=f'+254700000{len(self.users) + 10:02d}',
            )
            self.users[role.value] = user

    def auth(self, role):
        token = issue_token_pair(self.users[role])['access']
        return {'HTTP_AUTHORIZATION': f'Bearer {token}'}

    def test_anonymous_users_get_401_on_protected_endpoints(self):
        protected = [
            ('get', '/api/auth/me/'),
            ('get', '/api/accounts/'),
            ('get', '/api/reports/summary/'),
            ('get', '/api/parking/locations/'),
            ('get', '/api/vehicles/'),
            ('get', '/api/parking/active/'),
            ('get', '/api/parking/availability/'),
            ('get', '/api/enforcement/fines/'),
            ('get', '/api/enforcement/alerts/'),
            ('get', '/api/payments/'),
            ('get', '/api/vision/status/'),
        ]
        for method, path in protected:
            response = getattr(self.client, method)(path)
            self.assertEqual(response.status_code, 401, path)

        response = self.client.post('/api/payments/initiate/', data='{}', content_type='application/json')
        self.assertEqual(response.status_code, 401)

    def test_roles_cannot_access_admin_revenue_enforcement_or_attendant_endpoints(self):
        cases = [
            ('ATTENDANT', '/api/accounts/'),
            ('ENFORCEMENT', '/api/reports/summary/'),
            ('REVENUE_OFFICER', '/api/enforcement/alerts/'),
            ('OPERATOR_OWNER', '/api/vehicles/'),
            ('ADMIN', '/api/parking/active/'),
        ]
        for role, path in cases:
            response = self.client.get(path, **self.auth(role))
            expected = 403 if role != 'ADMIN' or path != '/api/parking/active/' else 200
            self.assertEqual(response.status_code, expected, f'{role} {path}')

    def test_only_admin_can_create_staff_accounts(self):
        payload = {
            'username': 'new-attendant',
            'password': 'A-longer-secure-password-123!',
            'phone_number': '+254700000099',
            'role': 'ATTENDANT',
        }
        for role in ('REVENUE_OFFICER', 'ENFORCEMENT', 'ATTENDANT', 'OPERATOR_OWNER'):
            response = self.client.post('/api/accounts/upsert/', payload, content_type='application/json', **self.auth(role))
            self.assertEqual(response.status_code, 403, role)
        response = self.client.post('/api/accounts/upsert/', payload, content_type='application/json', **self.auth('ADMIN'))
        self.assertEqual(response.status_code, 200)
        self.assertTrue(User.objects.filter(username='new-attendant').exists())

    def test_operator_owner_sees_only_owned_zones_sessions_and_earnings(self):
        owner = self.users['OPERATOR_OWNER']
        other_owner = User.objects.create_user(username='other-owner', role='OPERATOR_OWNER')
        own_zone = ParkingLocation.objects.create(name='Own', owner_type='PRIVATE', town='Nairobi', address='A', latitude=0, longitude=0, owner=owner)
        other_zone = ParkingLocation.objects.create(name='Other', owner_type='PRIVATE', town='Nairobi', address='B', latitude=0, longitude=0, owner=other_owner)
        own_slot = ParkingSlot.objects.create(slot_id='OWN1', location=own_zone)
        ParkingSlot.objects.create(slot_id='OTHER1', location=other_zone)
        ParkingSession.objects.create(session_id='OWNSESSION', plate_number='OWN1', parking_slot=own_slot)

        response = self.client.get('/api/parking/locations/', **self.auth('OPERATOR_OWNER'))
        self.assertEqual([item['name'] for item in response.json()['locations']], ['Own'])
        response = self.client.get('/api/parking/active/', **self.auth('OPERATOR_OWNER'))
        self.assertEqual([item['session_id'] for item in response.json()], ['OWNSESSION'])

    def test_login_issues_short_lived_jwt_and_refresh_rotation_blacklists_old_token(self):
        response = self.client.post('/api/v1/auth/token/', {
            'username': 'admin',
            'password': 'A-longer-secure-password-123!',
        }, content_type='application/json')
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertIn('access', payload)
        self.assertIn('refresh', payload)

        rotated = self.client.post('/api/v1/auth/token/refresh/', {'refresh': payload['refresh']}, content_type='application/json')
        self.assertEqual(rotated.status_code, 200)
        replay = self.client.post('/api/v1/auth/token/refresh/', {'refresh': payload['refresh']}, content_type='application/json')
        self.assertEqual(replay.status_code, 401)

    def test_logout_blacklists_refresh_token(self):
        response = self.client.post('/api/v1/auth/token/', {
            'username': 'admin',
            'password': 'A-longer-secure-password-123!',
        }, content_type='application/json')
        payload = response.json()
        logout = self.client.post(
            '/api/auth/logout/',
            {'refresh': payload['refresh']},
            content_type='application/json',
            HTTP_AUTHORIZATION=f"Bearer {payload['access']}",
        )
        self.assertEqual(logout.status_code, 200)
        rejected = self.client.post('/api/v1/auth/token/refresh/', {'refresh': payload['refresh']}, content_type='application/json')
        self.assertEqual(rejected.status_code, 401)

    def test_expired_access_token_returns_401(self):
        token = AccessToken.for_user(self.users['ADMIN'])
        token.set_exp(lifetime=timedelta(seconds=-1))
        response = self.client.get('/api/accounts/', HTTP_AUTHORIZATION=f'Bearer {str(token)}')
        self.assertEqual(response.status_code, 401)

    def test_deactivated_user_access_token_returns_401(self):
        token = issue_token_pair(self.users['ADMIN'])['access']
        self.users['ADMIN'].is_active = False
        self.users['ADMIN'].save(update_fields=['is_active'])
        response = self.client.get('/api/accounts/', HTTP_AUTHORIZATION=f'Bearer {token}')
        self.assertEqual(response.status_code, 401)

    def test_token_contains_role_claim(self):
        response = self.client.post('/api/v1/auth/token/', {
            'username': 'operator_owner',
            'password': 'A-longer-secure-password-123!',
        }, content_type='application/json')
        self.assertEqual(response.status_code, 200)
        token = AccessToken(response.json()['access'])
        self.assertEqual(token['role'], 'OPERATOR_OWNER')
        self.assertEqual(token['operator_id'], self.users['OPERATOR_OWNER'].pk)

    def test_permission_uses_database_role_not_token_claim(self):
        token = issue_token_pair(self.users['ADMIN'])['access']
        self.users['ADMIN'].role = User.Role.ATTENDANT
        self.users['ADMIN'].save(update_fields=['role'])
        response = self.client.get('/api/accounts/', HTTP_AUTHORIZATION=f'Bearer {token}')
        self.assertEqual(response.status_code, 403)

    def test_five_failed_logins_lock_the_account_and_are_audited(self):
        for _ in range(5):
            response = self.client.post('/api/v1/auth/token/', {'username': 'admin', 'password': 'wrong'}, content_type='application/json')
            self.assertEqual(response.status_code, 401)
        self.users['ADMIN'].refresh_from_db()
        self.assertEqual(self.users['ADMIN'].failed_login_attempts, 5)
        self.assertGreater(self.users['ADMIN'].locked_until, timezone.now())
        self.assertEqual(AuditLog.objects.filter(action=AuditLog.Action.FAILED_LOGIN).count(), 5)

    def test_admin_totp_is_required_when_enabled(self):
        admin = self.users['ADMIN']
        admin.totp_enabled = True
        admin.totp_secret = pyotp.random_base32()
        admin.save(update_fields=['totp_enabled', 'totp_secret'])
        missing = self.client.post('/api/v1/auth/token/', {'username': 'admin', 'password': 'A-longer-secure-password-123!'}, content_type='application/json')
        self.assertEqual(missing.status_code, 401)
        valid = self.client.post('/api/v1/auth/token/', {
            'username': 'admin',
            'password': 'A-longer-secure-password-123!',
            'otp': pyotp.TOTP(admin.totp_secret).now(),
        }, content_type='application/json')
        self.assertEqual(valid.status_code, 200)

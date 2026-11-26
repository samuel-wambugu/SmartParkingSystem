from django.conf import settings
from django.test import TestCase, Client
from datetime import timedelta
from django.utils import timezone

from vehicles.models import ParkingSlot, ParkingTariff, ParkingSession

from .models import User, UserProfile
from .security import issue_token_pair


class InterfaceAPITest(TestCase):
	def setUp(self):
		self.client = Client()
		self.api_key = settings.API_KEY
		self.admin_user = User.objects.create_user(username='admin', password='secret123', email='admin@example.com')
		self.admin_profile = UserProfile.objects.create(user=self.admin_user, role='ADMIN', phone_number='+254700000099')

	def auth_headers(self):
		return {'HTTP_AUTHORIZATION': f"Bearer {issue_token_pair(self.admin_user)['access']}"}

	def test_motorist_self_registration_cannot_assign_a_staff_role(self):
		res = self.client.post(
			'/api/v1/auth/register/',
			data='{"username":"alice","password":"A-longer-secure-password-123!","phone_number":"0712345678","role":"ADMIN"}',
			content_type='application/json',
		)
		self.assertEqual(res.status_code, 201)
		self.assertEqual(User.objects.get(username='alice').role, 'MOTORIST')

	def test_login_and_me(self):
		user = User.objects.create_user(username='alice', password='secret123')
		UserProfile.objects.create(user=user, role='ATTENDANT', phone_number='+254700000001', default_plate_number='KAA123A')
		res = self.client.post(
			'/api/v1/auth/token/',
			data='{"username":"alice","password":"secret123"}',
			content_type='application/json',
		)
		self.assertEqual(res.status_code, 200)
		login_payload = res.json()
		token = login_payload['access']

		res = self.client.get('/api/auth/me/', HTTP_AUTHORIZATION=f'Bearer {token}')
		self.assertEqual(res.status_code, 200)
		me = res.json()
		self.assertEqual(me['profile']['username'], 'alice')
		self.assertEqual(me['profile']['default_plate_number'], 'KAA123A')

	def test_admin_list_accounts_and_reports(self):
		res = self.client.get('/api/accounts/', **self.auth_headers())
		self.assertEqual(res.status_code, 200)
		self.assertGreaterEqual(len(res.json()), 1)

		res = self.client.get('/api/reports/summary/', **self.auth_headers())
		self.assertEqual(res.status_code, 200)
		payload = res.json()
		self.assertIn('available_slots', payload)
		self.assertIn('revenue_collected', payload)

	def test_non_admin_cannot_list_accounts(self):
		user = User.objects.create_user(username='driver', password='secret123')
		UserProfile.objects.create(user=user, role='ATTENDANT', phone_number='+254700000002')
		token = issue_token_pair(user)['access']
		res = self.client.get('/api/accounts/', HTTP_AUTHORIZATION=f'Bearer {token}')
		self.assertEqual(res.status_code, 403)

	def test_cors_headers_present_for_preflight(self):
		res = self.client.options(
			'/api/accounts/',
			HTTP_ORIGIN='http://localhost:8001',
			HTTP_ACCESS_CONTROL_REQUEST_METHOD='GET',
			HTTP_ACCESS_CONTROL_REQUEST_HEADERS='Authorization, Content-Type, X-API-KEY',
		)
		self.assertEqual(res.status_code, 200)
		self.assertIn('Access-Control-Allow-Origin', res.headers)
		self.assertEqual(res.headers['Access-Control-Allow-Origin'], 'http://localhost:8001')

	def test_occupancy_and_unpaid_fine_reports(self):
		ParkingSlot.objects.create(slot_id='REP1')
		ParkingTariff.objects.create(name='Default', hourly_rate='5.00', grace_period_minutes=0, active=True)
		self.client.post('/api/vehicles/register/', data='{"plate_number":"REP100"}', content_type='application/json', **self.auth_headers())
		start_res = self.client.post('/api/parking/start/', data='{"plate_number":"REP100"}', content_type='application/json', **self.auth_headers())
		session_id = start_res.json()['session_id']
		session = ParkingSession.objects.get(session_id=session_id)
		session.entry_time = timezone.now() - timedelta(hours=2)
		session.save(update_fields=['entry_time'])
		end_res = self.client.post('/api/parking/end/', data=f'{{"session_id":"{session_id}"}}', content_type='application/json', **self.auth_headers())
		self.assertEqual(end_res.status_code, 402)

		occ = self.client.get('/api/reports/occupancy/', **self.auth_headers())
		self.assertEqual(occ.status_code, 200)
		self.assertIn('trends', occ.json())

		unpaid = self.client.get('/api/reports/fines/unpaid/', **self.auth_headers())
		self.assertEqual(unpaid.status_code, 200)
		self.assertEqual(unpaid.json()['count'], 1)

from datetime import timedelta
from unittest.mock import MagicMock, patch

from django.conf import settings
from django.contrib.auth.models import User
from django.test import TestCase, Client
from django.utils import timezone

from vehicles.models import ParkingSlot, ParkingTariff, ParkingSession, EnforcementFine, AuthorityAlert
from interface.models import ApiToken, UserProfile
from .models import PaymentTransaction


class PaymentsAPITest(TestCase):
	def setUp(self):
		self.client = Client()
		self.api_key = settings.API_KEY
		ParkingSlot.objects.create(slot_id='SLOT_PAY')
		ParkingTariff.objects.create(name='Default', hourly_rate='5.00', grace_period_minutes=0, active=True)
		admin_user = User.objects.create_user(username='admin', password='secret123')
		UserProfile.objects.create(user=admin_user, role='ADMIN', phone_number='+254700000099')
		self.admin_token = ApiToken.objects.create(user=admin_user)
		self.provider_patcher = patch('payments.services.get_payment_provider_client')
		self.mock_provider_factory = self.provider_patcher.start()
		self.mock_provider_client = MagicMock()
		self.mock_provider_client.create_payment.return_value = {
			'provider_reference': 'MPESA-TEST-REF',
			'status': 'PROCESSING',
			'response_code': '0',
		}
		self.mock_provider_factory.return_value = self.mock_provider_client
		self.client.post('/api/vehicles/register/', data='{"plate_number":"PAY1"}', content_type='application/json', HTTP_X_API_KEY=self.api_key)
		start_res = self.client.post('/api/parking/start/', data='{"plate_number":"PAY1"}', content_type='application/json', HTTP_X_API_KEY=self.api_key)
		self.session_id = start_res.json()['session_id']
		session = ParkingSession.objects.get(session_id=self.session_id)
		session.entry_time = timezone.now() - timedelta(hours=2)
		session.save(update_fields=['entry_time'])

	def tearDown(self):
		self.provider_patcher.stop()

	def test_payment_initiation_and_notification_flow(self):
		res = self.client.post(
			'/api/payments/initiate/',
			data=f'{{"parking_session_id":"{self.session_id}","provider":"MPESA","phone_number":"+100","amount":"10.00"}}',
			content_type='application/json',
			HTTP_X_API_KEY=self.api_key,
		)
		self.assertEqual(res.status_code, 200)
		payload = res.json()
		self.assertEqual(payload['provider'], 'MPESA')
		self.assertEqual(payload['status'], 'PROCESSING')
		txid = payload['transaction_id']

		res = self.client.post(
			'/api/payments/notify/',
			data=f'{{"transaction_id":"{txid}", "status":"SUCCESS", "provider_reference":"MPESA-12345"}}',
			content_type='application/json',
			HTTP_X_API_KEY=self.api_key,
		)
		self.assertEqual(res.status_code, 200)
		data = res.json()
		self.assertEqual(data['status'], 'SUCCESS')

		read_res = self.client.get(f'/api/payments/{txid}/', HTTP_AUTHORIZATION=f'Token {self.admin_token.token}')
		self.assertEqual(read_res.status_code, 200)

	def test_failed_payment_creates_enforcement_case(self):
		end_res = self.client.post(
			'/api/parking/end/',
			data=f'{{"session_id":"{self.session_id}", "phone_number":"+100"}}',
			content_type='application/json',
			HTTP_X_API_KEY=self.api_key,
		)
		txid = end_res.json()['payment_transaction_id']
		res = self.client.post(
			'/api/payments/notify/',
			data=f'{{"transaction_id":"{txid}", "status":"FAILED"}}',
			content_type='application/json',
			HTTP_X_API_KEY=self.api_key,
		)
		self.assertEqual(res.status_code, 200)
		tx = PaymentTransaction.objects.get(transaction_id=txid)
		self.assertEqual(tx.status, 'FAILED')
		self.assertTrue(EnforcementFine.objects.filter(parking_session__session_id=self.session_id).exists())
		self.assertTrue(AuthorityAlert.objects.filter(fine__parking_session__session_id=self.session_id).exists())

	def test_admin_can_list_transactions(self):
		self.client.post(
			'/api/payments/initiate/',
			data=f'{{"parking_session_id":"{self.session_id}","provider":"CARD","phone_number":"+100","amount":"12.00"}}',
			content_type='application/json',
			HTTP_X_API_KEY=self.api_key,
		)
		res = self.client.get('/api/payments/', HTTP_AUTHORIZATION=f'Token {self.admin_token.token}')
		self.assertEqual(res.status_code, 200)

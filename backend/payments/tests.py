import hashlib
import hmac
import json
from datetime import timedelta
from unittest.mock import MagicMock, patch

from django.conf import settings
from django.test import TestCase, Client, override_settings
from django.utils import timezone

from vehicles.models import ParkingSlot, ParkingTariff, ParkingSession, EnforcementFine, AuthorityAlert
from interface.models import User, UserProfile
from interface.security import issue_token_pair
from .models import PaymentTransaction


class PaymentsAPITest(TestCase):
	def setUp(self):
		self.client = Client()
		self.api_key = settings.API_KEY
		ParkingSlot.objects.create(slot_id='SLOT_PAY')
		ParkingTariff.objects.create(name='Default', hourly_rate='5.00', grace_period_minutes=0, active=True)
		self.admin_user = User.objects.create_user(username='admin', password='secret123', role='ADMIN')
		UserProfile.objects.create(user=self.admin_user, role='ADMIN', phone_number='+254700000099')
		self.provider_patcher = patch('payments.services.get_payment_provider_client')
		self.mock_provider_factory = self.provider_patcher.start()
		self.mock_provider_client = MagicMock()
		self.mock_provider_client.create_payment.return_value = {
			'provider_reference': 'MPESA-TEST-REF',
			'status': 'PROCESSING',
			'response_code': '0',
		}
		self.mock_provider_factory.return_value = self.mock_provider_client
		self.client.post('/api/vehicles/register/', data='{"plate_number":"PAY1"}', content_type='application/json', **self.auth_headers())
		start_res = self.client.post('/api/parking/start/', data='{"plate_number":"PAY1"}', content_type='application/json', **self.auth_headers())
		self.session_id = start_res.json()['session_id']
		session = ParkingSession.objects.get(session_id=self.session_id)
		session.entry_time = timezone.now() - timedelta(hours=2)
		session.save(update_fields=['entry_time'])

	def tearDown(self):
		self.provider_patcher.stop()

	def auth_headers(self):
		return {'HTTP_AUTHORIZATION': f"Bearer {issue_token_pair(self.admin_user)['access']}"}

	def test_payment_initiation_and_notification_flow(self):
		res = self.client.post(
			'/api/payments/initiate/',
			data=f'{{"parking_session_id":"{self.session_id}","provider":"MPESA","phone_number":"+100","amount":"10.00"}}',
			content_type='application/json',
			**self.auth_headers(),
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
			**self.auth_headers(),
		)
		self.assertEqual(res.status_code, 200)
		data = res.json()
		self.assertEqual(data['status'], 'SUCCESS')

		read_res = self.client.get(f'/api/payments/{txid}/', **self.auth_headers())
		self.assertEqual(read_res.status_code, 200)

	def test_failed_payment_creates_enforcement_case(self):
		end_res = self.client.post(
			'/api/parking/end/',
			data=f'{{"session_id":"{self.session_id}", "phone_number":"+100"}}',
			content_type='application/json',
			**self.auth_headers(),
		)
		txid = end_res.json()['payment_transaction_id']
		res = self.client.post(
			'/api/payments/notify/',
			data=f'{{"transaction_id":"{txid}", "status":"FAILED"}}',
			content_type='application/json',
			**self.auth_headers(),
		)
		self.assertEqual(res.status_code, 200)
		tx = PaymentTransaction.objects.get(transaction_id=txid)
		self.assertEqual(tx.status, 'FAILED')
		self.assertTrue(EnforcementFine.objects.filter(parking_session__session_id=self.session_id).exists())
		self.assertTrue(AuthorityAlert.objects.filter(fine__parking_session__session_id=self.session_id).exists())

	def _initiate(self, amount='1.00', provider='MPESA'):
		return self.client.post(
			'/api/payments/initiate/',
			data=json.dumps({
				'parking_session_id': self.session_id,
				'provider': provider,
				'phone_number': '+100',
				'amount': amount,
			}),
			content_type='application/json',
			**self.auth_headers(),
		)

	def test_initiate_derives_amount_server_side(self):
		res = self._initiate(amount='1.00')
		self.assertEqual(res.status_code, 200)
		tx = PaymentTransaction.objects.get(transaction_id=res.json()['transaction_id'])
		self.assertEqual(str(tx.amount), '10.00')

	def test_callback_requires_signature_or_staff_token(self):
		txid = self._initiate().json()['transaction_id']
		res = self.client.post(
			'/api/payments/notify/',
			data=json.dumps({'transaction_id': txid, 'status': 'SUCCESS'}),
			content_type='application/json',
		)
		self.assertEqual(res.status_code, 403)
		self.assertEqual(PaymentTransaction.objects.get(transaction_id=txid).status, 'PROCESSING')

	def test_bad_signature_is_rejected(self):
		with self.settings(MPESA_CALLBACK_SECRET='test-secret'):
			txid = self._initiate().json()['transaction_id']
			res = self.client.post(
				'/api/payments/notify/',
				data=json.dumps({'transaction_id': txid, 'status': 'SUCCESS'}),
				content_type='application/json',
				HTTP_X_MPESA_SIGNATURE='not-a-valid-signature',
			)
		self.assertEqual(res.status_code, 403)
		self.assertEqual(PaymentTransaction.objects.get(transaction_id=txid).status, 'PROCESSING')

	def test_signed_callback_is_accepted(self):
		with self.settings(MPESA_CALLBACK_SECRET='test-secret'):
			txid = self._initiate().json()['transaction_id']
			body = json.dumps({'transaction_id': txid, 'status': 'SUCCESS', 'provider_reference': 'MPESA-SIGNED'})
			signature = hmac.new(b'test-secret', body.encode(), hashlib.sha256).hexdigest()
			res = self.client.post(
				'/api/payments/notify/',
				data=body,
				content_type='application/json',
				HTTP_X_MPESA_SIGNATURE=signature,
			)
		self.assertEqual(res.status_code, 200)
		tx = PaymentTransaction.objects.get(transaction_id=txid)
		self.assertEqual(tx.status, 'SUCCESS')
		self.assertEqual(tx.provider_reference, 'MPESA-SIGNED')
		self.assertTrue(tx.parking_session.exit_cleared)

	def test_duplicate_success_callback_is_idempotent(self):
		txid = self._initiate().json()['transaction_id']
		body = json.dumps({'transaction_id': txid, 'status': 'SUCCESS'})
		first = self.client.post('/api/payments/notify/', data=body, content_type='application/json', **self.auth_headers())
		self.assertEqual(first.status_code, 200)
		completed_at = PaymentTransaction.objects.get(transaction_id=txid).completed_at
		second = self.client.post('/api/payments/notify/', data=body, content_type='application/json', **self.auth_headers())
		self.assertEqual(second.status_code, 200)
		tx = PaymentTransaction.objects.get(transaction_id=txid)
		self.assertEqual(tx.completed_at, completed_at)
		self.assertEqual(ParkingSession.objects.get(pk=self.session_id).status, 'PAID')
		self.assertEqual(AuthorityAlert.objects.count(), 0)

	def test_terminal_transaction_rejects_conflicting_status(self):
		end_res = self.client.post(
			'/api/parking/end/',
			data=json.dumps({'session_id': self.session_id, 'phone_number': '+100'}),
			content_type='application/json',
			**self.auth_headers(),
		)
		txid = end_res.json()['payment_transaction_id']
		failed = self.client.post(
			'/api/payments/notify/',
			data=json.dumps({'transaction_id': txid, 'status': 'FAILED'}),
			content_type='application/json',
			**self.auth_headers(),
		)
		self.assertEqual(failed.status_code, 200)
		overwrite = self.client.post(
			'/api/payments/notify/',
			data=json.dumps({'transaction_id': txid, 'status': 'SUCCESS'}),
			content_type='application/json',
			**self.auth_headers(),
		)
		self.assertEqual(overwrite.status_code, 409)
		self.assertEqual(PaymentTransaction.objects.get(transaction_id=txid).status, 'FAILED')

	def test_admin_can_list_transactions(self):
		self.client.post(
			'/api/payments/initiate/',
			data=f'{{"parking_session_id":"{self.session_id}","provider":"CARD","phone_number":"+100","amount":"12.00"}}',
			content_type='application/json',
			**self.auth_headers(),
		)
		res = self.client.get('/api/payments/', **self.auth_headers())
		self.assertEqual(res.status_code, 200)

	def test_vehicle_is_cleared_only_after_successful_payment(self):
		end_res = self.client.post(
			'/api/parking/end/',
			data=f'{{"session_id":"{self.session_id}", "plate_number":"PAY1", "phone_number":"+100"}}',
			content_type='application/json',
			**self.auth_headers(),
		)
		self.assertEqual(end_res.status_code, 200)
		txid = end_res.json()['payment_transaction_id']
		session = ParkingSession.objects.get(session_id=self.session_id)
		self.assertFalse(session.exit_cleared)
		self.assertTrue(session.parking_slot.is_occupied)

		self.client.post(
			'/api/payments/notify/',
			data=f'{{"transaction_id":"{txid}", "status":"SUCCESS"}}',
			content_type='application/json',
			**self.auth_headers(),
		)
		session.refresh_from_db()
		session.parking_slot.refresh_from_db()
		self.assertTrue(session.exit_cleared)
		self.assertEqual(session.status, 'PAID')
		self.assertFalse(session.parking_slot.is_occupied)
